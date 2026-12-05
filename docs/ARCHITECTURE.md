# RemindMe — Architecture & Low-Level Design

**Status:** Proposed for v1.0, pending review (see section 17 for the decisions that need confirming)
**Inputs:** [PRD v0.2](../RemindMe_Product_Requirements_and_Scope.md) and [spike results](RESULTS.md)
**Last updated:** 6 December 2026

This document resolves the items the PRD reserved for low-level design (PRD Appendix B). Where it
differs from the PRD, section 16 lists the change.

## 1. Design constraints

These drive every choice below.

| Constraint | Source | Consequence |
|---|---|---|
| Never lose or silently complete a reminder | PRD 9.2, 10.2 | SQLite is the only source of truth; delivery is at-least-once; reconciliation is idempotent |
| Qt timers do not count sleep time (a 600 s timer fired 4061 s late) | Spike 3 | No single long timer. Capped timer plus re-evaluation on resume, unlock and clock change |
| Qt delivers each native message twice | Spike 2 | The native event router deduplicates per message id |
| Resume, unlock, display and clock events do arrive on Modern Standby | Spike 3 | Events are the primary trigger; the capped timer is the safety net |
| Idle private working set 19 MB, startup about 250 ms, window about 65 ms (bare Qt app) | Spike 1, 2 | Budget in section 13. Lazy-load heavy code; no worker threads |
| Per-user install, no admin, PyInstaller `--onedir` | PRD 11.3 | Data under `%LOCALAPPDATA%`; the installer owns shortcuts and startup |

## 2. Architecture at a glance

One process, one GUI thread, no worker threads. SQLite calls are synchronous: the data set is tiny
and each call takes milliseconds.

```mermaid
flowchart TB
  subgraph UI["ui  (QtWidgets)"]
    Tray["Tray icon + menu"]
    NewWin["New Reminder"]
    ViewWin["View Reminders"]
    AlertWin["Alert / Recovery window"]
    SettingsDlg["Settings dialog"]
  end
  subgraph SVC["services  (QtCore only)"]
    RS["ReminderService"]
    SCH["Scheduler (driver)"]
    CORE["SchedulerCore (pure logic)"]
    AC["AlertCoordinator"]
    SET["SettingsService"]
  end
  subgraph PLAT["platform_win  (ctypes + Qt native filter)"]
    ROUTER["NativeEventRouter"]
    HK["HotkeyManager"]
    SYS["SystemEventSource"]
    SI["SingleInstance"]
    ST["StartupRegistration"]
  end
  subgraph PURE["domain / storage / parsing  (pure Python, no Qt)"]
    DOM["models, state rules, time utils"]
    REPO["ReminderRepository"]
    DB[("SQLite")]
    PARSE["NL parser"]
  end

  NewWin --> RS
  NewWin -.lazy.-> PARSE
  ViewWin --> RS
  AlertWin --> RS
  SettingsDlg --> SET
  Tray --> NewWin
  RS --> REPO
  SET --> REPO
  REPO --> DB
  RS --> DOM
  SCH --> CORE
  CORE --> REPO
  SCH --> AC
  AC --> AlertWin
  RS -- "changed" --> SCH
  ROUTER --> HK
  ROUTER --> SYS
  HK -- "hotkey_pressed" --> NewWin
  SYS -- "resumed / unlocked / time_changed" --> SCH
  SI -- "show-new / show-view" --> NewWin
```

**Dependency rules** (enforced by an import-check test):

1. `domain`, `storage` and `parsing` import no Qt and no `ctypes`.
2. `services` may import `QtCore` (signals, timers) but never `QtWidgets`.
3. Only `platform_win` calls Win32 APIs.
4. Only `ui` imports `QtWidgets`, and windows never touch SQLite directly.
5. `app.py` is the only place where concrete classes are wired together.

## 3. Repository layout

