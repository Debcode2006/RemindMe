from datetime import UTC, datetime
from zoneinfo import ZoneInfo

import pytest

from remindme.domain.timeutil import LocalKind, instant_to_local, local_to_instant, next_day_at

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


class TestNextDayAt:
    def test_late_evening_goes_to_the_next_calendar_day(self):
        # 23:30 IST on 15 June -> 09:00 IST on 16 June (03:30 UTC)
        now = utc(2026, 6, 15, 18, 0)
        assert next_day_at(now, 9, tz=KOLKATA) == utc(2026, 6, 16, 3, 30)

    def test_just_after_midnight_still_means_the_following_day(self):
        # 00:30 IST on 16 June -> 09:00 IST on 17 June, not later the same morning
        now = utc(2026, 6, 15, 19, 0)
        assert next_day_at(now, 9, tz=KOLKATA) == utc(2026, 6, 17, 3, 30)

    def test_minutes_and_seconds_are_reset(self):
        now = utc(2026, 6, 15, 12, 34, 56)
        assert next_day_at(now, 9, 15, tz=KOLKATA) == utc(2026, 6, 16, 3, 45)

    def test_across_spring_forward_keeps_the_local_wall_time(self):
        # 8 March 2026 is the US spring-forward day: 09:00 EDT is 13:00 UTC, not 14:00
        now = utc(2026, 3, 7, 17, 0)  # 12:00 EST on 7 March
        assert next_day_at(now, 9, tz=NEW_YORK) == utc(2026, 3, 8, 13, 0)
