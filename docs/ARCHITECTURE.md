# Architecture

RemindMe is one Windows process with one thread. It spends nearly all its time asleep, waking at most
once a minute, or when something happens: a hotkey, a click, or the computer waking up.

The design follows from one rule: **a reminder must never be lost.** The SQLite database is the only
source of truth. Timers and system events are just hints to look at it again.

## Overview

```mermaid
flowchart TB
    user(["You"])
    windows(["Windows"])

    subgraph ui["ui: windows and tray"]
        tray["Tray icon"]
        new["New Reminder"]
        view["View Reminders"]
        alert["Alert window"]
        settings["Settings dialog"]
    end

    subgraph platform["platform_win: Windows integration"]
        hotkey["Global hotkey"]
        events["Resume, unlock and<br/>clock-change events"]
        single["Single instance"]
        startup["Start with Windows"]
    end

    subgraph parsing["parsing"]
        grammar["Sentence parser"]
    end

    subgraph services["services: application logic"]
        reminders["ReminderService"]
        scheduler["Scheduler"]
        coordinator["AlertCoordinator"]
        prefs["SettingsService"]
    end

    subgraph domain["domain: rules"]
        rules["Reminder states<br/>and time handling"]
    end

    subgraph storage["storage"]
        repo["Repositories"]
        db[("SQLite<br/>and backups")]
    end

    user --> ui
    windows --> hotkey & events
    tray --> new & view & settings
    hotkey --> new
    single --> new & view
    settings --> prefs & hotkey & startup
    new --> grammar
    new & view & alert --> reminders
    reminders --> rules
    reminders --> repo
    prefs --> repo
    repo --> db
    reminders -- "something changed" --> scheduler
    events --> scheduler
    scheduler -- "what is due?" --> repo
    scheduler -- "these are due" --> coordinator
    coordinator --> alert
    coordinator -- "was shown" --> reminders
```

`app.py` creates these objects and connects them; no other module knows the whole picture. Arrows that
cross from `ui` to `platform_win` go through functions that `app.py` passes in.

## Layers

| Folder | Responsibility | May use |
|---|---|---|
| `domain` | What a reminder is, which changes are allowed, time conversion | Nothing else |
| `storage` | Database, migrations, backups | `domain` |
| `parsing` | Turning a sentence into a title and a time | `domain` |
| `services` | Use cases, scheduling, deciding when to alert | `domain`, `storage`, `parsing`, QtCore |
| `platform_win` | Everything that calls Windows directly | `domain`, QtCore, QtNetwork |
| `ui` | Windows and tray icon; holds no rules | `domain`, `parsing`, `services`, Qt widgets |

`tests/test_architecture.py` fails if a module breaks these rules or imports networking code. The one
exception is Qt's local pipe, which lets a second launch talk to the running app on the same computer.

## From due time to alert

```mermaid
sequenceDiagram
    participant W as Windows
    participant S as Scheduler
    participant D as Database
    participant C as AlertCoordinator
    participant A as Alert window

    W->>S: woke up, unlocked or clock changed
    Note over S: also runs at startup, after every change,<br/>when the next reminder is due,<br/>and at least once a minute
    S->>D: which reminders are due?
    D-->>S: due and overdue reminders
    S->>C: present these
    alt screen is locked
        C-->>S: do nothing yet
        Note over C: unlocking triggers another check
    else screen is available
        C->>A: show, on top, without taking focus
        C->>D: record that they were shown
    end
```

- **Why check every minute?** Timers in Qt do not count time spent asleep, so one long timer would fire
  late after sleep. RemindMe compares with the real clock each time instead. An idle check is a small
  indexed query.
- **Shown first, recorded second.** If the app crashes in between, an alert may appear twice. The other
  order could lose one.
- **Ignored alerts return.** A reminder that was shown but not answered appears again at startup, wake or
  unlock, at most once every 30 minutes.

## A reminder's life

```mermaid
stateDiagram-v2
    [*] --> Pending: create
    Pending --> Pending: edit, reschedule or snooze
    Pending --> Completed: done
    Completed --> Pending: reopen with a new time
    Pending --> Deleted: delete
    Completed --> Deleted: delete
    Deleted --> Pending: undo
    Deleted --> Completed: undo
    Deleted --> [*]: removed after 30 days
```

*Overdue* is not a stored state. It simply means pending with a time in the past, so nothing can mark a
reminder as finished except you. Times are stored as fixed moments in UTC and shown in local time.

## Understanding a sentence

The parser is a small set of patterns that runs entirely on your computer, so the same sentence at
the same moment always gives the same answer. It finds the date and time, and what remains is the title.
Anything it had to assume comes back as a note, and the result only fills in the form. Nothing is saved
until you confirm it.

## Data on disk

Everything is in `%LOCALAPPDATA%\RemindMe`:

| Item | Purpose |
|---|---|
| `remindme.db` | Reminders, their history and settings |
| `backups\` | Up to three daily copies, plus a copy before any database upgrade |
| `logs\` | Problems only, at most 256 KB, never reminder text |

Each change and its history entry are saved in one transaction. The database is checked at startup. If it
is damaged, the newest healthy backup is restored, the damaged file is kept, and you are told. An
unreadable database is never replaced with an empty one.

## Build and release

PyInstaller turns the source into an app folder, and Inno Setup packs that into a per-user installer. Both
are run by `packaging/build.ps1`. Pushing a tag such as `v1.0.0` makes GitHub Actions run the tests, build
the installer and publish it with a checksum.
