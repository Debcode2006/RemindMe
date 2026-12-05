"""Domain errors. Messages are user-facing so every window shows the same wording."""

from enum import StrEnum

from remindme.domain.rules_limits import MAX_TITLE_LENGTH


class Violation(StrEnum):
    EMPTY_TITLE = "empty_title"
    TITLE_TOO_LONG = "title_too_long"
    DUE_IN_PAST = "due_in_past"
    NOT_PENDING = "not_pending"
    NOT_COMPLETED = "not_completed"
    NOT_DELETED = "not_deleted"
    ALREADY_DELETED = "already_deleted"
    NOTHING_TO_CHANGE = "nothing_to_change"


MESSAGES = {
    Violation.EMPTY_TITLE: "Enter what you want to be reminded about.",
    Violation.TITLE_TOO_LONG: f"The title can be at most {MAX_TITLE_LENGTH} characters.",
    Violation.DUE_IN_PAST: "That time has already passed. Choose a time in the future.",
    Violation.NOT_PENDING: "Only pending reminders can be changed this way.",
    Violation.NOT_COMPLETED: "Only completed reminders can be reopened.",
    Violation.NOT_DELETED: "This reminder has not been deleted.",
    Violation.ALREADY_DELETED: "This reminder has already been deleted.",
    Violation.NOTHING_TO_CHANGE: "Nothing to change.",
}


class RuleViolation(Exception):  # noqa: N818 - reads better than RuleViolationError
    """An action is not allowed by the reminder rules."""

    def __init__(self, code: Violation):
        super().__init__(MESSAGES[code])
        self.code = code


class ReminderNotFound(LookupError):
    def __init__(self, reminder_id: int):
        super().__init__(f"Reminder {reminder_id} does not exist.")
        self.reminder_id = reminder_id
