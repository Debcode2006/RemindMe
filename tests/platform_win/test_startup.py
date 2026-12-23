from remindme.platform_win import startup


def test_enable_and_disable_round_trip():
    name = "RemindMe-test"  # never touch the user's real entry
    try:
        assert not startup.is_enabled(name)
        startup.set_enabled(True, name)
        assert startup.is_enabled(name)
    finally:
        startup.set_enabled(False, name)
    assert not startup.is_enabled(name)


def test_command_starts_in_the_background():
    assert startup.launch_command().endswith("--background")
