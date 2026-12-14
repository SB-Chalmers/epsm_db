"""Coverage reports and release snapshots, on a disposable PostGIS database."""

import json
import os

import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo
import pytest

from epsm_db import Database, Lake, SnapshotMismatchError, SnapshotUnavailableError
from epsm_db.release import COUNTS, ReleaseSnapshot, build_manifest, digest

pytestmark = pytest.mark.postgis

BUILDING = """  <Byggnad>
    <objektidentitet>{id}</objektidentitet>
    <objektstatus>Gällande</objektstatus>
    <Byggnadsattribut><objektversion>1</objektversion>{year}</Byggnadsattribut>
    {purpose}
  </Byggnad>
"""
SCHOOL = "<Samhallsfunktion><huvudandamal>true</huvudandamal><andamal>Skola</andamal></Samhallsfunktion>"
HOME = "<Bostad><huvudandamal>true</huvudandamal><andamal>Småhus friliggande</andamal></Bostad>"


def register(*buildings):
    body = "".join(
        BUILDING.format(id=i, year=f"<nybyggnadsar>{y}</nybyggnadsar>" if y else "", purpose=p)
        for i, y, p in buildings
    )
    return f'<?xml version="1.0" encoding="UTF-8"?>\n<Leverans xmlns="urn:lm">\n{body}</Leverans>\n'


MANIFEST = """schema_version = 1
root = "."
srid = 3006

[[sources]]
name = "lm-building-register"
version = "test-1"
kind = "buildings"
path = "buildings/*.xml"
"""


@pytest.fixture()
def lake(tmp_path):
    """A fresh published lake: two buildings in 1485, one in 1480; one has a measured footprint."""
    url = os.environ.get("EPSM_LAKE_TEST_URL")
    if not url:
        pytest.skip("Set EPSM_LAKE_TEST_URL to a disposable database copy")
    name = f"epsm_api_validation_release_{os.getpid()}"
    own = make_conninfo(**{**conninfo_to_dict(url), "dbname": name})
    try:
        with psycopg.connect(url, autocommit=True) as c:
            c.execute(sql.SQL("DROP DATABASE IF EXISTS {}").format(sql.Identifier(name)))
            c.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
    except psycopg.errors.InsufficientPrivilege:
        pytest.skip("The validation role cannot create a disposable database")
    try:
        with psycopg.connect(own, autocommit=True) as c:
            c.execute("CREATE EXTENSION IF NOT EXISTS postgis")
        lake = Lake(own)
        assert lake.initialize()["created"]
        (tmp_path / "buildings").mkdir()
        (tmp_path / "buildings/part1.xml").write_text(
            register(("school-1", 1968, SCHOOL), ("home-1", 1975, HOME), ("home-2", None, HOME)),
            encoding="utf-8",
        )
        manifest = tmp_path / "lake.toml"
        manifest.write_text(MANIFEST)
        assert lake.ingest(manifest, file_checksums=True)["completed_files"] == 1
        with lake.connect(autocommit=True) as c:
            c.execute("UPDATE lake.building SET municipality_code='1485' WHERE external_id IN ('school-1','home-1')")
            c.execute("UPDATE lake.building SET municipality_code='1480' WHERE external_id='home-2'")
            c.execute("""UPDATE lake.building SET geometry_valid=true,
                         geom=ST_Multi(ST_MakeEnvelope(500000,6500000,500010,6500010,3006))
                         WHERE external_id='school-1'""")
            file_id = c.execute("SELECT min(file_id) FROM lake.import_file").fetchone()[0]
            component = c.execute(
                """INSERT INTO lake.component(external_id,building_id,geom,geometry_valid,file_id,source_record)
                   SELECT 'school-1-a',building_id,geom,true,%s,'component-1' FROM lake.building
                   WHERE external_id='school-1' RETURNING component_id""",
                (file_id,),
            ).fetchone()[0]
            c.execute(
                """INSERT INTO lake.height(component_id,component_external_id,height_status,
                   representative_height_m,file_id,source_record) VALUES(%s,'school-1-a','determined',9,%s,'h-1')""",
                (component, file_id),
            )
        lake.link()
        lake.publish()
        yield lake, manifest, tmp_path
    finally:
        with psycopg.connect(url, autocommit=True) as c:
            c.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(name)))


