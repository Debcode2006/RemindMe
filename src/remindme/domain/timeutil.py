"""Conversion between local wall-clock time and UTC instants, with DST edge-case detection.

With `tz=None` the system's local time zone is used (what the user sees on their clock). An
explicit `tz` exists so the rules can be tested against zones that observe daylight saving.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta, tzinfo
from enum import StrEnum


class LocalKind(StrEnum):
    OK = "ok"
    AMBIGUOUS = "ambiguous"  # the wall time happens twice (clocks go back)
    NONEXISTENT = "nonexistent"  # the wall time is skipped (clocks go forward)


@dataclass(frozen=True, slots=True)
class LocalResolution:
    instant: int
    kind: LocalKind


def _timestamp(naive: datetime, tz: tzinfo | None, fold: int) -> float:
    candidate = naive.replace(fold=fold)
    if tz is not None:
        candidate = candidate.replace(tzinfo=tz)
    return candidate.timestamp()  # a naive value is read as system local time


def _wall_clock(instant: float, tz: tzinfo | None) -> datetime:
    return datetime.fromtimestamp(instant, tz).replace(tzinfo=None, fold=0)


def local_to_instant(naive: datetime, tz: tzinfo | None = None) -> LocalResolution:
    """Resolve a local wall-clock time to a UTC instant.

    An ambiguous time resolves to its first occurrence. A nonexistent time resolves using the
    offset from before the change, which lands on the same wall time shifted forward. Callers
    should warn the user whenever `kind` is not OK.
    """
    if naive.tzinfo is not None:
        raise ValueError("expected a naive datetime")
    first = _timestamp(naive, tz, 0)
    second = _timestamp(naive, tz, 1)
    if first == second:
        return LocalResolution(int(first), LocalKind.OK)
    exists = _wall_clock(first, tz) == naive.replace(fold=0)
    kind = LocalKind.AMBIGUOUS if exists else LocalKind.NONEXISTENT
    return LocalResolution(int(first), kind)


def instant_to_local(instant: int, tz: tzinfo | None = None) -> datetime:
    """Return the instant as an aware datetime in the local (or given) time zone."""
    return datetime.fromtimestamp(instant, tz).astimezone(tz)


def next_day_at(instant: int, hour: int, minute: int = 0, tz: tzinfo | None = None) -> int:
    """The instant of `hour:minute` local time on the day after `instant` (e.g. tomorrow 09:00).

    A wall time skipped or repeated by a DST change resolves as in `local_to_instant`.
    """
    local = datetime.fromtimestamp(instant, tz).replace(tzinfo=None)
    target = (local + timedelta(days=1)).replace(hour=hour, minute=minute, second=0, microsecond=0)
    return local_to_instant(target, tz).instant
