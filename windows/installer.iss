; installer.iss - the Windows installer (Inno Setup 6), built by build.ps1 -Installer. For the current user: no administrator rights, except
; to put in Windows Subsystem for Linux where it is missing.
#ifndef Version
  #define Version "0.0.0"
#endif
#define Product "XDJ-RX3 Emulator"

[Setup]
AppId={{6D1F0C1B-6B1E-4B7C-9A53-0F2B7B9D51A3}
AppName={#Product}
AppVersion={#Version}
AppVerName={#Product} {#Version}
VersionInfoVersion={#Version}
DefaultDirName={autopf}\{#Product}
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.19041
DisableProgramGroupPage=yes
DisableDirPage=auto
DisableReadyPage=yes
InfoBeforeFile=before-en.txt
OutputDir=..\dist
OutputBaseFilename=XDJ-RX3-Emulator-{#Version}-windows-x64
SetupIconFile=..\build\icons\app.ico
UninstallDisplayIcon={app}\{#Product}.exe
WizardStyle=modern
WizardSmallImageFile=..\build\icons\wizard-small-*.bmp
WizardImageFile=..\build\icons\wizard-side-*.bmp
Compression=lzma2/fast
SolidCompression=no
CloseApplications=yes
AppMutex=Local\XDJ-RX3-Emulator-xdj-rx3-emulator

[Languages]
Name: "en"; MessagesFile: "compiler:Default.isl"
Name: "it"; MessagesFile: "compiler:Languages\Italian.isl"; InfoBeforeFile: "before-it.txt"

[CustomMessages]
en.WslLooking=Looking for Windows Subsystem for Linux...
it.WslLooking=Cerco il Sottosistema Windows per Linux...
en.WslInstalling=Installing Windows Subsystem for Linux, which the emulator runs on. Windows asks for permission, then it takes a few minutes...
it.WslInstalling=Installo il Sottosistema Windows per Linux, su cui gira l'emulatore. Windows chiede il permesso, poi ci vuole qualche minuto...
en.WslFailed=Windows Subsystem for Linux was not installed. The emulator needs it: when you open it, it will offer to install it again.%n%n%1
it.WslFailed=Il Sottosistema Windows per Linux non è stato installato. All'emulatore serve: quando lo apri, ti propone di nuovo di installarlo.%n%n%1
en.NoVirtualization=The processor's virtualization is turned off, and the emulator cannot start without it.%n%nTurn it on in the computer's BIOS or UEFI settings (Intel VT-x or AMD-V, sometimes called SVM), then open the emulator.
it.NoVirtualization=La virtualizzazione del processore è spenta, e senza l'emulatore non parte.%n%nAccendila nelle impostazioni BIOS o UEFI del computer (Intel VT-x o AMD-V, a volte chiamata SVM), poi apri l'emulatore.
en.RemoveData=Also delete the console prepared from your firmware, its settings and any change not yet written to a USB drive?%n%nYour tracks and backups in Documents are kept either way.
it.RemoveData=Eliminare anche la console preparata dal firmware, le sue impostazioni e le modifiche non ancora scritte su una chiavetta?%n%nI brani e le copie di sicurezza in Documenti restano in ogni caso.

[Messages]
en.FinishedRestartLabel=[name] is installed. Windows Subsystem for Linux, which it runs on, starts working after a restart: then the emulator opens by itself.%n%nWould you like to restart now?
it.FinishedRestartLabel=[name] è installato. Il Sottosistema Windows per Linux, su cui gira, comincia a funzionare dopo un riavvio: poi l'emulatore si apre da solo.%n%nVuoi riavviare adesso?

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[InstallDelete]
Type: files; Name: "{app}\engine.*"

[Files]
Source: "..\build\windows\*"; DestDir: "{app}"; Excludes: "engine.tar.gz"; Flags: ignoreversion
Source: "..\build\windows\engine.tar.gz"; DestDir: "{app}"; Flags: ignoreversion nocompression; AfterInstall: InstallWsl
; Microsoft's own package, as it is: taken out only where WSL is missing
Source: "..\build\wsl.msi"; Flags: dontcopy nocompression
Source: "wsl.ps1"; Flags: dontcopy

[Icons]
Name: "{autoprograms}\{#Product}"; Filename: "{app}\{#Product}.exe"; WorkingDir: "{app}"
Name: "{autodesktop}\{#Product}"; Filename: "{app}\{#Product}.exe"; WorkingDir: "{app}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#Product}.exe"; Description: "{cm:LaunchProgram,{#Product}}"; Flags: nowait postinstall skipifsilent

[Code]
{ Windows Subsystem for Linux. What has to be there, and how it gets there, is in wsl.ps1. It goes in after the last file and not in ssPostInstall,
  because Setup asks NeedRestart before that. If it does not go in, the emulator is installed all the same, and says what is missing. }
const
  WslRestart = 2; WslNoVirtualization = 4; WslMissing = 8;
var
  Wsl: Integer;

function RunWslScript(Verb, Params: String; var Code: Integer): Boolean;
begin
  Result := ShellExec(Verb, ExpandConstant('{sys}\WindowsPowerShell\v1.0\powershell.exe'),
    '-NoProfile -ExecutionPolicy Bypass -File "' + ExpandConstant('{tmp}\wsl.ps1') + '" ' + Params, '', SW_HIDE, ewWaitUntilTerminated, Code);
  Log(Format('wsl.ps1 %s: %d', [Params, Code]));
end;

procedure InstallWsl;
var
  Code: Integer; Why: String; Text: AnsiString; Package: String;
begin
  if WizardSilent and not IsAdmin then exit;      { a silent installation must not stop at a question of Windows }
  Why := '';
  try
    WizardForm.StatusLabel.Caption := ExpandConstant('{cm:WslLooking}'); WizardForm.FilenameLabel.Caption := '';
    WizardForm.ProgressGauge.Style := npbstMarquee;
    ExtractTemporaryFile('wsl.ps1');
    if not RunWslScript('', '-Check', Wsl) then Wsl := 0;
    if (Wsl and WslMissing) <> 0 then begin
      WizardForm.StatusLabel.Caption := ExpandConstant('{cm:WslInstalling}');
      ExtractTemporaryFile('wsl.msi'); Package := ExpandConstant('{tmp}\wsl.msi');
      if not RunWslScript('runas', '-Msi "' + Package + '"', Code) then Why := SysErrorMessage(Code)      { permission not given, for instance }
      else if Code = WslRestart then Wsl := Wsl or WslRestart
      else if Code <> 0 then if LoadStringFromFile(Package + '.txt', Text) then Why := String(Text) else Why := 'wsl.ps1: ' + IntToStr(Code);
      DeleteFile(Package);
    end;
  except
    Why := GetExceptionMessage;
  end;
  WizardForm.ProgressGauge.Style := npbstNormal;
  if Why <> '' then begin Log('WSL: ' + Why); SuppressibleMsgBox(FmtMessage(ExpandConstant('{cm:WslFailed}'), [Why]), mbError, MB_OK, IDOK); end;
  if (Wsl and WslNoVirtualization) <> 0 then SuppressibleMsgBox(ExpandConstant('{cm:NoVirtualization}'), mbInformation, MB_OK, IDOK);
end;

function NeedRestart: Boolean;
begin
  Result := (Wsl and WslRestart) <> 0;
end;

{ Windows remembers a program's icon by its path: after an update it would go on showing the old one. It has to be told file by file,
  a general notice (ChangesAssociations) does not reach the taskbar. }
procedure SHChangeNotify(Event: Integer; Flags: Cardinal; Item: String; Nothing: Integer); external 'SHChangeNotify@shell32.dll stdcall';
procedure CurStepChanged(Step: TSetupStep);
var Link: String;
begin
  if Step <> ssPostInstall then exit;
  if NeedRestart and not WizardSilent then
    RegWriteStringValue(HKCU, 'Software\Microsoft\Windows\CurrentVersion\RunOnce', '{#Product}', ExpandConstant('"{app}\{#Product}.exe"'));
  Link := '\{#Product}.lnk';
  SHChangeNotify($2000, $1005, ExpandConstant('{app}\{#Product}.exe'), 0);      { SHCNE_UPDATEITEM, SHCNF_PATHW and SHCNF_FLUSH }
  SHChangeNotify($2000, $1005, ExpandConstant('{autoprograms}') + Link, 0);
  SHChangeNotify($2000, $1005, ExpandConstant('{autodesktop}') + Link, 0);
  SHChangeNotify($2000, $1005, ExpandConstant('{userappdata}\Microsoft\Internet Explorer\Quick Launch\User Pinned\TaskBar') + Link, 0);
end;

{ The console lives in a WSL distribution of its own: it is removed only if asked. A silent uninstall keeps it. WSL stays: others may use it. }
procedure CurUninstallStepChanged(Step: TUninstallStep);
var Code: Integer;
begin
  if Step <> usUninstall then exit;
  RegDeleteValue(HKCU, 'Software\Microsoft\Windows\CurrentVersion\RunOnce', '{#Product}');
  Exec(ExpandConstant('{sys}\wsl.exe'), '--terminate xdj-rx3-emulator', '', SW_HIDE, ewWaitUntilTerminated, Code);
  if UninstallSilent then exit;
  if MsgBox(ExpandConstant('{cm:RemoveData}'), mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES then begin
    Exec(ExpandConstant('{sys}\wsl.exe'), '--unregister xdj-rx3-emulator', '', SW_HIDE, ewWaitUntilTerminated, Code);
    DelTree(ExpandConstant('{localappdata}\{#Product}'), True, True, True);
  end;
end;