```
RemindMe/
├─ src/remindme/
│  ├─ __main__.py            # entry point: args, single-instance check, bootstrap
│  ├─ app.py                 # composition root
│  ├─ domain/                # models.py, rules.py (state machine), timeutil.py, clock.py
│  ├─ storage/               # database.py, migrations.py, repository.py, backup.py
│  ├─ services/              # reminder_service.py, scheduler_core.py, scheduler.py,
│  │                         # alert_coordinator.py, settings.py
│  ├─ parsing/               # extractor.py (interface), grammar.py, result.py
│  ├─ platform_win/          # native_router.py, hotkey.py, system_events.py,
│  │                         # single_instance.py, startup.py, appid.py
│  └─ ui/                    # tray.py, new_reminder.py, view_reminders.py, alert_window.py,
│                            # reschedule_menu.py, settings_dialog.py, resources/
├─ tests/                    # mirrors src/remindme/
├─ installer/remindme.iss    # Inno Setup script
├─ packaging/                # PyInstaller spec, version info
├─ .github/workflows/        # ci.yml, release.yml
├─ docs/                     # this file, RESULTS.md
└─ spike/                    # throwaway; deleted after the skeleton lands
```

## 4. Data model (SQLite)

**Location:** `%LOCALAPPDATA%\RemindMe\` containing `remindme.db`, `backups\` and `logs\`.

**Connection settings:** `journal_mode=WAL`, `synchronous=FULL` (the cost is negligible at this
size and it protects against power loss), `foreign_keys=ON`, `busy_timeout=5000`. All SQL is
parameterised. Every mutation runs in one transaction together with its history row.

```sql
-- schema version is tracked with PRAGMA user_version (starts at 1)

CREATE TABLE reminders (
  id                 INTEGER PRIMARY KEY,
  title              TEXT    NOT NULL CHECK (length(title) BETWEEN 1 AND 500),
  due_at             INTEGER NOT NULL,          -- UTC epoch seconds
  status             TEXT    NOT NULL DEFAULT 'pending'
                     CHECK (status IN ('pending','completed','deleted')),
  created_at         INTEGER NOT NULL,
  updated_at         INTEGER NOT NULL,
  completed_at       INTEGER,
  deleted_at         INTEGER,
  prev_status        TEXT,                      -- status before deletion, used by undo
  alerted_for_due_at INTEGER,                   -- the due_at an alert was last shown for
  last_surfaced_at   INTEGER,                   -- last time it appeared in an alert/recovery
  recurrence         TEXT                       -- reserved for post-v1 recurring reminders
);
CREATE INDEX idx_pending_due ON reminders(due_at)        WHERE status = 'pending';
CREATE INDEX idx_completed   ON reminders(completed_at)  WHERE status = 'completed';
CREATE INDEX idx_deleted     ON reminders(deleted_at)    WHERE status = 'deleted';

CREATE TABLE reminder_events (               -- FR-15 history; deliberately holds no title text
  id          INTEGER PRIMARY KEY,
  reminder_id INTEGER NOT NULL REFERENCES reminders(id) ON DELETE CASCADE,
  kind        TEXT    NOT NULL,              -- created|edited|alerted|completed|rescheduled|snoozed|
                                             -- deleted|restored|reopened
  at          INTEGER NOT NULL,
  old_due_at  INTEGER,
  new_due_at  INTEGER
);
CREATE INDEX idx_events_reminder ON reminder_events(reminder_id);

CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
```

**Decisions**

- **Time storage:** UTC epoch seconds as integers. Display converts to local time. A reminder is a
  **fixed instant**: if the user changes time zone, existing reminders keep their instant and the
  UI re-renders in the new zone. The user can edit any that should move.
- **Deletion:** soft delete (`status='deleted'`, `prev_status` saved). The UI offers an undo
  message for about 8 seconds. Rows deleted more than 30 days ago are purged at startup (events
  cascade). There is no "recently deleted" screen in v1.
- **Completed reminders:** kept indefinitely. View Reminders shows the latest 200 with a "show
  more" control.
- **Migrations:** an ordered list of `(version, sql)` steps applied in one transaction each.
  Before any migration the database is copied to `backups\remindme-v<old>-<date>.db`.
- **Backups:** one SQLite-API backup per day on first startup, keeping the last 7.
- **Integrity:** `PRAGMA quick_check` at startup. If it fails, the file is renamed
  `remindme.corrupt-<timestamp>.db`, the newest good backup is restored, and the user is told
  clearly. A failure to open the database never creates an empty database over the top of it.

## 5. Reminder state rules

Overdue is **derived**: `status = 'pending' AND due_at <= now`.

```mermaid
stateDiagram-v2
  [*] --> Pending: create
  Pending --> Pending: edit, reschedule, snooze
  Pending --> Completed: done
  Pending --> Deleted: delete
  Completed --> Pending: reopen (requires a new time)
  Completed --> Deleted: delete
  Deleted --> Pending: undo (if prev_status was pending)
  Deleted --> Completed: undo (if prev_status was completed)
  Deleted --> [*]: purged after 30 days
