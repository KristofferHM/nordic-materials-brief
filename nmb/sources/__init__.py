"""Source adapters. Each returns a stats dict and writes through ``nmb.db``."""

from __future__ import annotations

from . import doffin, echa, eurlex, ted

__all__ = ["ted", "eurlex", "doffin", "echa"]
