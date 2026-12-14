"""Coverage reports and release snapshots of a published GIS lake.

A *coverage report* counts, for each area, how many buildings have each kind of
evidence. A *release snapshot* is an immutable record of one published lake
revision: its source files, row counts and coverage, under a stable identifier
and a content digest that studies record and cite.

Both read only the reader-safe ``gis`` schema. Creating a snapshot is an
administrative operation on :class:`epsm_db.Lake`.
"""

from dataclasses import dataclass, field
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile

from psycopg import sql

SNAPSHOT_FORMAT = "epsm-lake-release-snapshot"
SNAPSHOT_FORMAT_VERSION = 1
SNAPSHOT_ID = re.compile(r"^[a-z0-9][a-z0-9.\-]{1,62}[a-z0-9]$")

# What each coverage count means. Every count is a number of buildings, and the
# denominator for every share is ``buildings`` in the same row.
COVERAGE_FIELDS = {
    "buildings": "Buildings in the published model facts, including register buildings without a footprint.",
    "with_footprint": "Buildings with a footprint geometry.",
    "with_valid_geometry": "Buildings whose footprint geometry is valid.",
    "with_construction_year": "Buildings with a register construction year.",
    "with_building_type": "Buildings classified as a type other than 'unknown'.",
    "with_components": "Buildings with at least one footprint component.",
    "with_determined_height": "Buildings with at least one component whose latest height is determined.",
    "with_property": "Buildings matched to at least one property.",
    "with_address": "Buildings linked to at least one address.",
    "with_epc": "Buildings linked to at least one energy performance certificate (EPC).",
    "with_single_building_epc": "Buildings whose selected EPC covers exactly this one building.",
    "with_core_inputs": (
        "Buildings with a footprint, a determined height, a construction year and a building "
        "type. This is the evidence an archetype-based EPSM model starts from; it does not "
        "mean a model has been built or checked."
    ),
}
COUNTS = tuple(COVERAGE_FIELDS)

# Area groupings. Keys are fixed SQL expressions; no caller text enters the query.
GROUPINGS = {
    "municipality": "COALESCE(f.municipality_code,'unknown')",
    "county": "COALESCE(left(f.municipality_code,2),'unknown')",
    "building_type": "f.building_type",
    "national": "'SE'",
}

_COVERAGE_SQL = """
SELECT {key} AS area,
 count(*) AS buildings,
 count(b.fid) AS with_footprint,
 count(*) FILTER(WHERE b.fid IS NOT NULL AND b.geometry_valid) AS with_valid_geometry,
 count(*) FILTER(WHERE f.construction_year IS NOT NULL) AS with_construction_year,
 count(*) FILTER(WHERE f.building_type<>'unknown') AS with_building_type,
 count(*) FILTER(WHERE b.component_count>0) AS with_components,
 count(*) FILTER(WHERE b.determined_height_count>0) AS with_determined_height,
 count(*) FILTER(WHERE b.matched_property_count>0) AS with_property,
 count(a.building_id) AS with_address,
 count(*) FILTER(WHERE f.certificate_count>0) AS with_epc,
 count(*) FILTER(WHERE f.single_building_epc) AS with_single_building_epc,
 count(*) FILTER(WHERE b.fid IS NOT NULL AND b.determined_height_count>0
                 AND f.construction_year IS NOT NULL AND f.building_type<>'unknown') AS with_core_inputs
FROM gis.model_facts f LEFT JOIN gis.buildings b ON b.fid=f.fid
LEFT JOIN (SELECT DISTINCT building_id FROM gis.building_addresses WHERE address_id IS NOT NULL) a
 ON a.building_id=f.fid
GROUP BY 1 ORDER BY 1
"""

_SOURCES_SQL = """
SELECT name,kind,version,count(*) AS files,
 count(*) FILTER(WHERE state='complete') AS complete_files,
 count(*) FILTER(WHERE state='failed') AS failed_files,
 count(*) FILTER(WHERE checksum IS NOT NULL) AS checksummed_files,
 sum(committed_rows)::bigint AS committed_rows,sum(byte_size)::bigint AS bytes
FROM gis.source_files GROUP BY name,kind,version ORDER BY name
"""

