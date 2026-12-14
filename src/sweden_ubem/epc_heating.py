"""Deprecated: import :mod:`epsm_db.epc_heating` instead."""

from epsm_db import epc_heating as _target
from epsm_db.epc_heating import *  # noqa: F401,F403


def __getattr__(name):
    return getattr(_target, name)
