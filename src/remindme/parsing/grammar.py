"""Turns a sentence such as "call mum tomorrow at 5 pm" into a title and a due time.

Deterministic and local. Whatever the parser had to assume is reported in `warnings`, and text
without a recognisable time gives `due=None`: it never guesses silently. Times are naive local
wall-clock values. See docs/ARCHITECTURE.md section 9.
"""

import calendar
import re
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

MAX_INPUT = 1000
DEFAULT_TIME = time(9, 0)

_MONTHS = {
    name.lower(): number
    for names in (calendar.month_name, calendar.month_abbr)
    for number, name in enumerate(names)
    if name
} | {"sept": 9}
_WEEKDAYS = {name.lower(): number for number, name in enumerate(calendar.day_name)} | {
    "mon": 0,
    "tue": 1,
    "tues": 1,
    "wed": 2,
    "thu": 3,
    "thur": 3,
    "thurs": 3,
    "fri": 4,
    "sat": 5,
    "sun": 6,
}
_NUMBERS = {
    word: number
    for number, word in enumerate(
        [
            "one",
            "two",
            "three",
            "four",
            "five",
            "six",
            "seven",
            "eight",
            "nine",
            "ten",
            "eleven",
            "twelve",
        ],
        start=1,
    )
} | {"a": 1, "an": 1, "fifteen": 15, "twenty": 20, "thirty": 30, "forty five": 45, "half an": 0.5}
_UNIT_MINUTES = {"m": 1, "h": 60}
_PART_TIMES = {
    "morning": time(9, 0),
    "afternoon": time(15, 0),
    "evening": time(18, 0),
    "night": time(20, 0),
}


def _any(words) -> str:
    return "|".join(sorted(words, key=len, reverse=True))


def _re(pattern: str) -> re.Pattern:
    return re.compile(pattern, re.IGNORECASE)


_NUM = rf"(?:\d{{1,6}}(?:\.\d{{1,2}})?|{_any(_NUMBERS)})"
_UNIT = r"(?:minutes?|mins?|hours?|hrs?|days?|weeks?|months?)"
_AMOUNT = rf"{_NUM}\s*{_UNIT}"
_MONTH = rf"(?P<month>{_any(_MONTHS)})\.?"
_DAY = r"(?P<day>\d{1,2})(?:st|nd|rd|th)?"
_YEAR = r"(?:,?\s+(?P<year>20\d\d)(?![:\d]))?"
_PART = r"(?P<part>morning|afternoon|evening|night)"

_LEAD_IN = _re(
    r"^(?:please\s+)?(?:remind\s+me|reminder|don'?t\s+let\s+me\s+forget)\b[\s:,]*"
    r"(?:(?:to|that|about)\b\s*)?"
)
_RELATIVE = _re(
    rf"\b(?:in|after)\s+(?P<a>{_AMOUNT}(?:\s*(?:and|,)?\s*{_AMOUNT})?)\b"
    rf"|\b(?P<b>{_AMOUNT})\s+from\s+now\b"
)
_AMOUNT_PARTS = _re(rf"(?P<num>{_NUM})\s*(?P<unit>{_UNIT})\b")
_REPEATING = _re(
    rf"\b(?:every\s*(?:other\s+)?(?:day|week|month|year|hour|morning|evening|night|weekday"
    rf"|{_any(_WEEKDAYS)})|daily|weekly|monthly)\b"
)

_DAY_WORD = _re(
    r"\b(?:on\s+|by\s+)?(?P<word>day\s+after\s+tomorrow|tomorrow|tmrw|tmr|today|tonight"
    r"|this\s+(?:morning|afternoon|evening)|next\s+week|next\s+month)\b"
)
_WEEKDAY = _re(
    rf"\b(?:(?:on|by)\s+)?(?:(?P<which>this|next|coming)\s+)?(?P<name>{_any(_WEEKDAYS)})\b"
)
_DAY_MONTH = _re(rf"\b(?:(?:on|by)\s+)?(?:the\s+)?{_DAY}\s+(?:of\s+)?{_MONTH}\b{_YEAR}")
_MONTH_DAY = _re(rf"\b(?:(?:on|by)\s+)?{_MONTH}\s+(?:the\s+)?{_DAY}\b(?!:){_YEAR}")
_DAY_ONLY = _re(r"\b(?:on|by)\s+the\s+(?P<day>\d{1,2})(?:st|nd|rd|th)\b")
_ISO = _re(r"\b(?:(?:on|by)\s+)?(?P<year>20\d\d)-(?P<month>\d{1,2})-(?P<day>\d{1,2})\b")
_NUMERIC = _re(
    r"(?<![\d/])(?:(?:on|by)\s+)?(?P<day>\d{1,2})/(?P<month>\d{1,2})(?:/(?P<year>20\d\d|\d\d))?"
    r"(?![\d/])"
)

