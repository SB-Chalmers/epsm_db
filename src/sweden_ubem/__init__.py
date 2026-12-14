"""Deprecated import name for :mod:`epsm_db`.

``sweden_ubem`` was the import name of the national ingestion pipeline that
epsm_db 0.4.0 retired in favour of the GIS lake. Study runners written against
it can still import the names that moved into ``epsm_db``: importing this
package issues a :class:`DeprecationWarning` and forwards those names.

The shim will be removed in epsm_db 0.8.0. Change the imports listed in
``RELEASE_NOTES.md`` ("Replacing ``sweden_ubem`` imports") before then.

Names with no replacement in ``epsm_db``, such as ``UBEM`` or the old
ingestion modules, raise :class:`ImportError` with the replacement to use.
The retired code itself is in epsm_db v0.3.0.
"""

import importlib
import importlib.abc
import sys
import warnings

REMOVAL = "0.8.0"
LAST_RELEASE = "https://github.com/SB-Chalmers/epsm_db/releases/tag/v0.3.0"

warnings.warn(
    f"sweden_ubem is deprecated and will be removed in epsm_db {REMOVAL}. "
    "Import from epsm_db instead; RELEASE_NOTES.md lists the replacements.",
    DeprecationWarning,
    stacklevel=2,
)

# Top-level names that kept their meaning, and the epsm_db module that holds them now.
MOVED = {
    "BuildingType": "epsm_db.enums",
    "BuildingRecord": "epsm_db.records",
    "Receipt": "epsm_db.records",
    "RecordCollection": "epsm_db.records",
    "Stock": "epsm_db.stock",
    "StockCell": "epsm_db.stock",
    "EPCHeatingTarget": "epsm_db.epc_heating",
    "heating_target_from_record": "epsm_db.epc_heating",
}

# Names whose implementation was retired, with what to use instead.
RETIRED = {
    "UBEM": "Use epsm_db.Database(url); select buildings with Database.stock(...).",
    "Building": "Use epsm_db.Database(url).building(building_id).",
    "SCHEMA_VERSION": "The GIS lake reports its schema through epsm_db.Database(url).status().",
    "VERSION": "Use epsm_db.__version__.",
}

# Submodules that moved unchanged; each has a forwarding module in this package.
FORWARDED = {"enums", "epc", "epc_heating", "lm_xml", "records", "stock"}

__all__ = sorted(MOVED)


def _retired(name, advice):
    return ImportError(
        f"sweden_ubem.{name} was retired in epsm_db 0.4.0. {advice} "
        f"The retired code is in epsm_db v0.3.0: {LAST_RELEASE}",
        name=f"sweden_ubem.{name}",
    )


def __getattr__(name):
    if name in MOVED:
        return getattr(importlib.import_module(MOVED[name]), name)
    if name in RETIRED:
        raise _retired(name, RETIRED[name])
    raise AttributeError(f"module 'sweden_ubem' has no attribute {name!r}")


class _RetiredModules(importlib.abc.MetaPathFinder):
    """Explain the retirement instead of a bare ``No module named`` error."""

    def find_spec(self, fullname, path=None, target=None):
        parts = fullname.split(".")
        if parts[0] == "sweden_ubem" and len(parts) > 1 and parts[1] not in FORWARDED:
            raise _retired(
                parts[1],
                "The GIS lake replaced the old pipeline; see the epsm_db README.",
            )
        return None


if not any(isinstance(finder, _RetiredModules) for finder in sys.meta_path):
    sys.meta_path.insert(0, _RetiredModules())
