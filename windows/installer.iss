; installer.iss - the Windows installer (Inno Setup 6), built by build.ps1 -Installer. For the current user: no administrator rights.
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
en.RemoveData=Also delete the console prepared from your firmware, its settings and any change not yet written to a USB drive?%n%nYour tracks and backups in Documents are kept either way.
it.RemoveData=Eliminare anche la console preparata dal firmware, le sue impostazioni e le modifiche non ancora scritte su una chiavetta?%n%nI brani e le copie di sicurezza in Documenti restano in ogni caso.

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[InstallDelete]
Type: files; Name: "{app}\engine.*"

[Files]
Source: "..\build\windows\*"; DestDir: "{app}"; Excludes: "engine.tar.gz"; Flags: ignoreversion
Source: "..\build\windows\engine.tar.gz"; DestDir: "{app}"; Flags: ignoreversion nocompression

[Icons]
Name: "{autoprograms}\{#Product}"; Filename: "{app}\{#Product}.exe"; WorkingDir: "{app}"
Name: "{autodesktop}\{#Product}"; Filename: "{app}\{#Product}.exe"; WorkingDir: "{app}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#Product}.exe"; Description: "{cm:LaunchProgram,{#Product}}"; Flags: nowait postinstall skipifsilent

[Code]
{ Windows remembers a program's icon by its path: after an update it would go on showing the old one. It has to be told file by file,
  a general notice (ChangesAssociations) does not reach the taskbar. }
procedure SHChangeNotify(Event: Integer; Flags: Cardinal; Item: String; Nothing: Integer); external 'SHChangeNotify@shell32.dll stdcall';
procedure CurStepChanged(Step: TSetupStep);
var Link: String;
begin
  if Step <> ssPostInstall then exit;
  Link := '\{#Product}.lnk';
  SHChangeNotify($2000, $1005, ExpandConstant('{app}\{#Product}.exe'), 0);      { SHCNE_UPDATEITEM, SHCNF_PATHW and SHCNF_FLUSH }
  SHChangeNotify($2000, $1005, ExpandConstant('{autoprograms}') + Link, 0);
  SHChangeNotify($2000, $1005, ExpandConstant('{autodesktop}') + Link, 0);
  SHChangeNotify($2000, $1005, ExpandConstant('{userappdata}\Microsoft\Internet Explorer\Quick Launch\User Pinned\TaskBar') + Link, 0);
end;

{ The console lives in a WSL distribution of its own: it is removed only if asked. A silent uninstall keeps it. }
procedure CurUninstallStepChanged(Step: TUninstallStep);
var Code: Integer;
begin
  if Step <> usUninstall then exit;
  Exec(ExpandConstant('{sys}\wsl.exe'), '--terminate xdj-rx3-emulator', '', SW_HIDE, ewWaitUntilTerminated, Code);
  if UninstallSilent then exit;
  if MsgBox(ExpandConstant('{cm:RemoveData}'), mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES then begin
    Exec(ExpandConstant('{sys}\wsl.exe'), '--unregister xdj-rx3-emulator', '', SW_HIDE, ewWaitUntilTerminated, Code);
    DelTree(ExpandConstant('{localappdata}\{#Product}'), True, True, True);
  end;
end;