_AT = r"(?:(?:\bat|\bby|@)\s*)?"
_MERIDIEM_TIME = _re(
    rf"{_AT}(?<![\d:.])(?P<h>\d{{1,2}})(?:[:.](?P<m>\d\d))?\s*(?P<ap>[ap])\.?m\b\.?"
)
_CLOCK_TIME = _re(rf"{_AT}(?<![\d:.])(?P<h>\d{{1,2}}):(?P<m>\d\d)(?![\d:])")
_BARE_HOUR = _re(
    r"(?:\b(?:at|by)|@)\s*(?P<h>\d{1,2})(?:\s*o'?clock)?(?![\d:/%]|\.\d|st|nd|rd|th)\b"
)
_WORD_TIME = _re(rf"{_AT}\b(?P<word>noon|midday|midnight)\b")
_LOOSE_PART = _re(rf"\b(?:in\s+the|at)\s+{_PART}\b")
_FOLLOWING_PART = _re(rf"\s+{_PART}\b")


@dataclass(frozen=True, slots=True)
class ParseResult:
    title: str
    due: datetime | None
    warnings: tuple[str, ...] = ()


class _Impossible(Exception):  # noqa: N818
    """A date or time was written that does not exist, such as 31 February or 25:00."""


def parse(text: str, now: datetime, default_time: time = DEFAULT_TIME) -> ParseResult:
    """Interpret `text` relative to `now` (naive local time)."""
    text = " ".join(text[:MAX_INPUT].split())
    text = _LEAD_IN.sub("", text, count=1)
    try:
        return _Parser(text, now, default_time).run()
    except (_Impossible, OverflowError, ValueError):
        return ParseResult(
            _tidy(text), None, ("That date or time does not exist. Choose one below.",)
        )


