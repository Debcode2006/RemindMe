from datetime import datetime, time

import pytest

from remindme.parsing.grammar import parse

NOW = datetime(2026, 12, 23, 11, 0, 20)  # a Wednesday


def due(*args) -> datetime:
    return datetime(2026, 12, *args) if len(args) == 3 else datetime(*args)


# Phrases that leave nothing to guess: no warnings.
CLEAR = [
    ("Remind me to review the paper tomorrow at 10 AM.", "Review the paper", due(24, 10, 0)),
    ("Submit the internship report in 2 hours", "Submit the internship report", due(23, 13, 1)),
    ("call mum in 30 minutes", "Call mum", due(23, 11, 31)),
    ("remind me in half an hour to stretch", "Stretch", due(23, 11, 31)),
    ("check the oven in 1 hour 30 minutes", "Check the oven", due(23, 12, 31)),
    ("standup 10 mins from now", "Standup", due(23, 11, 11)),
    ("pay rent in 3 days at 5pm", "Pay rent", due(26, 17, 0)),
    ("today at 5 pm submit form", "Submit form", due(23, 17, 0)),
    ("friday 18:30 dinner with Sam", "Dinner with Sam", due(25, 18, 30)),
    ("on 28 december at 4:15 p.m. call the bank", "Call the bank", due(28, 16, 15)),
    ("Dec 31st at 23:00 fireworks", "Fireworks", due(31, 23, 0)),
    ("exam on 3 march 2027 at 09:30", "Exam", due(2027, 3, 3, 9, 30)),
    ("release 2027-01-15 at 14:00", "Release", due(2027, 1, 15, 14, 0)),
    ("lunch tomorrow at noon", "Lunch", due(24, 12, 0)),
    ("tonight at 9 watch the match", "Watch the match", due(23, 21, 0)),
    ("tonight at midnight backup", "Backup", due(24, 0, 0)),
    ("gym tomorrow morning at 7", "Gym", due(24, 7, 0)),
    ("day after tomorrow at 8am bins out", "Bins out", due(25, 8, 0)),
    ("at 22:00 lock the door", "Lock the door", due(23, 22, 0)),
]

# Phrases where something was assumed: the last value must appear in the warnings.
ASSUMED = [
    ("water plants tomorrow", "Water plants", due(24, 9, 0), "No time given"),
    ("finish assignment in 3 days", "Finish assignment", due(26, 9, 0), "No time given"),
    ("plan trip next week", "Plan trip", due(30, 9, 0), "No time given"),
    ("call dad tomorrow evening", "Call dad", due(24, 18, 0), "No time given"),
    ("movie tonight", "Movie", due(23, 20, 0), "No time given"),
    ("meet Priya tomorrow at 5", "Meet Priya", due(24, 17, 0), "No AM or PM"),
    ("ring home at 5", "Ring home", due(23, 17, 0), "No AM or PM"),
    ("take pills at 9 am", "Take pills", due(24, 9, 0), "using tomorrow"),
    ("next monday at 9:30 am sync", "Sync", due(28, 9, 30), "next monday"),
    ("report next friday at 1 pm", "Report", due(2027, 1, 1, 13, 0), "next friday"),
    ("wednesday 3pm review", "Review", due(30, 15, 0), "next week"),
    ("call mentor on 15 november at 4 PM", "Call mentor", due(2027, 11, 15, 16, 0), "2027"),
    ("tax 5/1 at 10 am", "Tax", due(2027, 1, 5, 10, 0), "5 January"),
    ("today at 9 am call", "Call", due(23, 9, 0), "already passed"),
    ("every day at 8 pm journal", "Every day journal", due(23, 20, 0), "Repeating"),
    ("log 3 am outage tomorrow at 11 am", "Log 3 am outage", due(24, 11, 0), "More than one"),
    ("send Monday notes tomorrow at 1pm", "Send Monday notes", due(24, 13, 0), "More than one"),
]


@pytest.mark.parametrize(("text", "title", "when"), CLEAR)
def test_clear_phrases(text, title, when):
    result = parse(text, NOW)
    assert (result.title, result.due, result.warnings) == (title, when, ())


@pytest.mark.parametrize(("text", "title", "when", "warning"), ASSUMED)
def test_assumptions_are_reported(text, title, when, warning):
    result = parse(text, NOW)
    assert (result.title, result.due) == (title, when)
    assert warning in " ".join(result.warnings)


@pytest.mark.parametrize(
    "text",
    [
        "buy milk",
        "I sat in the sun",
        "call room 2045",
        "exam on 31 february",
        "run at 25:00",
        "nap in 99999999 days",
        "",
    ],
)
def test_no_usable_time_is_never_guessed(text):
    result = parse(text, NOW)
    assert result.due is None
    assert result.warnings


def test_date_only_uses_the_configured_default_time():
    assert parse("dentist tomorrow", NOW, time(7, 30)).due == due(24, 7, 30)


def test_very_long_input_is_handled():
    assert parse("in 1 hour " * 5000, NOW).due is not None
