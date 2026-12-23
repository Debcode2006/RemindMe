<p align="center">
  <img src="docs/logo.png" width="112" alt="RemindMe logo">
</p>

<h1 align="center">RemindMe</h1>

<p align="center">
  <b>Capture it quickly. Get reminded. If you miss it, it will still be there when you return.</b>
</p>

<p align="center">
  <a href="https://github.com/Debcode2006/RemindMe/releases/latest">Download for Windows</a> ·
  <a href="#how-it-works">How it works</a> ·
  <a href="docs/ARCHITECTURE.md">Architecture</a> ·
  <a href="docs/FUTURE_WORK.md">Future work</a>
</p>

RemindMe is a small reminder app for Windows. Press a hotkey, type *"call the dentist next monday at
10:30 am"*, and go back to what you were doing. It works offline, needs no account, and does not
forget a reminder because your laptop happened to be asleep.

![Creating a reminder from a sentence](docs/screenshots/new-reminder.png)

## Why it exists

Most reminders fail in one of two ways.

**They never get written down.** You remember something in the middle of other work, and opening a
calendar, picking a day and filling in a form is just enough effort to put it off.

**They go off when you are not there.** The laptop was shut, or the notification slid away while you
were looking elsewhere. The moment passes, and so does the task.

RemindMe is built around those two problems and very little else.

## What it stands for

- **Capture takes seconds.** One hotkey from any application, one sentence, Enter, Enter.
- **A reminder is a task, not an event.** It is not finished because its time passed. It stays until
  *you* mark it done, move it or delete it.
- **Missed is not lost.** Whatever fell due while the computer was off, asleep or locked is waiting
  when you come back.
- **No silent guesses.** When a sentence is unclear, RemindMe shows what it assumed before you save.
- **Your reminders are yours.** No account, no cloud, no tracking and no network connections.
- **Small on purpose.** No projects, tags, boards or streaks. It sits happily beside a bigger task
  manager or calendar.

## How it works

### Add a reminder

Press **Ctrl+Alt+R** anywhere, or click the tray icon. Describe the reminder in a sentence, or fill
in the title and time yourself. A sentence only fills in the fields, so you always see the result
before creating it.

It understands phrases such as:

| You type | You get |
|---|---|
| `submit the report in 2 hours` | Two hours from now |
| `pay rent on 1 january at 9 am` | That date and time |
| `gym tomorrow morning at 7` | Tomorrow, 07:00 |
| `call mum friday 18:30` | The coming Friday, 18:30 |
| `water the plants tomorrow` | Tomorrow at your default time, with a note saying so |

### Get reminded

Reminders appear in RemindMe's own window, on top of your work but without taking the keyboard, so
nothing you are typing is interrupted. It does not rely on Windows notifications, so Do Not Disturb
does not hide it. Several reminders share one window.

![Due and missed reminders in one window](docs/screenshots/alert.png)

There are two answers: **Done**, or **Reschedule** for later. Closing the window is not an answer:
the reminder stays overdue and is shown again when you next unlock, wake or start the computer (at
most once every 30 minutes).

![Snoozing or rescheduling](docs/screenshots/reschedule.png)

### See everything

Overdue, upcoming and completed reminders, with edit, reschedule, delete and undo.

![Viewing reminders](docs/screenshots/view-reminders.png)

### Make it yours

Change the hotkey, the default time, and whether RemindMe starts with Windows.

![Settings](docs/screenshots/settings.png)

## Install

1. Download `RemindMe-<version>-setup.exe` from the
   [latest release](https://github.com/Debcode2006/RemindMe/releases/latest).
2. Run it. Administrator rights are not needed.

You need 64-bit Windows 10 (version 1809 or later) or Windows 11. The installer is not code-signed
yet, so Windows may show a warning; choose **More info → Run anyway**. Each release includes a
SHA-256 checksum so you can verify the download.

Installing a newer version keeps your reminders. Uninstalling asks before deleting them.

## Good to know

- RemindMe cannot alert you while the computer is off. It catches up when you are back.
- If you choose **Exit** from the tray menu, reminders wait until you start RemindMe again.
- Repeating reminders are not supported yet.
- Data is stored in `%LOCALAPPDATA%\RemindMe`, with a few daily backups. It is not encrypted.
- It takes about 60 MB on disk and used about 23 MB of memory while idle on the development laptop.

## Build it yourself

You need Windows and Python 3.12. It is written with PySide6 (Qt) and SQLite.

```powershell
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m pip install --no-deps -e .

.venv\Scripts\python -m remindme          # run from source
.venv\Scripts\python -m pytest            # run the tests
```

To build the installer, install [Inno Setup 6](https://jrsoftware.org/isinfo.php) and run:

```powershell
powershell -ExecutionPolicy Bypass -File packaging\build.ps1
```

The code is split into layers, and a test keeps them apart. See [the architecture](docs/ARCHITECTURE.md)
for how they fit together.

| Folder in `src/remindme` | Holds |
|---|---|
| `domain` | What a reminder is and what may happen to it |
| `storage` | The SQLite database, migrations and backups |
| `parsing` | Turning a sentence into a title and a time |
| `services` | Creating reminders, deciding when they are due, showing alerts |
| `platform_win` | The hotkey, sleep and unlock events, startup and single-instance handling |
| `ui` | The windows and the tray icon |

Bug reports and ideas are welcome in the
[issues](https://github.com/Debcode2006/RemindMe/issues). If a sentence was misread, include the exact
text you typed.

## License

[MIT](LICENSE). RemindMe uses Qt and PySide6 under the LGPLv3; see
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
