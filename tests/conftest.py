"""A small published lake in its own disposable database, shared by PostGIS tests."""

import os

import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo
import pytest

from epsm_db import Lake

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
def published_lake(tmp_path):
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
