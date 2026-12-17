import pytest

from conftest import NOW
from remindme.domain.timeutil import next_day_at
from remindme.ui.reminder_dialog import ReminderDialog
from remindme.ui.reschedule_menu import RescheduleMenu


def labels(menu):
    return [a.text() for a in menu.actions() if a.text() and not a.isSeparator()]


@pytest.fixture
def emitted():
    return {"snoozed": [], "rescheduled": []}


def make_menu(clock, emitted, pick=None):
    kwargs = {} if pick is None else {"pick": pick}
    menu = RescheduleMenu(clock, **kwargs)
    menu.snoozed.connect(emitted["snoozed"].append)
    menu.rescheduled.connect(emitted["rescheduled"].append)
    return menu


def trigger(menu, text):
    next(a for a in menu.actions() if a.text() == text).trigger()


class TestRescheduleMenu:
    def test_offers_the_snooze_presets_then_pick(self, qapp, clock, emitted):
        menu = make_menu(clock, emitted)
        assert labels(menu) == [
            "Snooze 10 minutes",
            "Snooze 1 hour",
            "Snooze 3 hours",
            "Tomorrow 09:00",
            "Pick date and time…",
        ]

    @pytest.mark.parametrize(
        ("text", "seconds"),
        [("Snooze 10 minutes", 600), ("Snooze 1 hour", 3600), ("Snooze 3 hours", 10800)],
    )
    def test_relative_presets_emit_seconds_from_now(self, qapp, clock, emitted, text, seconds):
        trigger(make_menu(clock, emitted), text)
        assert emitted == {"snoozed": [seconds], "rescheduled": []}

    def test_tomorrow_morning_is_computed_when_chosen_not_when_built(self, qapp, clock, emitted):
        menu = make_menu(clock, emitted)
        clock.advance(2 * 24 * 3600)  # the menu was built days ago; it must use the time now
        trigger(menu, "Tomorrow 09:00")
        assert emitted["rescheduled"] == [next_day_at(clock.now(), 9)]

    def test_pick_emits_the_chosen_time(self, qapp, clock, emitted):
        asked = []

        def pick(parent, caption, initial):
            asked.append(initial)
            return NOW + 7200

        trigger(make_menu(clock, emitted, pick), "Pick date and time…")
        assert asked == [NOW + 3600]  # suggests an hour from now
        assert emitted["rescheduled"] == [NOW + 7200]

    def test_cancelling_pick_emits_nothing(self, qapp, clock, emitted):
        trigger(make_menu(clock, emitted, lambda *_: None), "Pick date and time…")
        assert emitted == {"snoozed": [], "rescheduled": []}


class TestReminderDialog:
    def test_time_only_dialog_has_no_title(self, qapp):
        dialog = ReminderDialog("Reschedule", NOW + 3600)
        assert dialog.title() is None

    def test_round_trips_the_time_to_the_minute(self, qapp):
        dialog = ReminderDialog("Reschedule", NOW + 3600 + 59)
        assert dialog.due_at() == NOW + 3600 - (NOW + 3600) % 60

    def test_edit_dialog_returns_the_edited_title_and_time(self, qapp):
        dialog = ReminderDialog("Edit", NOW + 3600, title="Old title")
        dialog._title.setText("New title")
        dialog.set_due_at(NOW + 7200)
        assert dialog.title() == "New title"
        assert dialog.due_at() == NOW + 7200 - (NOW + 7200) % 60
