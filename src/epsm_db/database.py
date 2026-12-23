"""User-facing, read-only GIS lake facade."""

from contextlib import contextmanager

import psycopg
from psycopg.rows import dict_row

from ._logging import operation
from .errors import PublicationPendingError, SnapshotMismatchError, SnapshotUnavailableError
from .lake.database import Lake
from .release import (
    CoverageReport,
    ReleaseSnapshot,
    check_snapshot_id,
    digest,
    read_coverage,
    read_source_coverage,
    source_manifest,
)


class Database:
    """Connect lazily to a GIS lake. Connection details never appear in repr.

    Parameters
    ----------
    database_url : str, optional
        A libpq connection string. Defaults to ``EPSM_DATABASE_URL``.
    snapshot : str, optional
        Pin every read to a release snapshot, such as ``"2026.12"``. Reads then
        raise :class:`~epsm_db.errors.SnapshotMismatchError` if the lake no
        longer holds that snapshot's evidence. Receipts always name the snapshot
        that matches the publication they were read from, pinned or not.
    """

    def __init__(self, database_url=None, *, snapshot=None):
        self._lake = Lake(database_url)
        self._pin = None if snapshot is None else check_snapshot_id(snapshot)
        self._pin_verified = None

    def __repr__(self):
        pinned = f"; pinned to snapshot {self._pin!r}" if self._pin else ""
        return (f"Database(GIS lake; connection configured{pinned}). "
                "Next: .stock(municipality=...) or .record(building_id)")

    @staticmethod
    def _publication(connection):
        try:
            row = connection.execute(
                "SELECT current_database() AS dataset_id,* FROM gis.publication_status"
            ).fetchone()
        except psycopg.errors.UndefinedColumn as error:
            raise PublicationPendingError(
                "Ask the administrator to run epsm-db migrate and publish."
            ) from error
        if "model_revision" not in row:
            raise PublicationPendingError(
                "Ask the administrator to run epsm-db migrate and publish."
            )
        revision = row["source_revision"]
        if any(
            row[key] != revision
            for key in ("linked_revision", "published_revision", "model_revision")
        ):
            raise PublicationPendingError(
                "Model records are pending publication. The administrator must finish ingestion, link and publish; "
                "published GIS layers remain available through features() or QGIS."
            )
        from . import __version__

        return dict(row, client_version=__version__)

    def _release(self, connection, publication):
        """Name the snapshot of ``publication``; enforce the pin if there is one.

        ``gis.publication_status`` already reports the matching snapshot, so an
        unpinned read costs no extra query. A pinned read checks the source-file
        manifest once per ``Database`` and the revision on every read.
        """
        publication.setdefault("snapshot_id", None)
        publication.setdefault("snapshot_digest", None)
        if not self._pin or (publication["snapshot_id"] == self._pin
                             and self._pin_verified == publication["snapshot_digest"]):
            return publication
        has_snapshots = connection.execute(
            "SELECT to_regclass('gis.release_snapshots') IS NOT NULL AS present"
        ).fetchone()["present"]
        snapshot = has_snapshots and connection.execute(
            "SELECT snapshot_id,digest,sources_digest,source_revision FROM gis.release_snapshots "
            "WHERE snapshot_id=%s", (self._pin,)).fetchone()
        if not snapshot:
            raise SnapshotUnavailableError(
                f"This lake has no release snapshot {self._pin!r}; list them with Database.snapshots()."
            )
        if publication["snapshot_id"] != self._pin:
            raise SnapshotMismatchError(
                f"The lake has moved on from snapshot {self._pin!r} (revision "
                f"{snapshot['source_revision']}) to revision {publication['source_revision']}. "
                "Use the archived copy of that release, or open the lake without the pin."
            )
        if digest(source_manifest(connection)) != snapshot["sources_digest"]:
            raise SnapshotMismatchError(f"The source files no longer match snapshot {self._pin!r}.")
        self._pin_verified = snapshot["digest"]
        return publication

    @contextmanager
    def _read(self):
        with self._lake.connect(
            row_factory=dict_row, application_name="epsm-db stock reader"
        ) as connection:
            connection.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
            publication = self._release(connection, self._publication(connection))
            yield connection, publication

    def stock(
        self,
        *,
        municipality=None,
        bbox=None,
        area_type=None,
        area_code=None,
        boundary_version=None,
        building_ids=None,
    ):
        """Select buildings; filters given together intersect, and no filter means all.

        ``building_ids`` is a list of the database's own building identifiers. Its
        records come in that order. Reading the selection raises ValueError when one of
        them is not in the database.
        """
        from .stock import Stock

        return Stock(
            self,
            municipality=municipality,
            bbox=bbox,
            area_type=area_type,
            area_code=area_code,
            boundary_version=boundary_version,
            building_ids=building_ids,
        )

    @operation("database.record.read", level=10)
    def record(self, building_id):
        return self.stock().record(building_id)

    def building(self, building_id):
        return Building(self, str(building_id))

    def features(self, layer="buildings", **selection):
        """Read the existing bounded GIS API, including during a new import."""
        return self._lake.features(layer, **selection)

    def extract(self, path, **selection):
        """Geographic GIS extract; use stock.extract for classification selections."""
        return self._lake.extract(path, **selection)

    def status(self):
        """Reader-safe publication status; administrative import status is Lake.status()."""
        with self._lake.connect(row_factory=dict_row) as connection:
            return dict(connection.execute("SELECT * FROM gis.publication_status").fetchone())

    def sources(self):
        import pandas as pd

        with self._lake.connect(row_factory=dict_row) as connection:
            return pd.DataFrame(
                connection.execute("SELECT * FROM gis.sources ORDER BY fid").fetchall()
            )

    def coverage(self, *, by="municipality"):
        """Count buildings with each kind of evidence in the current publication.

        Parameters
        ----------
        by : {"municipality", "county", "building_type", "national"}
            How to group the counts.

        Returns
        -------
        epsm_db.release.CoverageReport
            Counts per area and per source. ``report.table(shares=True)`` adds
            shares; ``report.export(directory)`` writes JSON, CSV and Markdown.

        Notes
        -----
        This reads every published building once; a national count takes a few
        minutes. A release snapshot stores its municipal report, available
        without a new count from ``Database.snapshot(id).coverage``.
        """
        with self._read() as (connection, publication):
            rows = read_coverage(connection, by)
            sources = read_source_coverage(connection)
        return CoverageReport(by, rows, sources, publication=publication)

    def snapshots(self):
        """List the release snapshots of this lake, oldest first, as a DataFrame."""
        import pandas as pd

        columns = ["snapshot_id", "digest", "source_revision", "published_at", "created_at", "note"]
        with self._lake.connect(row_factory=dict_row) as connection:
            if not connection.execute(
                "SELECT to_regclass('gis.release_snapshots') IS NOT NULL AS present"
            ).fetchone()["present"]:
                return pd.DataFrame(columns=columns)
            rows = connection.execute(
                f"SELECT {','.join(columns)} FROM gis.release_snapshots ORDER BY source_revision"
            ).fetchall()
        return pd.DataFrame(rows, columns=columns)

    def snapshot(self, snapshot_id=None):
        """Return one release snapshot with its manifest and coverage report.

        Parameters
        ----------
        snapshot_id : str, optional
            The snapshot to read. Defaults to the pinned snapshot, then to the
            snapshot of the current publication.

        Raises
        ------
        SnapshotUnavailableError
            When there is no such snapshot.
        """
        with self._lake.connect(row_factory=dict_row) as connection:
            if not connection.execute(
                "SELECT to_regclass('gis.release_snapshots') IS NOT NULL AS present"
            ).fetchone()["present"]:
                raise SnapshotUnavailableError("This lake has no release snapshots yet.")
            wanted = snapshot_id or self._pin
            if wanted:
                row = connection.execute(
                    "SELECT * FROM gis.release_snapshots WHERE snapshot_id=%s", (wanted,)
                ).fetchone()
            else:
                row = connection.execute(
                    """SELECT r.* FROM gis.release_snapshots r JOIN gis.publication_status p
                       ON p.published_revision=r.source_revision"""
                ).fetchone()
        if row is None:
            raise SnapshotUnavailableError(
                f"No release snapshot {wanted!r}." if wanted else
                "The current publication has no release snapshot."
            )
        return ReleaseSnapshot.from_row(row)

    def boundaries(self, **filters):
        return self.features("boundaries", **filters)


