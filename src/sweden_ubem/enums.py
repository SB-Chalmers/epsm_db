"""Deprecated: import :mod:`epsm_db.enums` instead."""

from epsm_db import enums as _target
from epsm_db.enums import *  # noqa: F401,F403


def __getattr__(name):
    return getattr(_target, name)
