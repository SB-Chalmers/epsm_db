"""epsm_db.weather is deprecated; what remains reads EPW files through smhi2epw."""

import importlib
import sys

import numpy as np
import pandas as pd
import pytest

smhi2epw = pytest.importorskip("smhi2epw")
ValidationError = pytest.importorskip("smhi2epw.errors").ValidationError
pytest.importorskip("smhi2epw.export")


def write_epw(path, year=2021):
    from smhi2epw.export import build_header, expected_rows, write_epw

    count = expected_rows(year)
    index = pd.date_range(f"{year}-01-01 01:00", periods=count, freq="h")
    dry = 10.0 + 5.0 * np.sin(np.arange(count) * 2.0 * np.pi / 24.0)
    frame = pd.DataFrame(
        {"dry_bulb": dry, "dew_point": dry - 4.0, "relative_humidity": 70.0,
         "pressure": 101325.0, "etrh": 500.0, "etrn": 1367.0, "horizontal_ir": 300.0,
         "ghi": 100.0, "dni": 100.0, "dhi": 50.0, "wind_direction": 180.0,
         "wind_speed": 3.0, "sky_cover": 5.0},
        index=index,
    )
    header = build_header("Gothenburg", "VG", "SWE", "999999", 57.7, 11.97, 1.0, 3.0, year, 71420)
    write_epw(str(path), header, frame, year)
    return path


@pytest.fixture()
def weather():
    sys.modules.pop("epsm_db.weather", None)
    with pytest.warns(DeprecationWarning, match="removed in epsm_db 0.8.0"):
        module = importlib.import_module("epsm_db.weather")
    return module


def test_from_epw_uses_the_shared_smhi2epw_reader(weather, tmp_path):
    path = write_epw(tmp_path / "weather.epw")
    reference = weather.WeatherReference.from_epw(path, calendar_year=2021)
    assert reference.sha256 == weather.sha256_file(path)
    assert reference.calendar_year == 2021
    # A common-year file cannot be placed on a leap-year calendar.
    with pytest.raises(ValidationError):
        weather.WeatherReference.from_epw(path, calendar_year=2024)