def advance(lake, tmp_path, manifest):
    """Import one more register file, then link and publish: the lake moves to a new revision."""
    (tmp_path / "buildings/part2.xml").write_text(register(("home-3", 1990, HOME)), encoding="utf-8")
    lake.ingest(manifest)
    lake.link()
    lake.publish()


def test_coverage_counts_each_kind_of_evidence(lake, tmp_path):
    lake, _, _ = lake
    report = Database(lake.url).coverage()
    rows = {r["area"]: r for r in report.rows}
    assert set(rows) == {"1480", "1485"}
    assert rows["1485"]["buildings"] == 2 and rows["1480"]["buildings"] == 1
    national = report.national()
    assert national["buildings"] == 3
    assert national["with_footprint"] == national["with_determined_height"] == 1
    assert national["with_construction_year"] == 2
    assert national["with_building_type"] == 3
    assert national["with_core_inputs"] == 1
    assert national["with_epc"] == 0
    assert report.sources[0]["complete_files"] == 1
    assert report.publication["snapshot_id"] is None
    assert "use .table()" in repr(report)

    table = report.table(shares=True)
    assert list(table.columns[: len(COUNTS) + 1]) == ["area", *COUNTS]
    assert table.set_index("area").loc["1485", "share_with_footprint"] == 0.5
    assert Database(lake.url).coverage(by="county").rows[0]["area"] == "14"
    assert Database(lake.url).coverage(by="national").rows[0]["buildings"] == 3
    with pytest.raises(ValueError, match="Choose coverage"):
        Database(lake.url).coverage(by="street")

    out = tmp_path / "report"
    out.mkdir()
    files = report.export(out)
    assert sorted(p.name for p in files.values()) == ["coverage.csv", "coverage.json", "coverage.md", "sources.csv"]
    assert json.loads(files["json"].read_text())["by"] == "municipality"
    assert "| `with_core_inputs` | 1 | 33.3% |" in files["markdown"].read_text()
    with pytest.raises(FileExistsError):
        report.export(out)
    assert not [p for p in out.iterdir() if p.name.startswith(".")]
    report.export(out, overwrite=True)


def test_snapshot_identity_pinning_and_immutability(lake, tmp_path):
    lake, manifest, tmp_path = lake
    snapshot = lake.create_snapshot("2026.12", note="First national release")
    assert isinstance(snapshot, ReleaseSnapshot)
    assert snapshot.digest.startswith("sha256:") and snapshot.coverage.national()["buildings"] == 3
    assert snapshot.manifest["sources"][0]["files"][0]["checksum"]
    assert snapshot.citation()["snapshot_id"] == "2026.12"

    # The digest is a pure function of the published evidence.
    with lake.connect(row_factory=psycopg.rows.dict_row) as c:
        publication = dict(c.execute("SELECT * FROM gis.publication_status").fetchone(), schema_version=2)
        assert digest(build_manifest(c, publication, snapshot.coverage.rows)) == snapshot.digest

    with pytest.raises(ValueError, match="already covers"):
        lake.create_snapshot("2026.12b")
    with pytest.raises(ValueError, match="snapshot id"):
        lake.create_snapshot("Not Valid")
    with lake.connect(autocommit=True) as c, pytest.raises(psycopg.errors.RestrictViolation):
        c.execute("UPDATE lake.release_snapshot SET note='edited'")
    with lake.connect(autocommit=True) as c, pytest.raises(psycopg.errors.RestrictViolation):
        c.execute("DELETE FROM lake.release_snapshot")

    pinned = Database(lake.url, snapshot="2026.12")
    assert "pinned to snapshot '2026.12'" in repr(pinned)
    receipt = pinned.stock(municipality="1485").frame().attrs["receipt"]
    assert receipt.snapshot["snapshot_id"] == "2026.12"
    assert receipt.snapshot["snapshot_digest"] == snapshot.digest
    assert Database(lake.url).snapshot().snapshot_id == "2026.12"
    assert list(Database(lake.url).snapshots().snapshot_id) == ["2026.12"]
    exported = snapshot.export(tmp_path)
    assert json.loads(exported["snapshot"].read_text())["digest"] == snapshot.digest

    with pytest.raises(SnapshotUnavailableError):
        len(Database(lake.url, snapshot="1999.01").stock())

    with lake.connect(autocommit=True) as c:
        original = c.execute("SELECT checksum FROM lake.import_file").fetchone()[0]
        c.execute("UPDATE lake.import_file SET checksum='replaced'")
    with pytest.raises(SnapshotMismatchError, match="source files"):
        len(Database(lake.url, snapshot="2026.12").stock())
    with lake.connect(autocommit=True) as c:
        c.execute("UPDATE lake.import_file SET checksum=%s", (original,))

    advance(lake, tmp_path, manifest)
    with pytest.raises(SnapshotMismatchError, match="moved on"):
        len(Database(lake.url, snapshot="2026.12").stock())
    current = Database(lake.url).stock().frame().attrs["receipt"]
    assert current.snapshot["snapshot_id"] is None
    assert lake.create_snapshot("2027.01").source_revision > snapshot.source_revision


