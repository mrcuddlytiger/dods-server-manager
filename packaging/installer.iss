; Inno Setup script. Build with packaging\build.ps1 (it passes /DAppVersion=...).
; Installs for the current user only (no administrator rights needed).
#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif

[Setup]
AppId={{D82EFEDD-C153-422C-995B-2EF10B02081C}
AppName=DoD:S Server Manager
AppVersion={#AppVersion}
AppPublisher=MrCuddlyTiger
AppPublisherURL=https://github.com/mrcuddlytiger/dods-server-manager
DefaultDirName={autopf}\DoD-S Server Manager
DefaultGroupName=DoD:S Server Manager
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=dist-installer
OutputBaseFilename=DoDS-Server-Manager-Setup-{#AppVersion}
SetupIconFile=..\src\dodsm\web\static\dodsm.ico
UninstallDisplayIcon={app}\dodsm.exe
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
CloseApplications=yes

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; Flags: unchecked

[Files]
Source: "dist\dodsm\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{autoprograms}\DoD:S Server Manager"; Filename: "{app}\dodsm.exe"
Name: "{autodesktop}\DoD:S Server Manager"; Filename: "{app}\dodsm.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\dodsm.exe"; Description: "Open DoD:S Server Manager"; Flags: nowait postinstall skipifsilent

; Uninstalling removes only the program. Your servers, settings (profiles), backups and
; downloads in %LOCALAPPDATA%\dodsm and the folders you chose for servers are left alone.
