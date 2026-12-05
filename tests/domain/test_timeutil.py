from datetime import UTC, datetime
from zoneinfo import ZoneInfo

import pytest

from remindme.domain.timeutil import LocalKind, instant_to_local, local_to_instant

NEW_YORK = ZoneInfo("America/New_York")
KOLKATA = ZoneInfo("Asia/Kolkata")


def utc(*args) -> int:
    return int(datetime(*args, tzinfo=UTC).timestamp())


class TestLocalToInstant:
    def test_ordinary_time(self):
        res = local_to_instant(datetime(2026, 6, 15, 12, 0), NEW_YORK)
        assert res.kind is LocalKind.OK
        assert res.instant == utc(2026, 6, 15, 16, 0)

    def test_zone_without_dst(self):
        res = local_to_instant(datetime(2026, 11, 15, 16, 0), KOLKATA)
        assert res.kind is LocalKind.OK
        assert res.instant == utc(2026, 11, 15, 10, 30)

    def test_skipped_time_is_flagged_and_shifted_forward(self):
        # 2026-03-08: 02:00 -> 03:00 in New York, so 02:30 does not exist.
        res = local_to_instant(datetime(2026, 3, 8, 2, 30), NEW_YORK)
        assert res.kind is LocalKind.NONEXISTENT
        assert res.instant == utc(2026, 3, 8, 7, 30)  # shows as 03:30 EDT

    def test_repeated_time_is_flagged_and_resolves_to_the_first_occurrence(self):
        # 2026-11-01: 02:00 -> 01:00 in New York, so 01:30 happens twice.
        res = local_to_instant(datetime(2026, 11, 1, 1, 30), NEW_YORK)
        assert res.kind is LocalKind.AMBIGUOUS
        assert res.instant == utc(2026, 11, 1, 5, 30)  # 01:30 EDT, before the clocks go back

    def test_times_next_to_the_transitions_are_ordinary(self):
        assert local_to_instant(datetime(2026, 3, 8, 1, 59), NEW_YORK).kind is LocalKind.OK
        assert local_to_instant(datetime(2026, 3, 8, 3, 0), NEW_YORK).kind is LocalKind.OK
        assert local_to_instant(datetime(2026, 11, 1, 0, 59), NEW_YORK).kind is LocalKind.OK
        assert local_to_instant(datetime(2026, 11, 1, 2, 0), NEW_YORK).kind is LocalKind.OK

    def test_aware_input_is_rejected(self):
        with pytest.raises(ValueError):
            local_to_instant(datetime(2026, 1, 1, tzinfo=UTC))

    def test_system_local_time_round_trips(self):
        naive = datetime(2026, 11, 15, 16, 0)
        res = local_to_instant(naive)
        assert instant_to_local(res.instant).replace(tzinfo=None) == naive


class TestInstantToLocal:
    def test_converts_to_the_given_zone(self):
        local = instant_to_local(utc(2026, 11, 15, 10, 30), KOLKATA)
        assert (local.hour, local.minute) == (16, 0)
        assert local.utcoffset().total_seconds() == 5.5 * 3600

    def test_result_is_timezone_aware(self):
        assert instant_to_local(utc(2026, 1, 1, 0, 0)).tzinfo is not None
