import pytest

from conftest import NOW, make_reminder
from remindme.services.scheduler_core import (
    CAP_SECONDS,
    MIN_DELAY_SECONDS,
    RESURFACE_SECONDS,
    Evaluation,
    Reason,
    SchedulerCore,
)


class FakeRepo:
    """An in-memory stand-in for `ReminderRepository`'s two scheduler queries."""

    def __init__(self, reminders):
        self._reminders = list(reminders)

    def pending_due(self, now):
        due = [r for r in self._reminders if r.status.value == "pending" and r.due_at <= now]
        return sorted(due, key=lambda r: (r.due_at, r.id))

    def earliest_pending_due_after(self, now):
        after = [
            r.due_at for r in self._reminders if r.status.value == "pending" and r.due_at > now
        ]
        return min(after) if after else None


@pytest.fixture
def core():
    def make(*reminders):
        return SchedulerCore(FakeRepo(reminders))

    return make


class TestFreshReminders:
    """A reminder never alerted for its current due time is presented under any reason."""

    @pytest.mark.parametrize(
        "reason",
        [Reason.TICK, Reason.STARTUP, Reason.RESUME, Reason.UNLOCK, Reason.CLOCK, Reason.MUTATION],
    )
    def test_due_reminder_is_presented(self, core, reason):
        r = make_reminder(due_at=NOW - 1)
        evaluation = core(r).evaluate(NOW, reason)
        assert evaluation.present == [r]

    def test_not_yet_due_reminder_is_not_presented(self, core):
        r = make_reminder(due_at=NOW + 1)
        evaluation = core(r).evaluate(NOW, Reason.TICK)
        assert evaluation.present == []

    def test_app_killed_before_due_then_restarted_is_startup(self, core):
        """Due while shut down / app killed before due: surfaced on the next STARTUP."""
        r = make_reminder(due_at=NOW - 10)
        evaluation = core(r).evaluate(NOW, Reason.STARTUP)
        assert evaluation.present == [r]

    def test_multiple_overdue_are_one_consolidated_present(self, core):
        a = make_reminder(id=1, due_at=NOW - 5)
        b = make_reminder(id=2, due_at=NOW - 2)
        c = make_reminder(id=3, due_at=NOW - 1)
        evaluation = core(a, b, c).evaluate(NOW, Reason.STARTUP)
        assert evaluation.present == [a, b, c]  # oldest due first


class TestStaleResurfacing:
    """A reminder already alerted for its current due time, left unresolved."""

    @pytest.mark.parametrize("reason", [Reason.STARTUP, Reason.RESUME, Reason.UNLOCK])
    def test_resurfaces_after_the_interval_on_startup_resume_or_unlock(self, core, reason):
        r = make_reminder(
            due_at=NOW - 100, alerted_for_due_at=NOW - 100, last_surfaced_at=NOW - RESURFACE_SECONDS
        )
        evaluation = core(r).evaluate(NOW, reason)
        assert evaluation.present == [r]

    def test_does_not_resurface_before_the_interval(self, core):
        r = make_reminder(
            due_at=NOW - 100,
            alerted_for_due_at=NOW - 100,
            last_surfaced_at=NOW - RESURFACE_SECONDS + 1,
        )
        evaluation = core(r).evaluate(NOW, Reason.RESUME)
        assert evaluation.present == []

    @pytest.mark.parametrize("reason", [Reason.TICK, Reason.CLOCK, Reason.MUTATION])
    def test_ordinary_tick_or_clock_or_mutation_never_repeats_an_alert(self, core, reason):
        r = make_reminder(due_at=NOW - 100, alerted_for_due_at=NOW - 100, last_surfaced_at=None)
        evaluation = core(r).evaluate(NOW, reason)
        assert evaluation.present == []

    def test_resurfaces_when_never_surfaced_yet(self, core):
        """alerted_for_due_at set but last_surfaced_at missing still counts as unresolved."""
        r = make_reminder(due_at=NOW - 100, alerted_for_due_at=NOW - 100, last_surfaced_at=None)
        evaluation = core(r).evaluate(NOW, Reason.STARTUP)
        assert evaluation.present == [r]


class TestRescheduleAndClock:
    def test_rescheduling_becomes_fresh_again(self, core):
        """Changing due_at clears alerted_for_due_at (domain rule), so it alerts again."""
        r = make_reminder(due_at=NOW - 10, alerted_for_due_at=None, last_surfaced_at=None)
        evaluation = core(r).evaluate(NOW, Reason.MUTATION)
        assert evaluation.present == [r]

    def test_clock_moved_backward_does_not_duplicate_an_alert(self, core):
        """alerted_for_due_at is compared to the reminder's own due_at, not to `now`."""
        r = make_reminder(due_at=NOW, alerted_for_due_at=NOW, last_surfaced_at=NOW)
        evaluation = core(r).evaluate(NOW - 50, Reason.CLOCK)  # clock jumped back
        assert evaluation.present == []


class TestNextDelay:
    def test_no_pending_reminder_waits_the_full_cap(self, core):
        evaluation = core().evaluate(NOW, Reason.TICK)
        assert evaluation == Evaluation([], float(CAP_SECONDS))

    def test_delay_is_clamped_to_the_cap_when_next_due_is_far_away(self, core):
        r = make_reminder(due_at=NOW + CAP_SECONDS * 10)
        evaluation = core(r).evaluate(NOW, Reason.TICK)
        assert evaluation.next_delay == CAP_SECONDS

    def test_delay_is_clamped_to_the_minimum_when_next_due_is_in_the_past(self):
        """Defensive: a repository should never return this, but the clamp must still hold."""

        class BackwardsRepo:
            def pending_due(self, now):
                return []

            def earliest_pending_due_after(self, now):
                return now - 5

        evaluation = SchedulerCore(BackwardsRepo()).evaluate(NOW, Reason.TICK)
        assert evaluation.next_delay == MIN_DELAY_SECONDS

    def test_delay_matches_an_in_range_next_due(self, core):
        r = make_reminder(due_at=NOW + 10)
        evaluation = core(r).evaluate(NOW, Reason.TICK)
        assert evaluation.next_delay == 10
