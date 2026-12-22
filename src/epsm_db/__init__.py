"""GIS evidence, lazy building stocks and explicit EPSM conversion.

First steps, with a published EPSM database to read from::

    from epsm_db import Database

    db = Database("service=epsm_lake")          # a PostgreSQL service or connection string
    stock = db.stock(municipality="Uddevalla")  # lazy: nothing is read yet
    len(stock)                                  # how many buildings

    import epsm
    portfolio = epsm.Portfolio.from_stock(stock, weather="uddevalla.epw")

``Database`` reads, ``Stock`` is a selection by municipality, area or bounding box,
and ``BuildingRecord`` is one building with the sources behind each value. ``Lake``
is for administrators who publish the database. Printing these objects names the
next step and never shows connection details. The stock guide is at
https://github.com/SB-Chalmers/epsm_db/blob/main/docs/stock_api.md.

Importing this package opens no connection and loads no modelling catalogue.
"""
__version__ = "0.7.0"
__all__ = ["Lake", "Database", "Stock", "StockCell", "BuildingRecord", "Receipt", "BuildingType",
           "PublicationPendingError", "RecordNotFoundError", "BoundaryUnavailableError",
           "SnapshotMismatchError", "SnapshotUnavailableError"]


def __getattr__(name):
    if name == "Lake":
        from .lake import Lake
        return Lake
    if name == "Database":
        from .database import Database
        return Database
    if name in {"Stock", "StockCell"}:
        from . import stock
        return getattr(stock, name)
    if name in {"BuildingRecord", "Receipt"}:
        from . import records
        return getattr(records, name)
    if name == "BuildingType":
        from .enums import BuildingType
        return BuildingType
    if name in {"PublicationPendingError", "RecordNotFoundError", "BoundaryUnavailableError",
                "SnapshotMismatchError", "SnapshotUnavailableError"}:
        from . import errors
        return getattr(errors, name)
    raise AttributeError(name)
