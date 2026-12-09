import pytest

from conftest import NOW, make_reminder
from remindme.services.scheduler import CAP_SECONDS, Scheduler
from remindme.services.scheduler_core import Evaluation, Reason


class FakeCore:
    """Replays a scripted sequence of evaluations and records the reasons it was called with."""

    def __init__(self, *results):
        self._results = list(results)
        self.calls: list[tuple[int, Reason]] = []

    def evaluate(self, now, reason):
        self.calls.append((now, reason))
        if isinstance(self._results[0], Exception):
            result = self._results.pop(0)
            raise result
        return self._results.pop(0) if len(self._results) > 1 else self._results[0]


@pytest.fixture
def scheduler(qapp, clock):
    def make(core):
        return Scheduler(core, clock)

    return make


class TestStart:
    def test_evaluates_as_startup_and_arms_the_timer(self, scheduler, clock):
        core = FakeCore(Evaluation([], 30))
        s = scheduler(core)
        s.start()
        assert core.calls == [(NOW, Reason.STARTUP)]
        assert s._timer.isActive()
        assert s._timer.interval() == 30_000

    def test_presents_due_reminders(self, scheduler):
        r = make_reminder(due_at=NOW - 1)
        core = FakeCore(Evaluation([r], CAP_SECONDS))
        s = scheduler(core)
        seen = []
        s.due.connect(seen.append)
        s.start()
        assert seen == [[r]]

    def test_no_signal_when_nothing_is_due(self, scheduler):
        core = FakeCore(Evaluation([], CAP_SECONDS))
        s = scheduler(core)
        seen = []
        s.due.connect(seen.append)
        s.start()
        assert seen == []


class TestTimerFiring:
    def test_ordinary_tick_when_the_gap_is_small(self, scheduler, clock):
        core = FakeCore(Evaluation([], 5), Evaluation([], CAP_SECONDS))
        s = scheduler(core)
        s.start()
        clock.advance(5)
        s._on_timer()
        assert core.calls[-1] == (NOW + 5, Reason.TICK)

    def test_missed_wakeup_is_treated_as_resume(self, scheduler, clock):
        """A gap over 2x the cap between ticks means an event (resume, unlock) was missed."""
        core = FakeCore(Evaluation([], CAP_SECONDS), Evaluation([], CAP_SECONDS))
        s = scheduler(core)
        s.start()
        clock.advance(CAP_SECONDS * 2 + 1)
        s._on_timer()
        assert core.calls[-1] == (NOW + CAP_SECONDS * 2 + 1, Reason.RESUME)


class TestCoalescing:
    def test_notify_queues_a_coalesced_evaluation(self, scheduler):
        core = FakeCore(Evaluation([], CAP_SECONDS), Evaluation([], CAP_SECONDS))
        s = scheduler(core)
        s.start()
        s.notify(Reason.MUTATION)
        assert core.calls == [(NOW, Reason.STARTUP)]  # not yet: still coalescing
        assert s._coalesce.isActive()
        s._on_coalesced()
        assert core.calls[-1] == (NOW, Reason.MUTATION)

    def test_a_resurfacing_reason_outranks_a_non_resurfacing_one_in_the_same_burst(self, scheduler):
        core = FakeCore(Evaluation([], CAP_SECONDS), Evaluation([], CAP_SECONDS))
        s = scheduler(core)
        s.start()
        s.notify(Reason.MUTATION)
        s.notify(Reason.RESUME)  # stronger: arrives after, and wins
        s._on_coalesced()
        assert core.calls[-1] == (NOW, Reason.RESUME)

    def test_a_non_resurfacing_reason_does_not_override_a_queued_resurfacing_one(self, scheduler):
        core = FakeCore(Evaluation([], CAP_SECONDS), Evaluation([], CAP_SECONDS))
        s = scheduler(core)
        s.start()
        s.notify(Reason.RESUME)
        s.notify(Reason.MUTATION)
        s._on_coalesced()
        assert core.calls[-1] == (NOW, Reason.RESUME)


class TestResilience:
    def test_evaluation_failure_still_rearms_the_timer_and_emits_a_signal(self, scheduler):
        core = FakeCore(RuntimeError("db locked"), Evaluation([], CAP_SECONDS))
        s = scheduler(core)
        errors = []
        s.evaluation_failed.connect(errors.append)
        s.start()
        assert errors == [str(Reason.STARTUP)]
        assert s._timer.isActive()
        assert s._timer.interval() == CAP_SECONDS * 1000
