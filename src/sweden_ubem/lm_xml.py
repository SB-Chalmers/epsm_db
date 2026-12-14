"""Deprecated: import :mod:`epsm_db.lm_xml` instead."""

from epsm_db import lm_xml as _target
from epsm_db.lm_xml import *  # noqa: F401,F403


def __getattr__(name):
    return getattr(_target, name)
