"""The deprecated sweden_ubem import name forwards moved names and explains retired ones."""

import importlib
import sys
import warnings

import pytest


@pytest.fixture()
def fresh():
    for name in [m for m in sys.modules if m == "sweden_ubem" or m.startswith("sweden_ubem.")]:
        del sys.modules[name]
    yield


def test_import_warns_and_forwards_moved_names(fresh):
    with pytest.warns(DeprecationWarning, match="removed in epsm_db 0.8.0"):
        import sweden_ubem
    from epsm_db import BuildingType, Receipt, Stock
    from epsm_db.epc_heating import heating_target_from_record

    assert sweden_ubem.BuildingType is BuildingType
    assert sweden_ubem.Receipt is Receipt
    assert sweden_ubem.Stock is Stock
    assert sweden_ubem.heating_target_from_record is heating_target_from_record


def test_moved_submodules_forward(fresh):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", DeprecationWarning)
        from sweden_ubem.lm_xml import PURPOSE_TYPES
        from sweden_ubem import records
    import epsm_db.lm_xml
    import epsm_db.records

    assert PURPOSE_TYPES is epsm_db.lm_xml.PURPOSE_TYPES
    assert records.implementation_hash is epsm_db.records.implementation_hash


def test_retired_names_and_modules_explain_the_replacement(fresh):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", DeprecationWarning)
        with pytest.raises(ImportError, match=r"epsm_db\.Database\(url\)"):
            from sweden_ubem import UBEM  # noqa: F401
        with pytest.raises(ImportError, match="v0.3.0"):
            importlib.import_module("sweden_ubem.ingest")
        import sweden_ubem
    with pytest.raises(AttributeError):
        sweden_ubem.not_a_name
