import pytest

from conftest import NOW, make_reminder
from remindme.domain import rules
from remindme.domain.errors import RuleViolation, Violation
from remindme.domain.models import EventKind, ReminderDraft, Status
from remindme.domain.rules_limits import CREATE_GRACE_SECONDS, MAX_TITLE_LENGTH


def violation_of(fn, *args, **kwargs) -> Violation:
    with pytest.raises(RuleViolation) as info:
        fn(*args, **kwargs)
    return info.value.code


class TestTitle:
    def test_is_trimmed_and_whitespace_collapsed(self):
        assert rules.normalize_title("  call \t the\n mentor  ") == "call the mentor"

    def test_control_characters_are_removed(self):
        assert rules.normalize_title("a\x00b\x07c") == "abc"

    @pytest.mark.parametrize("text", ["", "   ", "\n\t", "\x00\x01"])
    def test_empty_titles_are_rejected(self, text):
        assert violation_of(rules.normalize_title, text) is Violation.EMPTY_TITLE

    def test_length_limit(self):
        assert len(rules.normalize_title("x" * MAX_TITLE_LENGTH)) == MAX_TITLE_LENGTH
        assert violation_of(rules.normalize_title, "x" * (MAX_TITLE_LENGTH + 1)) is (
            Violation.TITLE_TOO_LONG
        )

    def test_unicode_is_preserved(self):
        assert rules.normalize_title("  सुबह की बैठक ☕ ") == "सुबह की बैठक ☕"


class TestCreate:
    def test_valid_draft_is_normalised(self):
        out = rules.validate_draft(ReminderDraft("  hello  ", NOW + 60), NOW)
        assert out == ReminderDraft("hello", NOW + 60)

    def test_slightly_past_time_is_accepted(self):
        draft = ReminderDraft("x", NOW - CREATE_GRACE_SECONDS)
        assert rules.validate_draft(draft, NOW).due_at == NOW - CREATE_GRACE_SECONDS

    def test_time_past_the_grace_window_is_rejected(self):
        draft = ReminderDraft("x", NOW - CREATE_GRACE_SECONDS - 1)
        assert violation_of(rules.validate_draft, draft, NOW) is Violation.DUE_IN_PAST


class TestEdit:
    def test_title_only(self):
        r = make_reminder()
        t = rules.edit(r, NOW, title="  New title ")
        assert t.reminder.title == "New title"
        assert t.reminder.due_at == r.due_at
        assert t.event is EventKind.EDITED
        assert t.old_due_at is None and t.new_due_at is None

    def test_due_change_resets_alert_tracking(self):
        r = make_reminder(alerted_for_due_at=NOW - 5, last_surfaced_at=NOW - 5)
        t = rules.edit(r, NOW, due_at=NOW + 7200)
        assert t.reminder.due_at == NOW + 7200
        assert t.reminder.alerted_for_due_at is None
        assert t.reminder.last_surfaced_at is None
        assert (t.old_due_at, t.new_due_at) == (r.due_at, NOW + 7200)

    def test_nothing_changed(self):
        r = make_reminder()
        assert violation_of(rules.edit, r, NOW) is Violation.NOTHING_TO_CHANGE
        assert violation_of(rules.edit, r, NOW, title=r.title) is Violation.NOTHING_TO_CHANGE
        assert violation_of(rules.edit, r, NOW, due_at=r.due_at) is Violation.NOTHING_TO_CHANGE

    def test_new_due_must_be_in_the_future(self):
        assert violation_of(rules.edit, make_reminder(), NOW, due_at=NOW) is Violation.DUE_IN_PAST

    def test_title_of_an_overdue_reminder_can_change_without_a_new_time(self):
        r = make_reminder(due_at=NOW - 500)
        t = rules.edit(r, NOW, title="renamed")
        assert t.reminder.due_at == NOW - 500

    @pytest.mark.parametrize("status", [Status.COMPLETED, Status.DELETED])
    def test_only_pending_reminders_can_be_edited(self, status):
        r = make_reminder(status=status)
        assert violation_of(rules.edit, r, NOW, title="x") is Violation.NOT_PENDING


