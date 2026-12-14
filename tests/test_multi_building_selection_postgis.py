"""Many-building selection as the input to an EPSM portfolio (docs/multi_building_selection.md)."""

import json

import pytest

from epsm_db import BuildingRecord, Database

pytestmark = pytest.mark.postgis


def test_selections_intersect_and_count_before_loading(published_lake):
    lake, _, _ = published_lake
    db = Database(lake.url)
    assert len(db.stock()) == 3
    assert len(db.stock(municipality="1485")) == 2
    # Only school-1 has a footprint inside this rectangle (EPSG:3006 metres).
    assert len(db.stock(bbox=(499990, 6499990, 500020, 6500020))) == 1
    assert len(db.stock(municipality="1480", bbox=(499990, 6499990, 500020, 6500020))) == 0


def test_records_are_portable_and_name_their_evidence_release(published_lake):
    lake, _, _ = published_lake
    snapshot = lake.create_snapshot("2026.12")
    stock = Database(lake.url, snapshot="2026.12").stock(municipality="1485")

    records = stock.records()
    assert all(isinstance(r, BuildingRecord) for r in records)
    assert sorted(r.building_id for r in records) == ["home-1", "school-1"]
    assert [r.building_id for r in stock.iter_records(batch_size=1)] == [r.building_id for r in records]

    for record in records:
        assert record.crs == "EPSG:3006"
        assert record.receipt.request == {"municipality": "1485"}
        assert record.receipt.snapshot["snapshot_id"] == "2026.12"
        assert record.receipt.snapshot["snapshot_digest"] == snapshot.digest

    # A record crosses to another process as plain data: no connection or credentials.
    text = json.dumps([r.to_dict() for r in records], default=str)
    assert lake.url not in text
    restored = [BuildingRecord.from_dict(d) for d in json.loads(text)]
    assert [r.building_id for r in restored] == [r.building_id for r in records]
    assert [r.facts for r in restored] == [r.facts for r in records]
    assert restored[0].receipt.snapshot["snapshot_id"] == "2026.12"
    school = next(r for r in restored if r.building_id == "school-1")
    assert school.geometry is not None and school.geometry.area == pytest.approx(100)
