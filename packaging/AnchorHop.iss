[Setup]
AppId=A-run.AnchorHop
AppName=AnchorHop
AppVersion=1.4.2
AppPublisher=A-run
DefaultDirName={localappdata}\Programs\AnchorHop
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\dist\release
OutputBaseFilename=AnchorHop-v1.4.2-windows-x64-setup
UninstallDisplayIcon={app}\AnchorHop.exe
SetupIconFile=anchorhop.ico
WizardStyle=modern
Compression=lzma2
SolidCompression=yes
[Tasks]
Name: desktopicon; Description: "Create a desktop shortcut"; Flags: unchecked
[Files]
Source: "..\dist\bundle\AnchorHop\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
[Icons]
Name: "{userprograms}\AnchorHop"; Filename: "{app}\AnchorHop.exe"; WorkingDir: "{app}"; AppUserModelID: "A-run.AnchorHop"
Name: "{userdesktop}\AnchorHop"; Filename: "{app}\AnchorHop.exe"; WorkingDir: "{app}"; AppUserModelID: "A-run.AnchorHop"; Tasks: desktopicon