class TestReschedule:
    def test_moves_the_time_and_records_old_and_new(self):
        r = make_reminder(due_at=NOW - 100)
        t = rules.reschedule(r, NOW + 600, NOW)
        assert t.reminder.due_at == NOW + 600
        assert t.reminder.status is Status.PENDING
        assert t.event is EventKind.RESCHEDULED
        assert (t.old_due_at, t.new_due_at) == (NOW - 100, NOW + 600)

    def test_snooze_uses_its_own_event_kind(self):
        assert rules.reschedule(make_reminder(), NOW + 600, NOW, snooze=True).event is (
            EventKind.SNOOZED
        )

    def test_clears_alert_tracking_so_it_alerts_again(self):
        r = make_reminder(alerted_for_due_at=NOW - 5, last_surfaced_at=NOW - 5)
        t = rules.reschedule(r, NOW + 600, NOW)
        assert t.reminder.alerted_for_due_at is None and t.reminder.last_surfaced_at is None

    def test_must_be_in_the_future(self):
        assert violation_of(rules.reschedule, make_reminder(), NOW, NOW) is Violation.DUE_IN_PAST

    def test_pending_only(self):
        r = make_reminder(status=Status.COMPLETED)
        assert violation_of(rules.reschedule, r, NOW + 5, NOW) is Violation.NOT_PENDING


class TestComplete:
    def test_records_completion_time(self):
        t = rules.complete(make_reminder(), NOW)
        assert t.reminder.status is Status.COMPLETED
        assert t.reminder.completed_at == NOW
        assert t.event is EventKind.COMPLETED

    def test_overdue_reminder_can_be_completed(self):
        assert rules.complete(make_reminder(due_at=NOW - 9999), NOW).reminder.completed_at == NOW

    def test_cannot_complete_twice(self):
        done = rules.complete(make_reminder(), NOW).reminder
        assert violation_of(rules.complete, done, NOW) is Violation.NOT_PENDING


class TestReopen:
    def test_returns_to_pending_with_a_new_time(self):
        done = rules.complete(make_reminder(), NOW - 10).reminder
        t = rules.reopen(done, NOW + 900, NOW)
        assert t.reminder.status is Status.PENDING
        assert t.reminder.completed_at is None
        assert t.reminder.due_at == NOW + 900
        assert t.event is EventKind.REOPENED

    def test_requires_completed_and_a_future_time(self):
        assert violation_of(rules.reopen, make_reminder(), NOW + 5, NOW) is Violation.NOT_COMPLETED
        done = rules.complete(make_reminder(), NOW).reminder
        assert violation_of(rules.reopen, done, NOW, NOW) is Violation.DUE_IN_PAST


class TestDeleteAndRestore:
    @pytest.mark.parametrize("status", [Status.PENDING, Status.COMPLETED])
    def test_delete_remembers_the_previous_status(self, status):
        r = make_reminder(
            status=status, completed_at=NOW - 1 if status is Status.COMPLETED else None
        )
        t = rules.delete(r, NOW)
        assert t.reminder.status is Status.DELETED
        assert t.reminder.prev_status is status
        assert t.reminder.deleted_at == NOW

    @pytest.mark.parametrize("status", [Status.PENDING, Status.COMPLETED])
    def test_restore_returns_to_the_previous_status(self, status):
        r = make_reminder(
            status=status, completed_at=NOW - 1 if status is Status.COMPLETED else None
        )
        back = rules.restore(rules.delete(r, NOW).reminder, NOW + 1).reminder
        assert back.status is status
        assert back.deleted_at is None and back.prev_status is None

    def test_cannot_delete_twice_or_restore_a_live_reminder(self):
        gone = rules.delete(make_reminder(), NOW).reminder
        assert violation_of(rules.delete, gone, NOW) is Violation.ALREADY_DELETED
        assert violation_of(rules.restore, make_reminder(), NOW) is Violation.NOT_DELETED

    def test_deleted_reminders_cannot_be_completed_or_rescheduled(self):
        gone = rules.delete(make_reminder(), NOW).reminder
        assert violation_of(rules.complete, gone, NOW) is Violation.NOT_PENDING
        assert violation_of(rules.reschedule, gone, NOW + 5, NOW) is Violation.NOT_PENDING


class TestAlertTracking:
    def test_marks_the_current_due_time_as_alerted(self):
        r = make_reminder(due_at=NOW - 30)
        t = rules.mark_alerted(r, NOW)
        assert t.reminder.alerted_for_due_at == r.due_at
        assert t.reminder.last_surfaced_at == NOW
        assert t.reminder.updated_at == r.updated_at  # not a user edit
        assert t.event is EventKind.ALERTED

    def test_pending_only(self):
        r = make_reminder(status=Status.COMPLETED)
        assert violation_of(rules.mark_alerted, r, NOW) is Violation.NOT_PENDING


class TestOverdue:
    def test_is_derived_from_pending_and_time(self):
        assert make_reminder(due_at=NOW - 1).is_overdue(NOW)
        assert make_reminder(due_at=NOW).is_overdue(NOW)
        assert not make_reminder(due_at=NOW + 1).is_overdue(NOW)
        assert not make_reminder(due_at=NOW - 1, status=Status.COMPLETED).is_overdue(NOW)