# Canonical lake tables whose row counts identify a snapshot's content.
ROW_COUNT_TABLES = (
    "model_buildings", "model_components", "height_evidence", "model_properties",
    "model_property_parts", "model_addresses", "model_property_links", "model_epc_links",
    "model_epc_subjects", "epc_records", "building_areas",
)


def read_coverage(connection, by="municipality"):
    """Count buildings with each kind of evidence, grouped by ``by``.

    Parameters
    ----------
    connection : psycopg.Connection or psycopg.Cursor
        An open connection or cursor with a ``dict_row`` row factory and read
        access to the ``gis`` schema.
    by : {"municipality", "county", "building_type", "national"}
        The grouping. ``county`` uses the first two digits of the municipality code.

    Returns
    -------
    tuple of dict
        One row per group with ``area`` and the counts in :data:`COVERAGE_FIELDS`.
    """
    if by not in GROUPINGS:
        raise ValueError(f"Choose coverage by one of {', '.join(GROUPINGS)}")
    query = sql.SQL(_COVERAGE_SQL).format(key=sql.SQL(GROUPINGS[by]))
    return tuple(dict(row) for row in connection.execute(query).fetchall())


def read_source_coverage(connection):
    """Summarise imported files per source: counts, failures, rows and bytes."""
    return tuple(dict(row) for row in connection.execute(_SOURCES_SQL).fetchall())


def source_manifest(connection):
    """List every imported source and file in a stable order, without local timestamps."""
    rows = connection.execute(
        """SELECT name,kind,version,options,path,byte_size,checksum,committed_rows,state
           FROM gis.source_files ORDER BY name,path"""
    ).fetchall()
    sources = {}
    for row in rows:
        source = sources.setdefault(row["name"], {
            "name": row["name"], "kind": row["kind"], "version": row["version"],
            "options": row["options"] or {}, "files": [],
        })
        source["files"].append({
            "path": row["path"], "byte_size": row["byte_size"], "checksum": row["checksum"],
            "committed_rows": row["committed_rows"], "state": row["state"],
        })
    return list(sources.values())


def row_counts(connection):
    """Count rows in the canonical evidence tables through their reader views."""
    return {
        name: connection.execute(
            sql.SQL("SELECT count(*) AS n FROM gis.{}").format(sql.Identifier(name))
        ).fetchone()["n"]
        for name in ROW_COUNT_TABLES
    }


def digest(value):
    """Return ``sha256:<hex>`` of the canonical JSON encoding of ``value``."""
    encoded = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                         default=str).encode()
    return "sha256:" + hashlib.sha256(encoded).hexdigest()


def build_manifest(connection, publication, coverage_rows):
    """Describe the content of a published revision.

    The manifest leaves out the database name, publication time and producer
    version, so the same evidence gives the same digest in a restored copy.
    """
    national = {key: sum(row[key] for row in coverage_rows) for key in COUNTS}
    return {
        "format": SNAPSHOT_FORMAT,
        "format_version": SNAPSHOT_FORMAT_VERSION,
        "schema_version": publication["schema_version"],
        "source_revision": publication["source_revision"],
        "sources": source_manifest(connection),
        "row_counts": row_counts(connection),
        "coverage": national,
    }


def check_snapshot_id(snapshot_id):
    """Refuse identifiers that are not short, lower-case and URL-safe."""
    if not isinstance(snapshot_id, str) or not SNAPSHOT_ID.match(snapshot_id):
        raise ValueError(
            "A snapshot id has 3-64 lower-case letters, digits, '.' or '-', "
            "and starts and ends with a letter or digit, for example '2026.12'"
        )
    return snapshot_id


def _publish(path, text, overwrite):
    """Write ``text`` to ``path`` completely, refusing an existing file unless asked."""
    path = Path(path)
    descriptor, temporary = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="") as handle:
            handle.write(text)
        if overwrite:
            os.replace(temporary, path)
        else:
            os.link(temporary, path)  # Fails if another file already has this name.
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)
    return path


