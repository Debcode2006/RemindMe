from datetime import UTC, datetime
from zoneinfo import ZoneInfo

import pytest

from remindme.ui.formatting import describe_overdue, format_when

KOLKATA = ZoneInfo("Asia/Kolkata")


def ist(*args) -> int:
    return int(datetime(*args, tzinfo=KOLKATA).astimezone(UTC).timestamp())


NOW = ist(2026, 12, 17, 15, 0)  # Thursday 17 Dec 2026, 15:00 IST


class TestFormatWhen:
    @pytest.mark.parametrize(
        ("instant", "expected"),
        [
            (ist(2026, 12, 17, 18, 30), "Today 18:30"),
            (ist(2026, 12, 17, 9, 5), "Today 09:05"),
            (ist(2026, 12, 18, 9, 0), "Tomorrow 09:00"),
            (ist(2026, 12, 16, 23, 59), "Yesterday 23:59"),
            (ist(2026, 12, 21, 14, 30), "Mon 21 Dec 14:30"),
            (ist(2026, 3, 2, 8, 0), "Mon 2 Mar 08:00"),
            (ist(2027, 1, 3, 9, 0), "3 Jan 2027 09:00"),
        ],
    )
    def test_relative_day_words_and_dates(self, instant, expected):
        assert format_when(instant, NOW, KOLKATA) == expected

    def test_day_words_follow_local_midnight_not_utc(self):
        # 00:30 IST on 18 Dec is still 17 Dec in UTC, but it is "Tomorrow" on the user's clock
        assert format_when(ist(2026, 12, 18, 0, 30), NOW, KOLKATA) == "Tomorrow 00:30"


class TestDescribeOverdue:
    @pytest.mark.parametrize(
        ("seconds", "expected"),
        [
            (0, "due now"),
            (59, "due now"),
            (60, "1 min overdue"),
            (59 * 60 + 59, "59 min overdue"),
            (3600, "1 h overdue"),
            (2 * 3600 + 5 * 60, "2 h 5 min overdue"),
            (24 * 3600, "1 day overdue"),
            (3 * 24 * 3600 + 7200, "3 days overdue"),
        ],
    )
    def test_buckets(self, seconds, expected):
        assert describe_overdue(seconds) == expected