```

| Rule | Behaviour |
|---|---|
| Time passes | Nothing changes except the derived overdue flag. A reminder is never auto-completed |
| Create | Title trimmed, 1–500 characters. Due time must be in the future; up to 60 s in the past is accepted to absorb typing latency, otherwise it is rejected with a message |
| Edit (pending) | Title and/or due time. Due time must be in the future |
| Edit (completed) | Read-only. The only actions are Reopen (asks for a new time) and Delete. This resolves PRD 9.2 |
| Reschedule / Snooze | Pending only. New time must be in the future. Snooze presets are measured from "now" |
| Done | Sets `completed_at`. Also valid from the alert and recovery windows |
| Every transition | Written with its `reminder_events` row in the same transaction |

All rules live in `domain/rules.py` as pure functions of `(reminder, action, now)`. They return
either a new state or a typed validation error, so the UI shows the same messages everywhere.

## 6. Scheduler and delivery

This replaces PRD 11.1 (see section 16).

### 6.1 Principles

1. SQLite holds the truth. The timer is only a wake-up hint.
2. Qt timers do not count time spent asleep, so the timer is **capped at 60 seconds** and every
   wake-up compares against the **wall clock**.
3. System events (resume, unlock, time change) trigger an immediate re-evaluation. The cap only
   covers the case where an event is missed.
4. Delivery is **at-least-once**: if the app dies between showing an alert and recording it, the
   reminder may be shown a second time after restart. It is never lost.

### 6.2 Components

- **`SchedulerCore`** (pure, no Qt): `evaluate(now, reason) -> Evaluation(present, next_delay)`. It
  is fully unit-testable with a fake clock.
- **`Scheduler`** (QObject): owns one single-shot `QTimer`, listens to `SystemEventSource` and
  `ReminderService.changed`, coalesces bursts, and calls `SchedulerCore`.
- **`AlertCoordinator`**: decides when and how reminders are presented (section 7).

### 6.3 `evaluate` logic

```
overdue = repo.pending_due(now)                         # due_at <= now, ordered by due_at
fresh   = [r for r in overdue if r.alerted_for_due_at != r.due_at]
stale   = [r for r in overdue
           if r.alerted_for_due_at == r.due_at
           and reason in (STARTUP, RESUME, UNLOCK)
           and (r.last_surfaced_at is None or now - r.last_surfaced_at >= RESURFACE)]   # 30 min