@dataclass(frozen=True)
class CoverageReport:
    """Evidence coverage of one published lake revision.

    Build one with :meth:`epsm_db.Database.coverage`, or read the report stored
    with a release snapshot from :attr:`ReleaseSnapshot.coverage`. The object
    holds loaded counts only; its methods do no database I/O.

    Attributes
    ----------
    by : str
        The grouping of ``rows``: municipality, county, building_type or national.
    rows : tuple of dict
        One row per group: ``area`` and the counts described in :data:`COVERAGE_FIELDS`.
    sources : tuple of dict
        Imported files per source: files, complete, failed and checksummed files, rows and bytes.
    publication : dict
        The publication the counts were read from, including ``source_revision``
        and, when one matches, ``snapshot_id`` and ``snapshot_digest``.
    """

    by: str
    rows: tuple
    sources: tuple
    publication: dict = field(default_factory=dict)
    definitions: dict = field(default_factory=lambda: dict(COVERAGE_FIELDS))

    def __repr__(self):
        total = self.national()["buildings"]
        label = self.publication.get("snapshot_id") or f"revision {self.publication.get('source_revision')}"
        return (f"CoverageReport({label}; {len(self.rows)} {self.by} rows, {total:,} buildings; "
                f"use .table() or .export(directory))")

    def national(self):
        """Return the national totals of every count."""
        return {key: sum(row[key] for row in self.rows) for key in COUNTS}

    def table(self, *, shares=False):
        """Return the counts as a DataFrame, one row per area.

        Parameters
        ----------
        shares : bool, default False
            Add a ``share_<count>`` column for each count, as a fraction of
            ``buildings`` in the same row. Areas with no buildings get NaN.
        """
        import pandas as pd

        frame = pd.DataFrame(list(self.rows), columns=["area", *COUNTS])
        if shares:
            total = frame["buildings"].where(frame["buildings"] > 0)
            for key in COUNTS[1:]:
                frame[f"share_{key}"] = frame[key] / total
        return frame

    to_dataframe = table

    def sources_table(self):
        """Return the per-source file summary as a DataFrame."""
        import pandas as pd

        return pd.DataFrame(list(self.sources))

    def to_dict(self):
        """Return a JSON-ready dictionary of the report."""
        return {"by": self.by, "rows": list(self.rows), "sources": list(self.sources),
                "publication": self.publication, "definitions": self.definitions}

    @classmethod
    def from_dict(cls, data):
        """Rebuild a report saved by :meth:`to_dict` or stored with a snapshot."""
        return cls(by=data["by"], rows=tuple(data["rows"]), sources=tuple(data["sources"]),
                   publication=dict(data.get("publication", {})),
                   definitions=dict(data.get("definitions", COVERAGE_FIELDS)))

    def markdown(self):
        """Return a readable Markdown report: national shares, then each area."""
        national = self.national()
        total = national["buildings"]
        label = self.publication.get("snapshot_id") or "unpinned"
        lines = [
            f"# Evidence coverage ({label})",
            "",
            f"Lake revision {self.publication.get('source_revision')}, published "
            f"{self.publication.get('published_at')}. Counts are buildings; shares divide by "
            "`buildings` in the same row.",
            "",
            "| Count | Buildings | Share | Meaning |",
            "| --- | ---: | ---: | --- |",
        ]
        for key in COUNTS:
            share = f"{national[key] / total:.1%}" if total else "—"
            lines.append(f"| `{key}` | {national[key]:,} | {share} | {self.definitions.get(key, '')} |")
        lines += ["", f"## By {self.by}", "",
                  "| " + " | ".join(["area", *COUNTS]) + " |",
                  "| --- |" + " ---: |" * len(COUNTS)]
        for row in self.rows:
            lines.append("| " + " | ".join([str(row["area"]), *(f"{row[k]:,}" for k in COUNTS)]) + " |")
        lines += ["", "## Sources", "",
                  "| Source | Kind | Version | Files | Complete | Failed | Rows |",
                  "| --- | --- | --- | ---: | ---: | ---: | ---: |"]
        for s in self.sources:
            lines.append(f"| {s['name']} | {s['kind']} | {s['version']} | {s['files']} | "
                         f"{s['complete_files']} | {s['failed_files']} | {s['committed_rows'] or 0:,} |")
        return "\n".join(lines) + "\n"

    def export(self, directory, *, overwrite=False):
        """Write ``coverage.json``, ``coverage.csv``, ``sources.csv`` and ``coverage.md``.

        Parameters
        ----------
        directory : str or path-like
            An existing directory. It is not created.
        overwrite : bool, default False
            Replace existing report files. By default an existing file stops the
            export with ``FileExistsError`` and is left unchanged.

        Returns
        -------
        dict of str to pathlib.Path
            The written files by kind.
        """
        directory = Path(directory)
        if not directory.is_dir():
            raise FileNotFoundError(f"Create the report directory first: {directory}")
        text = {
            "json": json.dumps(self.to_dict(), indent=2, ensure_ascii=False, default=str) + "\n",
            "csv": self.table(shares=True).to_csv(index=False),
            "sources": self.sources_table().to_csv(index=False),
            "markdown": self.markdown(),
        }
        names = {"json": "coverage.json", "csv": "coverage.csv", "sources": "sources.csv",
                 "markdown": "coverage.md"}
        if not overwrite:
            existing = [names[k] for k in names if (directory / names[k]).exists()]
            if existing:
                raise FileExistsError(f"Report files already exist in {directory}: {', '.join(existing)}")
        return {kind: _publish(directory / names[kind], text[kind], overwrite) for kind in names}


