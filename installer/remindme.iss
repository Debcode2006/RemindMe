; Per-user installer (no administrator rights). Built by packaging/build.ps1.
#ifndef AppVersion
  #error Pass /DAppVersion=x.y.z
#endif
#define RunKey "Software\Microsoft\Windows\CurrentVersion\Run"

[Setup]
AppId={{7E0C2B52-5B0E-4D52-9D0A-6A1C0B1E6F43}
AppName=RemindMe
AppVersion={#AppVersion}
AppPublisher=Debcode2006
AppPublisherURL=https://github.com/Debcode2006/RemindMe
PrivilegesRequired=lowest
DefaultDirName={userpf}\RemindMe
DisableProgramGroupPage=yes
DisableDirPage=yes
LicenseFile=..\LICENSE
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
OutputDir=..\dist
OutputBaseFilename=RemindMe-{#AppVersion}-setup
SetupIconFile=..\build\remindme.ico
WizardSmallImageFile=..\build\remindme.png
UninstallDisplayIcon={app}\RemindMe.exe
UninstallDisplayName=RemindMe
WizardStyle=modern
Compression=lzma2
SolidCompression=yes
CloseApplications=yes
RestartApplications=no

[Tasks]
; Offered on a first install only: after that, the Settings dialog owns this choice.
Name: startup; Description: "Start RemindMe when I sign in to Windows"; Check: not IsUpgrade
Name: desktopicon; Description: "Create a desktop shortcut"; Flags: unchecked

[InstallDelete]
; Remove library files of an older version, so none are left behind after an upgrade.
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "..\dist\RemindMe\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{userprograms}\RemindMe"; Filename: "{app}\RemindMe.exe"; AppUserModelID: "Debcode2006.RemindMe"
Name: "{userdesktop}\RemindMe"; Filename: "{app}\RemindMe.exe"; AppUserModelID: "Debcode2006.RemindMe"; Tasks: desktopicon

[Registry]
Root: HKCU; Subkey: "{#RunKey}"; ValueType: string; ValueName: "RemindMe"; ValueData: """{app}\RemindMe.exe"" --background"; Tasks: startup

[Run]
Filename: "{app}\RemindMe.exe"; Description: "Start RemindMe"; Flags: nowait postinstall skipifsilent

[Code]
function IsUpgrade: Boolean;
begin
  Result := RegKeyExists(HKCU, 'Software\Microsoft\Windows\CurrentVersion\Uninstall\{7E0C2B52-5B0E-4D52-9D0A-6A1C0B1E6F43}_is1');
end;

{ Ask a running RemindMe to exit and wait until it has; its files are then free. }
procedure CloseRemindMe;
var
  Code: Integer;
begin
  if FileExists(ExpandConstant('{app}\RemindMe.exe')) then
  begin
    Exec(ExpandConstant('{app}\RemindMe.exe'), '--quit', '', SW_HIDE, ewWaitUntilTerminated, Code);
    Sleep(500);
  end;
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  CloseRemindMe;
  Result := '';
end;

procedure CurUninstallStepChanged(Step: TUninstallStep);
var
  Data: String;
begin
  if Step = usUninstall then
    CloseRemindMe;
  if Step = usPostUninstall then
  begin
    RegDeleteValue(HKCU, '{#RunKey}', 'RemindMe');
    Data := ExpandConstant('{localappdata}\RemindMe');
    { A silent uninstall answers No, so the reminders are kept. }
    if DirExists(Data) and (SuppressibleMsgBox('Also delete your reminders and settings?' + #13#10#13#10 +
        'Choose No to keep them for a later installation.', mbConfirmation, MB_YESNO or MB_DEFBUTTON2, IDNO) = IDYES) then
      DelTree(Data, True, True, True);
  end;
end;
