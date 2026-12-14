"""Deprecated: import :mod:`epsm_db.stock` instead."""

from epsm_db import stock as _target
from epsm_db.stock import *  # noqa: F401,F403


def __getattr__(name):
    return getattr(_target, name)
