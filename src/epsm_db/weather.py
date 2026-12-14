"""Deprecated weather references; weather belongs to smhi2epw and EPSM.

The Database package does not own weather. Use smhi2epw to make and read EPW
files and pass the file to EPSM's ``Building.simulate(...)``:

- ``WeatherReference.from_epw(path, calendar_year=y)`` →
  ``smhi2epw.read_epw(path, calendar_year=y, require=smhi2epw.ENERGYPLUS_REQUIRED_FIELDS)``;
  the file's SHA-256 is in ``frame.attrs["sha256"]``.
- ``WeatherReference.from_location(...)`` → ``smhi2epw.compile_epw(EPWConfig(...))``.
- ``WeatherReference.climate()`` → ``epsm_core.weather.climate_from_epw``.

This module will be removed in epsm_db 0.8.0.
"""

import hashlib
import json
import warnings
from dataclasses import asdict, dataclass
from pathlib import Path

from .records import implementation_hash

warnings.warn(
    "epsm_db.weather is deprecated and will be removed in epsm_db 0.8.0. "
    "Read and make EPW files with smhi2epw (read_epw, compile_epw) and pass them to EPSM.",
    DeprecationWarning,
    stacklevel=2,
)


def sha256_file(path, chunk_size=8 * 1024 * 1024):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(chunk_size), b""):
            digest.update(chunk)
    return digest.hexdigest()


@dataclass(frozen=True)
class WeatherReference:
    epw_path: str
    calendar_year: int
    sha256: str

    @classmethod
    def from_epw(cls, path, *, calendar_year):
        from smhi2epw import ENERGYPLUS_REQUIRED_FIELDS, read_epw

        path = Path(path).resolve()
        frame = read_epw(path, calendar_year=calendar_year, require=ENERGYPLUS_REQUIRED_FIELDS)
        return cls(str(path), calendar_year, frame.attrs["sha256"])

    @classmethod
    def from_location(cls, *, latitude, longitude, year, directory, **options):
        """Explicit network operation; ordinary record retrieval never calls this.

        Cache identity includes location, year, compiler source and all supplied
        options. Cache reuse checks the EPW checksum and calendar.
        """
        import smhi2epw.compiler
        from smhi2epw import EPWConfig, compile_epw

        reserved = {"output_path", "year", "latitude", "longitude", "cache_dir"}
        if reserved.intersection(options):
            raise ValueError("Weather options cannot override location/year/cache/output arguments")
        config = {"latitude": latitude, "longitude": longitude, "year": year, **options}
        identity = {
            "config": config,
            "compiler_sha256": sha256_file(smhi2epw.compiler.__file__),
            "package_sha256": implementation_hash("smhi2epw"),
        }
        key = hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()
        root = Path(directory).resolve() / key
        manifest = root / "weather-reference.json"
        if manifest.exists():
            data = json.loads(manifest.read_text())
            reference = cls.from_epw(data["epw_path"], calendar_year=year)
            if reference.sha256 != data["sha256"]:
                raise ValueError("Cached EPW checksum changed")
            return reference
        if root.exists():
            raise FileExistsError("Incomplete weather artifact; inspect it before retrying")
        root.mkdir(parents=True)
        result = compile_epw(
            EPWConfig(
                output_path=str(root / "weather.epw"), cache_dir=str(root / "raw-cache"), **config
            )
        )
        reference = cls.from_epw(result.output_path, calendar_year=year)
        manifest.write_text(json.dumps(dict(**asdict(reference), identity=identity), indent=2))
        return reference

    def climate(self):
        from epsm_core.weather import climate_from_epw
        from smhi2epw import ENERGYPLUS_REQUIRED_FIELDS, read_epw

        frame = read_epw(self.epw_path, calendar_year=self.calendar_year,
                         require=ENERGYPLUS_REQUIRED_FIELDS)
        if frame.attrs["sha256"] != self.sha256:
            raise ValueError("Referenced EPW checksum changed")
        return climate_from_epw(self.epw_path, calendar_year=self.calendar_year)
