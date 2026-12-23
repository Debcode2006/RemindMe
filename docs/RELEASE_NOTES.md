RemindMe is a small, offline reminder app for Windows 10 (1809 or later) and Windows 11, 64-bit.

**Install:** download and run `RemindMe-<version>-setup.exe`. No administrator rights are needed.
Installing a newer version over an older one keeps your reminders.

**Windows may warn you.** The installer is not code-signed yet, so SmartScreen can show "Windows
protected your PC". You can check the download against the `.sha256` file:
`Get-FileHash .\RemindMe-<version>-setup.exe`

**Good to know**

- Press Ctrl+Alt+R anywhere to add a reminder (changeable in Settings, from the tray icon).
- Reminders that fell due while the computer was off or asleep are shown when you are back.
- If you exit RemindMe from the tray, it cannot remind you until it is started again.
- Everything stays on your computer, in `%LOCALAPPDATA%\RemindMe`. It is not encrypted. RemindMe
  makes no network connections. Windows may keep past notifications in its own history.
- Repeating reminders are not supported.
