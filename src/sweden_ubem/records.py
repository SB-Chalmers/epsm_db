"""Deprecated: import :mod:`epsm_db.records` instead."""

from epsm_db import records as _target
from epsm_db.records import *  # noqa: F401,F403


def __getattr__(name):
    return getattr(_target, name)
