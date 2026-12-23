"""The per-user "start with Windows" registry entry (no administrator rights needed).

The installer writes the same value, so its checkbox and the Settings dialog agree. See
docs/ARCHITECTURE.md section 8.
"""

import sys
import winreg
from pathlib import Path

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
VALUE_NAME = "RemindMe"


def launch_command() -> str:
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}" --background'
    pythonw = Path(sys.executable).with_name("pythonw.exe")  # running from source: no console
    return f'"{pythonw}" -m remindme --background'


def is_enabled(value_name: str = VALUE_NAME) -> bool:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            winreg.QueryValueEx(key, value_name)
    except FileNotFoundError:
        return False
    return True


def set_enabled(enabled: bool, value_name: str = VALUE_NAME) -> None:
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
        if enabled:
            winreg.SetValueEx(key, value_name, 0, winreg.REG_SZ, launch_command())
        elif is_enabled(value_name):
            winreg.DeleteValue(key, value_name)