@dataclass(frozen=True)
class ReleaseSnapshot:
    """An immutable, citable record of one published lake revision.

    Studies record :attr:`snapshot_id` and :attr:`digest`. Open the lake pinned to
    a snapshot with ``Database(url, snapshot=snapshot_id)``: reads then fail with
    :class:`epsm_db.errors.SnapshotMismatchError` once the lake has moved on,
    instead of silently returning different evidence.
    """

    snapshot_id: str
    digest: str
    sources_digest: str
    source_revision: int
    schema_version: int
    published_at: datetime | None
    created_at: datetime
    created_with: str
    note: str | None
    manifest: dict
    coverage_data: dict

    def __repr__(self):
        return (f"ReleaseSnapshot({self.snapshot_id!r}, revision {self.source_revision}, "
                f"{self.digest[:19]}…; use .coverage, .citation() or .export(directory))")

    @classmethod
    def from_row(cls, row):
        """Build a snapshot from a ``gis.release_snapshots`` row."""
        return cls(row["snapshot_id"], row["digest"], row["sources_digest"], row["source_revision"],
                   row["schema_version"], row["published_at"], row["created_at"], row["created_with"],
                   row["note"], row["manifest"], row["coverage"])

    @property
    def coverage(self):
        """The coverage report stored with the snapshot, as a :class:`CoverageReport`."""
        return CoverageReport.from_dict(self.coverage_data)

    def citation(self):
        """Return the identifiers a study records to name this evidence release."""
        return {"database": "epsm_db GIS lake", "snapshot_id": self.snapshot_id,
                "digest": self.digest, "source_revision": self.source_revision,
                "schema_version": self.schema_version,
                "published_at": self.published_at.isoformat() if self.published_at else None}

    def to_dict(self):
        """Return a JSON-ready dictionary with the manifest and coverage."""
        return {**self.citation(), "sources_digest": self.sources_digest,
                "created_at": self.created_at.isoformat(), "created_with": self.created_with,
                "note": self.note, "manifest": self.manifest, "coverage": self.coverage_data}

    def export(self, directory, *, overwrite=False):
        """Write ``snapshot.json`` and the coverage report files into ``directory``.

        The directory must exist. Existing files are refused unless ``overwrite``.
        """
        directory = Path(directory)
        if not directory.is_dir():
            raise FileNotFoundError(f"Create the snapshot directory first: {directory}")
        target = directory / "snapshot.json"
        if target.exists() and not overwrite:
            raise FileExistsError(f"{target} already exists")
        files = self.coverage.export(directory, overwrite=overwrite)
        text = json.dumps(self.to_dict(), indent=2, ensure_ascii=False, default=str) + "\n"
        files["snapshot"] = _publish(target, text, overwrite)
        return files