present = fresh + stale
next_due = repo.earliest_pending_due_after(now)
delay    = CAP if next_due is None else clamp(next_due - now, 0.05 s, CAP)   # CAP = 60 s
```

- **Fresh** reminders (never alerted for their current due time) are presented immediately.
- **Stale** reminders were alerted but left unresolved (the alert was closed). They are shown again
  on startup, resume or unlock, at most once per 30 minutes, so rapid lock/unlock cycles do not
  nag. Ordinary ticks never repeat an alert.
- Rescheduling changes `due_at`, so it naturally becomes "fresh" again for the new time.
- A clock moved backwards cannot cause duplicate alerts, because `alerted_for_due_at` is compared
  to the reminder's own `due_at`, not to the current time.

### 6.4 Triggers

| Trigger | Source | Reason |
|---|---|---|
| App start | `app.py` | `STARTUP` |
| `APMRESUMEAUTOMATIC`, `APMRESUMESUSPEND` | `SystemEventSource` | `RESUME` |
| `SESSION_UNLOCK` | `SystemEventSource` | `UNLOCK` |
| `WM_TIMECHANGE` | `SystemEventSource` | `CLOCK` |
| Reminder created, edited, completed, rescheduled, deleted | `ReminderService.changed` | `MUTATION` |
| Timer fires | `QTimer` | `TICK` |
| Gap detected (wall-clock elapsed since last tick is over 2×CAP) | `Scheduler` | `RESUME` (covers missed events) |

The spike showed a burst on wake: resume, display-on, time change and (shortly after) lock arrive
within about 2 seconds. The scheduler therefore **coalesces triggers for 500 ms** before evaluating,
using the strongest reason in the batch.

```mermaid
sequenceDiagram
  participant OS as Windows
  participant SYS as SystemEventSource
  participant SCH as Scheduler
  participant CORE as SchedulerCore
  participant AC as AlertCoordinator
  participant UI as AlertWindow
  OS->>SYS: resume / time change / unlock
  SYS->>SCH: signal (resumed, time_changed, unlocked)
  Note over SCH: coalesce for 500 ms
  SCH->>CORE: evaluate(now, reason)
  CORE-->>SCH: present, next_delay
  SCH->>AC: present(reminders)
  AC->>UI: show one consolidated alert (deferred if the screen is locked)
  SCH->>SCH: re-arm timer (at most 60 s)
