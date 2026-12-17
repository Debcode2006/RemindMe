"""How times are written in the windows. Pure functions; no Qt, so they are easy to test."""

from datetime import tzinfo

from remindme.domain.timeutil import instant_to_local

MINUTE = 60
HOUR = 60 * MINUTE
DAY = 24 * HOUR


def format_when(instant: int, now: int, tz: tzinfo | None = None) -> str:
    """A short local time with a day word when one fits.

    'Today 14:30', 'Tomorrow 09:00', 'Yesterday 18:00', 'Mon 21 Dec 14:30', '3 Jan 2028 09:00'.
    """
    when = instant_to_local(instant, tz)
    today = instant_to_local(now, tz).date()
    clock = when.strftime("%H:%M")
    days = (when.date() - today).days
    if days == 0:
        return f"Today {clock}"
    if days == 1:
        return f"Tomorrow {clock}"
    if days == -1:
        return f"Yesterday {clock}"
    if when.year == today.year:
        return f"{when.strftime('%a')} {when.day} {when.strftime('%b')} {clock}"
    return f"{when.day} {when.strftime('%b %Y')} {clock}"


def describe_overdue(seconds: int) -> str:
    """'due now', '5 min overdue', '2 h 5 min overdue', '1 day overdue', '3 days overdue'."""
    if seconds < MINUTE:
        return "due now"
    if seconds < HOUR:
        return f"{seconds // MINUTE} min overdue"
    if seconds < DAY:
        hours, minutes = divmod(seconds // MINUTE, 60)
        return f"{hours} h overdue" if minutes == 0 else f"{hours} h {minutes} min overdue"
    days = seconds // DAY
    return f"{days} day overdue" if days == 1 else f"{days} days overdue"