class _Parser:
    def __init__(self, text: str, now: datetime, default_time: time):
        self.text = text
        self.now = now
        self.today = now.date()
        self.default_time = default_time
        self.warnings: list[str] = []
        self.part: str | None = None  # morning / afternoon / evening / night
        self.next_day = False

    def run(self) -> ParseResult:
        if _REPEATING.search(self.text):
            self.warnings.append("Repeating reminders are not supported; this one happens once.")

        relative = self._relative()
        if isinstance(relative, datetime):
            return self._result(relative)

        day = relative or self._date()
        at = self._time(day)
        if day is None and at is None:
            self.warnings.append("No date or time found. Choose one below.")
            return self._result(None)
        if at is None:
            at = _PART_TIMES[self.part] if self.part else self.default_time
            self.warnings.append(f"No time given; using {at:%H:%M}.")
        if day is None:
            day = self.today
            if datetime.combine(day, at) <= self.now:
                day += timedelta(days=1)
                self.warnings.append(f"{at:%H:%M} has passed today; using tomorrow.")
        due = datetime.combine(day, at) + timedelta(days=self.next_day)
        if due <= self.now:
            self.warnings.append("That time has already passed.")
        return self._result(due)

    def _result(self, due: datetime | None) -> ParseResult:
        return ParseResult(_tidy(self.text), due, tuple(self.warnings))

    def _cut(self, match: re.Match) -> None:
        """Remove a recognised expression, so what remains is the title."""
        self.text = f"{self.text[: match.start()]} \0 {self.text[match.end() :]}"

    # -- relative ----------------------------------------------------------------------------

    def _relative(self) -> datetime | date | None:
        """`in 2 hours` is an exact time; `in 3 days` is a date that may still have a time."""
        match = _RELATIVE.search(self.text)
        if match is None:
            return None
        minutes = 0.0
        day = self.today
        whole_days = True
        for part in _AMOUNT_PARTS.finditer(match["a"] or match["b"]):
            word = part["num"].lower()
            number = _NUMBERS[word] if word in _NUMBERS else float(word)
            unit = part["unit"].lower()
            if unit.startswith("mo"):
                if number != int(number):
                    raise _Impossible
                day = _add_months(day, int(number))
            elif unit[0] in "dw":
                days = number * (7 if unit[0] == "w" else 1)
                whole_days = whole_days and days == int(days)
                day += timedelta(days=int(days))
                minutes += (days - int(days)) * 24 * 60
            else:
                minutes += number * _UNIT_MINUTES[unit[0]]
                whole_days = False
        self._cut(match)
        if whole_days:
            return day
        exact = datetime.combine(day, self.now.time()) + timedelta(minutes=minutes)
        if exact.second or exact.microsecond:  # round up: never earlier than asked for
            exact = exact.replace(second=0, microsecond=0) + timedelta(minutes=1)
        return exact

    # -- date --------------------------------------------------------------------------------

    def _date(self) -> date | None:
        found: list[tuple[re.Match, object]] = []
        for pattern, resolve in (
            (_ISO, self._calendar_date),
            (_DAY_MONTH, self._calendar_date),
            (_MONTH_DAY, self._calendar_date),
            (_DAY_ONLY, self._day_only),
            (_DAY_WORD, self._day_word),
            (_WEEKDAY, self._weekday),
        ):
            for match in pattern.finditer(self.text):
                if pattern is _WEEKDAY and _is_ordinary_word(match):
                    continue
                if all(match.end() <= m.start() or match.start() >= m.end() for m, _ in found):
                    found.append((match, resolve))
        if not found:  # "1/2" is as often a fraction as a date, so it is only the last resort
            match = _NUMERIC.search(self.text)
            if match is None:
                return None
            found.append((match, self._numeric))

        match, resolve = max(found, key=lambda item: item[0].start())
        if len(found) > 1:
            self.warnings.append(f"More than one date found; using “{match.group().strip()}”.")
        day = resolve(match)
        following = _FOLLOWING_PART.match(self.text, match.end())
        if following:
            self.part = following["part"].lower()
            self.text = self.text[: following.start()] + self.text[following.end() :]
        self._cut(match)
        return day

    def _day_word(self, match: re.Match) -> date:
        word = " ".join(match["word"].lower().split())
        if word.startswith("day after"):
            return self.today + timedelta(days=2)
        if word in ("tomorrow", "tmrw", "tmr"):
            return self.today + timedelta(days=1)
        if word == "next week":
            return self.today + timedelta(days=7)
        if word == "next month":
            return _add_months(self.today, 1)
        if word == "tonight":
            self.part = "night"
        elif word.startswith("this"):
            self.part = word.split()[1]
        return self.today

    def _weekday(self, match: re.Match) -> date:
        ahead = (_WEEKDAYS[match["name"].lower()] - self.today.weekday()) % 7
        if (match["which"] or "").lower() == "next":
            # "next friday" is the one in next week; people differ on this, so say which it is.
            monday = self.today + timedelta(days=7 - self.today.weekday())
            day = monday + timedelta(days=_WEEKDAYS[match["name"].lower()])
            self.warnings.append(f"Reading “next {match['name']}” as {day:%a} {day.day} {day:%b}.")
            return day
        if ahead == 0:
            ahead = 7
            self.warnings.append(f"Today is {self.today:%A}; using next week.")
        return self.today + timedelta(days=ahead)

    def _calendar_date(self, match: re.Match) -> date:
        month = match["month"].lower()
        number = _MONTHS[month] if month in _MONTHS else int(month)
        return self._with_year(match["year"], number, int(match["day"]))

    def _numeric(self, match: re.Match) -> date:
        day, month = int(match["day"]), int(match["month"])
        if month > 12 >= day:
            day, month = month, day
        found = self._with_year(match["year"], month, day)
        self.warnings.append(f"Reading “{match.group().strip()}” as {found.day} {found:%B}.")
        return found

    def _with_year(self, year: str | None, month: int, day: int) -> date:
        if year:
            return date(int(year) + (2000 if len(year) == 2 else 0), month, day)
        if not (1 <= month <= 12 and 1 <= day <= 31):
            raise _Impossible
        if (month, day) >= (self.today.month, self.today.day):
            return date(self.today.year, month, day)
        found = date(self.today.year + 1, month, day)
        self.warnings.append(f"That date has passed this year; using {found.year}.")
        return found

    def _day_only(self, match: re.Match) -> date:
        day = int(match["day"])
        base = self.today if day >= self.today.day else _add_months(self.today.replace(day=1), 1)
        return base.replace(day=day)

    # -- time --------------------------------------------------------------------------------

    def _time(self, day: date | None) -> time | None:
        loose = _LOOSE_PART.search(self.text)
        if loose and self.part is None:
            self.part = loose["part"].lower()
            self._cut(loose)

        times = list(_MERIDIEM_TIME.finditer(self.text))
        if times:
            match = times[-1]
            if len(times) > 1:
                self.warnings.append(f"More than one time found; using “{match.group().strip()}”.")
            hour = int(match["h"])
            if not 1 <= hour <= 12:
                raise _Impossible
            self._cut(match)
            return time(hour % 12 + (12 if match["ap"].lower() == "p" else 0), int(match["m"] or 0))

        match = _WORD_TIME.search(self.text)
        if match:
            self._cut(match)
            if match["word"].lower() != "midnight":
                return time(12, 0)
            if day == self.today:  # the midnight that ends today, not the one already gone
                self.next_day = True
            elif day is not None:
                self.warnings.append(f"Midnight is the start of {day:%A}.")
            return time(0, 0)

        match = _CLOCK_TIME.search(self.text) or _BARE_HOUR.search(self.text)
        if match is None:
            if self.part and day is None:
                return _PART_TIMES[self.part]
            return None
        self._cut(match)
        hour, minute = int(match["h"]), int(match.groupdict().get("m") or 0)
        if hour == 0 or hour > 12 or match["h"].startswith("0"):
            return time(hour, minute)
        return self._either_half(day, hour, minute)

    def _either_half(self, day: date | None, hour: int, minute: int) -> time:
        """Settle an hour written without AM or PM, and say what was assumed."""
        morning, evening = time(hour % 12, minute), time(hour % 12 + 12, minute)
        if self.part == "morning":
            return morning
        if self.part == "night" and hour in (12, 1, 2, 3, 4):
            chosen = morning
        elif self.part:
            return evening
        elif day is None or day == self.today:
            options = [t for t in (morning, evening) if datetime.combine(self.today, t) > self.now]
            chosen = options[0] if options else morning
        else:
            chosen = morning if 7 <= hour <= 11 else evening
        self.warnings.append(f"No AM or PM given; using {chosen:%H:%M}.")
        return chosen


def _is_ordinary_word(match: re.Match) -> bool:
    """`sat` and `sun` are only days when something says so ("on sat", "next sun")."""
    return match["name"].lower() in ("sat", "sun") and match["name"] == match.group()


def _add_months(day: date, months: int) -> date:
    years, month = divmod(day.month - 1 + months, 12)
    year = day.year + years
    if year > 9999:
        raise _Impossible
    return date(year, month + 1, min(day.day, calendar.monthrange(year, month + 1)[1]))


def _tidy(text: str) -> str:
    """The title: the text around the cut expressions, without dangling joining words."""
    text = re.sub(r"(?:\b(?:at|on|by|till|until)\s+)?\0", " ", text, flags=re.IGNORECASE)
    text = " ".join(text.split())
    text = re.sub(r"\s+([,.;!?])", r"\1", text)
    text = re.sub(r"^(?:(?:to|that|about)\b|[\s,.;:-])+", "", text, flags=re.IGNORECASE)
    text = re.sub(r"[\s,.;:-]+$", "", text)
    return text[:1].upper() + text[1:]