```

### 6.5 Resilience

- Each evaluation runs inside `try/finally`, so the timer is always re-armed and one failure
  cannot stop scheduling.
- A database error during evaluation is logged, shown once as a tray message, and retried on the
  next tick.
- Idle cost: one wake-up per minute doing one indexed query, which is effectively zero CPU.

## 7. Alerts and recovery

One component, `AlertWindow`, serves both the "due now" alert and the "missed while away" recovery
(PRD 7.3 and 7.5). It is a consolidated list; each row shows the title, the scheduled time, how
overdue it is, and two buttons: **Done** and **Reschedule**.

- **Reschedule** opens a small menu with the **Snooze** presets (default: 10 minutes, 1 hour,
  3 hours, tomorrow morning at 09:00; stored as a setting) and "Pick date and time…".
- **At-least-once recording:** `alerted_for_due_at` and `last_surfaced_at` are written when the
  window is actually shown, together with an `alerted` event.
- **Closing without acting** leaves everything pending. The tray tooltip then shows "N overdue".
- **Many reminders:** the list scrolls, and the window offers **Done all** and **Reschedule all**
  for the case of returning after days away.
- **Merging:** if the window is already open, new reminders are added to it rather than opening a
  second window.
- **Windows toast:** v1 uses `QSystemTrayIcon.showMessage` as the supplementary attention aid.
  Clicking it brings the alert to the front. This avoids a new dependency; a native toast adapter
  can replace it later behind the `Notifier` interface.

**Focus behaviour** (defaults; to be verified on real hardware during milestone M4, since the spike
did not cover them):

- The alert appears always-on-top **without taking keyboard focus**, and the taskbar button flashes.
  No button is the default, so a stray Enter or Space keystroke cannot trigger an action.
- If the secure desktop is active (the screen is locked), presentation is **deferred** until unlock
  (checked with `OpenInputDesktop`). On wake the lock event arrives about 0.2 s after resume, so
  without this the alert would appear behind the lock screen.
- Exclusive full-screen applications may hide the window. This is a known limitation; the tray
  message is the fallback.

## 8. Windows integration (`platform_win`)

All modules in this package promote what the spike proved into small, tested classes. Anything
Win32-specific stays here and reaches the rest of the app as Qt signals.

| Class | Responsibility | Notes from the spike |
|---|---|---|
| `NativeEventRouter` | Installs one `QAbstractNativeEventFilter`, routes by message id, creates the hidden message window | Deduplicates per message id using `(message, wParam, lParam, time)`; a single "last message" slot is not enough |
| `HotkeyManager` | `RegisterHotKey` with `MOD_NOREPEAT`, unregisters on exit | Error 1409 means another app owns it: keep running and show the notice. Default **Ctrl+Alt+R**, changeable in Settings. Ctrl+Alt acts as AltGr on some layouts, which is why it is changeable |
| `SystemEventSource` | Emits `resumed`, `unlocked`, `locked`, `time_changed`, `display_on` | Registers suspend/resume, `WTSRegisterSessionNotification`, and power-setting notifications for display state |
| `SingleInstance` | `QLockFile` plus `QLocalServer` | See below |
| `StartupRegistration` | Reads, writes and removes `HKCU\Software\Microsoft\Windows\CurrentVersion\Run\RemindMe` | Value is `"<exe>" --background`. The installer sets the same value, so the Settings checkbox and the installer agree |
| `appid` | `SetCurrentProcessExplicitAppUserModelID("Debcode2006.RemindMe")` | Matches the Start Menu shortcut created by the installer |

**Single instance and activation.** The first process takes a `QLockFile` in the data directory and
starts a `QLocalServer` named per user, with `UserAccessOption` so only the same user can connect. A
second launch (shortcut, `--new`, `--view`) connects, sends a one-line command, and exits.
Protocol: one UTF-8 line, at most 256 bytes, command from a fixed whitelist
(`show-new`, `show-view`, `quit`); anything else is dropped. Launching with `--background` (from
startup) never shows a window.

## 9. Natural-language parser

**Contract (`parsing/extractor.py`):**

```
parse(text: str, now: datetime) -> ParseResult
ParseResult(title: str, due: datetime | None, spans, warnings: list[str], ambiguous: bool)
```

It is pure Python, deterministic, and imported lazily the first time the NL box is used.

**Pipeline:** normalise whitespace and case, strip lead-ins ("remind me to", "reminder to"), find
the time expression using an ordered set of patterns (longest match first), resolve it against
`now`, remove the matched span from the text to leave the title.

**v1 grammar:**

| Form | Examples |
|---|---|
| Relative | `in 30 minutes`, `in 2 hours`, `in 3 days`, `in 1 week` |
| Day words | `today at 5 pm`, `tomorrow`, `tomorrow at 10`, `tonight` |
| Weekdays | `friday`, `next monday at 9:30 am` |
| Dates | `on 15 November at 4 PM`, `15 nov`, `november 15` |
| Week | `next week` (same weekday, 09:00) |
| Times | `10 AM`, `10:30pm`, `22:00`, `noon`, `midnight` |

**Rules for uncertainty** (never guess silently, PRD 6.3):

- A date with no time uses the **default time** setting (09:00) and adds a warning.
- A bare hour such as `at 5` is ambiguous: the next future occurrence is proposed and
  `ambiguous=True` is set.
- A time already past today (`at 9 am` at 11 am) proposes tomorrow with a warning.
- Numeric dates such as `5/11` are read day-first (the user's locale) with a warning.
- Anything unrecognised returns `due=None` and the UI asks for structured entry.

**One confirmation surface:** a successful parse **fills the structured fields** (title, date,
time) and shows the interpretation above them. The user corrects there and presses Create.
Structured entry and NL entry therefore end in the same `ReminderDraft`, validated by the same
rules. The two input areas stay separate, as decided.

**Engine choice:** a small custom grammar behind the `DateTimeExtractor` interface, with
`dateparser` as a possible adapter if the grammar proves too narrow. See section 17, decision 1.
The golden-test table is the same for any engine.

## 10. User interface

Qt Widgets, system theme, no animations. Windows are created lazily on first use and then hidden
and reused (the spike measured about 65 ms to paint, with about 1.7 MB extra memory).

| Window | Notes |
|---|---|
| **New Reminder** | NL input, title, date, time, quick-time presets, Create, "View Reminders". Enter creates, Esc hides. On success shows a brief confirmation and hides |
| **View Reminders** | Three sections: Upcoming, Overdue, Completed. Row actions: Edit, Done, Reschedule, Delete (with undo) |
| **Alert / Recovery** | Section 7 |
| **Settings** (small dialog from the tray menu) | Hotkey, start with Windows, default time for date-only reminders. Snooze presets stay in the settings table for now (no editor in v1) |
| **Tray** | Click opens New Reminder; menu: New Reminder, View Reminders, Settings, Exit. Tooltip shows the overdue count |

Windows read data through `ReminderService` and refresh on its `changed` signal. They contain no
business rules.

## 11. Service layer

`ReminderService` is the only writer. It validates with `domain/rules.py`, runs each change in one
transaction with its event row, then emits `changed(kind, reminder_id)`.

```
create(draft) -> Reminder            update(id, title=None, due=None)
complete(id)                         reopen(id, new_due)
reschedule(id, new_due)              snooze(id, preset)
delete(id)                           restore(id)
list_upcoming() / list_overdue() / list_completed(limit)
```

`Clock` is a tiny interface (`now_utc()`), injected everywhere, so tests control time.
`SettingsService` wraps the `settings` table with typed accessors and defaults.

## 12. Errors, logging, privacy

- **Database inaccessible at startup:** retry with the busy timeout, then show a dialog (Retry /
  Open data folder / Exit). It never starts on an empty database in place of an unreadable one.
- **Unhandled exceptions:** `sys.excepthook` logs the traceback, shows one tray message, and the app
  keeps running. Scheduler and alert paths have their own `try/finally` guards.
- **Logging:** a rotating file (3 × 512 KB) under `logs\`. It records event names, reminder ids and
  timings. It **never records titles** or any reminder text. DEBUG is available through an
  environment variable.
- **No network:** the app imports no networking modules for its own use, and a CI check fails if
  one is added.
- **Input limits:** title 500 characters; NL input 1,000; pipe message 256 bytes.

## 13. Performance budget

Bare spike baseline (packaged `--onedir`): 19.0 MB idle private working set, about 250 ms startup,
about 65 ms to paint, 0.1% idle CPU.

| Metric | Budget for the real app | How it is kept |
|---|---|---|
| Idle private working set | at most 30 MB | Lazy imports (parser, settings dialog, view window), no threads, exclude unused Qt modules |
| Startup to ready | at most 500 ms | Open DB and arm scheduler before building any window |
| Hotkey to window painted | at most 150 ms | Window reused after first use |
| Idle wake-ups | at most 1 per minute | Capped timer, no polling |
| Release measurement | reported in release notes | Documented machine, packaged build, both private working set and total working set |

## 14. Packaging, installer, CI

- **PyInstaller:** `--onedir --windowed`, UPX off, unused Qt modules excluded, version resource
  stamped from `pyproject`.
- **Inno Setup (`installer/remindme.iss`):** `PrivilegesRequired=lowest`, install to the user's
  program folder, Start Menu shortcut with the AppUserModelID, optional desktop shortcut, optional
  startup entry (writes the `Run` value above). Upgrades close the running instance (via the
  `quit` command, falling back to Restart Manager) and keep the database. The uninstaller removes the
  program and the `Run` value, and **asks** before deleting `%LOCALAPPDATA%\RemindMe\`.
- **CI (GitHub Actions, `windows-latest`):** `ruff` and `pytest` on every push; release workflow on a
  version tag builds, compiles the installer, writes the SHA-256 checksum and uploads to Releases.
  Workflow permissions are `contents: read` by default and `contents: write` only in the release job.
  Third-party actions are pinned to commit SHAs. The SignPath step is added after approval.
- **Dependencies:** `PySide6-Essentials`, `PyInstaller` (build), `pytest`, `ruff` (dev), all pinned.
  `THIRD_PARTY_NOTICES` and the LGPLv3 text ship in the installer (PRD 12.6).

## 15. Testing strategy

| Layer | Approach |
|---|---|
| Domain rules and time utils | Pure unit tests; table-driven; DST gap and overlap cases |
| Parser | Golden table of phrases to expected `(title, due, warnings)` with a fixed `now` |
| Storage | Real SQLite, in memory or a temp file; migration tests from fixture databases; corruption and backup restore |
| Services | Real repository plus a fake clock; assert both state and recorded events |
| `SchedulerCore` | Fake clock; every scenario in PRD 15.2 as a case (below) |
| UI | `QT_QPA_PLATFORM=offscreen` smoke tests for create / done / reschedule flows |
| Platform | Manual release checklist reusing the spike's tools: hotkey keypress, sleep, lock, lid, clock and time-zone change, hotkey conflict |
| Architecture | An import-check test for the dependency rules in section 2 |

**PRD 15.2 scenarios to `SchedulerCore` cases:** due while running → `TICK`; due while the window is
closed → same path; due during sleep → `RESUME`; due while shut down → `STARTUP`; app killed before
due → `STARTUP`; several overdue → one consolidated `present`; resume after hours or days → `RESUME`
with many `fresh`; clock or zone change → `CLOCK`; database error → retry on the next tick; launched
twice → handled by `SingleInstance`, not the scheduler.

## 16. Changes to the PRD

| PRD item | Change |
|---|---|
| 11.1 Scheduling (single one-shot timer) | Capped 60 s timer plus event-triggered re-evaluation and wall-clock comparison |
| 9.3 Time and time-zone behaviour | Reminders are fixed instants; display follows the current zone (section 4) |
| 9.1 / 9.2 Deletion and editing completed reminders | Soft delete with undo and 30-day purge; completed reminders are read-only except Reopen and Delete |
| 6.3 NL confirmation | A parse fills the structured fields, which are the single confirmation surface |
| 7.x Windows | Adds a small Settings dialog (hotkey, startup, default time) |
| 6.4 / FR-42 Toast | v1 uses the tray balloon; native toasts later behind `Notifier` |
| 11 Technology table | Parser: custom grammar with `dateparser` as optional adapter (decision 1) |

## 17. Decisions that need your confirmation

| # | Decision | My recommendation |
|---|---|---|
| 1 | **Parser engine.** The `dateparser` check was dropped from the spike, so its weight is unmeasured | Custom grammar for v1: lighter, fully deterministic, and it matches the "never guess silently" rule. Add `dateparser` only if the grammar proves too narrow |
| 2 | Fixed instant vs "floating" wall-clock time for zone changes | Fixed instant. Simpler, and you rarely cross zones |
| 3 | Soft delete with undo and a 30-day purge | Yes |
| 4 | Toast via the tray balloon in v1 | Yes; revisit native toasts after v1 |
| 5 | Timer cap of 60 s and re-surface interval of 30 min | Yes; both are settings-table values you can tune |
| 6 | Default hotkey Ctrl+Alt+R | Yes; changeable in Settings |
| 7 | Project license | MIT. OSI-approved (needed for SignPath) and compatible with LGPL dynamic linking |
| 8 | Python package name `remindme`, source under `src/` | Yes |

## 18. Build order

Each milestone ends with working, tested software and its own commits.

| Milestone | Scope | Exit criteria |
|---|---|---|
| **M0** Skeleton | `src/` layout, `pyproject`, ruff, pytest, CI, import-check test, licence, notices | CI green on an empty app |
| **M1** Core | Domain rules, SQLite, migrations, repository, `ReminderService`, backups | Unit and storage tests pass; no UI yet |
| **M2** Scheduler | `SchedulerCore`, `Scheduler`, `SystemEventSource`, `NativeEventRouter` | All section 15 scenarios pass with a fake clock; the manual sleep/lock checklist passes on the packaged build |
| **M3** Capture | Tray, New Reminder (structured), hotkey, single instance | Create a reminder with the hotkey; second launch activates the first |
| **M4** Alerts | Alert / Recovery window, View Reminders, snooze menu, tray balloon | Due, missed and overdue flows work end to end; focus and lock-screen behaviour verified on hardware |
| **M5** Natural language | Parser, golden tests, wiring into New Reminder | Golden table passes; parse fills fields; ambiguity is flagged |
| **M6** Distribution | Settings dialog, startup registration, Inno installer, release workflow | Clean-machine install, upgrade and uninstall |
| **M7** Hardening | Performance measurement, error paths, docs, SignPath application | Budgets in section 13 measured and recorded; v1.0 tag |