def test_snapshot_requires_a_finished_publication(lake):
    lake, _, _ = lake
    with lake.connect(autocommit=True) as c:
        c.execute("UPDATE lake.publication SET revision=revision+1")
    with pytest.raises(ValueError, match="link and epsm-db publish"):
        lake.create_snapshot("2026.12")


def test_migrate_adds_release_snapshots_to_an_existing_lake(lake):
    lake, _, _ = lake
    with lake.connect(autocommit=True) as c:
        # Put back the version-2 lake as it was before release snapshots.
        c.execute("DROP VIEW gis.release_snapshots, gis.source_files, gis.publication_status")
        c.execute("DROP TABLE lake.release_snapshot")
        c.execute("DROP FUNCTION lake.refuse_snapshot_change()")
        c.execute("""CREATE VIEW gis.publication_status AS
            SELECT revision AS source_revision,linked_revision,published_revision,linked_at,published_at,
             published_revision IS DISTINCT FROM revision AS refresh_needed,
             EXISTS(SELECT 1 FROM lake.import_file WHERE state<>'complete') AS incomplete_source_files,
             model_revision FROM lake.publication""")
    assert Database(lake.url).stock().frame().attrs["receipt"].snapshot["snapshot_id"] is None
    with pytest.raises(SnapshotUnavailableError):
        len(Database(lake.url, snapshot="2026.12").stock())
    assert Database(lake.url).snapshots().empty
    with pytest.raises(ValueError, match="epsm-db migrate"):
        lake.create_snapshot("2026.12")
    assert lake.migrate() == {"schema_version": 2, "changed": True, "release_snapshots": "added"}
    assert not lake.migrate()["changed"]
    assert lake.create_snapshot("2026.12").snapshot_id == "2026.12"


def test_command_line_reports_and_snapshots(lake, capsys):
    from epsm_db.lake.cli import main

    lake, _, tmp_path = lake
    out = tmp_path / "release"
    out.mkdir()
    assert main(["coverage", "--database-url", lake.url, "--output", str(out)]) == 0
    assert json.loads(capsys.readouterr().out)["national"]["buildings"] == 3
    # Report files already in --output stop the command before a snapshot is written.
    assert main(["snapshot", "2026.12", "--database-url", lake.url, "--output", str(out)]) == 1
    assert Database(lake.url).snapshots().empty
    assert main(["snapshot", "2026.12", "--database-url", lake.url, "--output", str(tmp_path / "missing")]) == 1
    fresh = tmp_path / "fresh"
    fresh.mkdir()
    capsys.readouterr()
    assert main(["snapshot", "2026.12", "--database-url", lake.url, "--note", "first", "--output", str(fresh)]) == 0
    assert json.loads(capsys.readouterr().out)["snapshot_id"] == "2026.12"
    assert (fresh / "snapshot.json").is_file()