class Building:
    """A lazy evidence handle; the physical model is epsm.Building."""

    def __init__(self, db, building_id):
        self.db, self.building_id = db, building_id

    def __repr__(self):
        from .records import _display_label

        return f"BuildingEvidence(id={_display_label(self.building_id)}). Next: .record() or .to_epsm()"

    def record(self):
        return self.db.record(self.building_id)

    def to_epsm(self, **options):
        return self.record().to_epsm(**options)

    def facts(self):
        return self.record().facts

    def completeness(self):
        return self.record().completeness()

    def _table(self, name):
        import pandas as pd

        return pd.DataFrame(getattr(self.record(), name))

    def components(self):
        return self._table("components")

    def heights(self):
        return self._table("heights")

    def properties(self):
        return self._table("properties")

    def property_parts(self):
        return self._table("property_parts")

    def addresses(self):
        return self._table("addresses")

    def purposes(self):
        return self._table("purposes")

    def areas(self):
        return self._table("areas")

    def epc_candidates(self):
        return self._table("epc_results")

    def epc(self):
        return self._table("certificates")

    def epc_certificates(self, *, latest=True):
        records = self.record().certificates
        if latest and records:
            dates = [
                r["certificate_date"]
                for r in records
                if r.get("certificate_date") is not None and r.get("date_status") == "verified"
            ]
            if dates:
                records = tuple(
                    r
                    for r in records
                    if r.get("date_status") != "verified"
                    or r.get("certificate_date") is None
                    or r["certificate_date"] == max(dates)
                )
        import pandas as pd

        return pd.DataFrame(records)

    def context(self, *, indicator, period, dimensions=None):
        """Area-level observations remain context, never individual building measurements."""
        from psycopg.types.json import Jsonb
        import pandas as pd

        if not indicator or not period:
            raise ValueError("Choose an indicator and observation period")
        with self.db._read() as (connection, _):
            query = """SELECT s.* FROM gis.building_statistics s
                JOIN gis.model_facts f ON f.fid=s.building_id
                WHERE f.building_id=%s AND s.indicator=%s AND s.period=%s"""
            values = [self.building_id, indicator, str(period)]
            if dimensions is not None:
                query += " AND s.dimensions=%s"
                values.append(Jsonb(dimensions))
            return pd.DataFrame(connection.execute(query, values).fetchall())
