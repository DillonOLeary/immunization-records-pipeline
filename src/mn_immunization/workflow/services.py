"""What a cycle is given: settings, the clock, and every adapter as a port.

`runtime/composition.py` builds the production Services; tests build
theirs from fakes. Nothing in the workflow constructs an adapter, reads the
environment, or reads the clock itself.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

from mn_immunization.workflow.ports import (
    Delivery,
    District,
    Notifier,
    ObjectStore,
    RunLedger,
)
from mn_immunization.workflow.settings import Settings


@dataclass(frozen=True)
class Clock:
    """Wall time (timezone-aware, UTC) for periods, dates, deadlines, and
    ledger stamps. Nothing sleeps: a wait ends the execution, and the
    next tick looks again."""

    now: Callable[[], datetime]


@dataclass(frozen=True)
class Services:
    settings: Settings
    clock: Clock
    new_ledger: Callable[[str], RunLedger]  # run id -> that run's ledger
    objects: ObjectStore
    delivery: Delivery | None  # None: no delivery folder configured
    district: District
    notifier: Notifier | None = None  # None: no import-queue emails
