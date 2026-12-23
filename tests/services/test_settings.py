from datetime import time

from remindme.services.settings import DEFAULT_HOTKEY, DEFAULT_TIME, SettingsService
from remindme.storage.repository import SettingsRepository


def test_defaults_then_saved_values(db):
    settings = SettingsService(SettingsRepository(db))
    assert (settings.hotkey, settings.default_time) == (DEFAULT_HOTKEY, DEFAULT_TIME)
    settings.hotkey = "ctrl+shift+f2"
    settings.default_time = time(7, 30)
    settings.default_time = time(8, 15)  # overwriting works too
    again = SettingsService(SettingsRepository(db))
    assert (again.hotkey, again.default_time) == ("ctrl+shift+f2", time(8, 15))


def test_a_damaged_value_falls_back_to_the_default(db):
    repo = SettingsRepository(db)
    repo.set("default_time", "nonsense")
    assert SettingsService(repo).default_time == DEFAULT_TIME
