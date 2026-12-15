"""The database-free step of docs/multi_building_selection.md runs as written."""

import json
import re
import shutil
from importlib.resources import files
from pathlib import Path

import pytest
from shapely.geometry import box

from epsm_db import BuildingRecord, BuildingType

PAGE = Path(__file__).resolve().parents[1] / "docs" / "multi_building_selection.md"
BLOCK = re.compile(r"(<!-- not run[^>]*-->\n)?```python\n(.*?)```", re.DOTALL)


def _record(identifier, building_type, year, storeys, x):
    return BuildingRecord(
        "fixture",
        identifier,
        BuildingType(building_type),
        box(x, 6400000, x + 30, 6400012),
        {"construction_year": year, "storeys": storeys},
    )


def test_page_states_no_connection_details():
    text = PAGE.read_text(encoding="utf-8")
    assert "postgresql://" not in text and "@" not in text
    assert not re.search(r"\b(port|host)\s*=", text, re.IGNORECASE)


def test_database_free_step_runs(tmp_path, monkeypatch):
    pytest.importorskip("epsm.portfolio")
    pytest.importorskip("epsm_rc")
    records = [
        _record("block-1968", "multi_family", 1968, 3, 318000),
        _record("house-1975", "single_family", 1975, 2, 318100),
        _record("no-year", "multi_family", None, 3, 318200),
    ]
    with open(tmp_path / "selection.jsonl", "w") as out:
        out.writelines(json.dumps(record.to_dict(), default=str) + "\n" for record in records)
    shutil.copy(files("epsm_rc") / "data/epw/goteborg.epw", tmp_path / "gothenburg.epw")
    monkeypatch.chdir(tmp_path)
    runnable = [code for skip, code in BLOCK.findall(PAGE.read_text(encoding="utf-8"))
                if not skip]
    assert len(runnable) == 1
    namespace = {"__name__": "page"}
    exec(compile(runnable[0], str(PAGE), "exec"), namespace)  # noqa: S102 - the page is ours
    portfolio = namespace["portfolio"]
    assert [b.identifier for b in portfolio.buildings] == ["block-1968", "house-1975"]
    assert portfolio.skipped[0]["building"] == "no-year"
    assert portfolio.check().ready
