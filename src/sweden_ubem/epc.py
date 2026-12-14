"""Deprecated: import :mod:`epsm_db.epc` instead."""

from epsm_db import epc as _target
from epsm_db.epc import *  # noqa: F401,F403


def __getattr__(name):
    return getattr(_target, name)
