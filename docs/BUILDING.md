# Building and releasing

## Development setup

Windows, Python 3.12:

```powershell
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m pip install --no-deps -e .
.venv\Scripts\python -m remindme          # run from source
```

Checks (CI runs the same): `python -m ruff check .`, `python -m ruff format --check .`,
`python -m pytest`.

## Building the app and installer

```powershell
winget install JRSoftware.InnoSetup       # once; without it only the app folder is built
powershell -ExecutionPolicy Bypass -File packaging\build.ps1
```

This writes `dist\RemindMe\` (the app), `dist\RemindMe-<version>-setup.exe` and its `.sha256` file.

## Releasing

1. Set `__version__` in `src/remindme/__init__.py` and review `docs/RELEASE_NOTES.md`.
2. Build locally and run the manual checks below on the installed app.
3. Check the pinned dependencies for known vulnerabilities, for example with `pip-audit`.
4. Tag the commit `v<version>` and push the tag. `.github/workflows/release.yml` tests, builds and
   publishes the installer. It refuses a tag that does not match the version.

## Manual checks

Automated tests cannot cover these:

- The hotkey opens New Reminder from another application, ready for typing.
- A reminder falling due while you type elsewhere appears on top and does not take the keyboard.
- A reminder falling due while the screen is locked appears after unlocking.
- A reminder falling due during sleep appears after waking and signing in.
- Changing the Windows clock past a reminder's time shows it.
- With Do Not Disturb on, the alert window still appears.
- After restarting Windows, RemindMe is running and reminders are intact.

## Troubleshooting

Only problems are logged, in `%LOCALAPPDATA%\RemindMe\logs`, and never with reminder text. Set the environment
variable `REMINDME_DEBUG=1` for more detail. Daily backups are in `%LOCALAPPDATA%\RemindMe\backups`.
