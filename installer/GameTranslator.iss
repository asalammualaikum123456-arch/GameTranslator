#define AppName "GameTranslator"
#define AppVersion "1.0.3"
#define AppPublisher "GameTranslateID"
#define AppExeName "GameTranslateID.exe"

[Setup]
AppId={{B62F2E86-9A73-4D77-AE0F-1B57A6F7E4C1}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher={#AppPublisher}
PrivilegesRequired=lowest
DefaultDirName={userappdata}\{#AppName}
DefaultGroupName={#AppName}
UninstallDisplayIcon={app}\{#AppExeName}
OutputDir=..\installer
OutputBaseFilename=GameTranslator-Setup-V1.0.3
Compression=lzma
SolidCompression=yes
WizardStyle=modern

[Tasks]
Name: "desktopicon"; Description: "Buat pintasan desktop"; GroupDescription: "Pintasan:"
Name: "quicklaunchicon"; Description: "Buat pintasan Quick Launch"; GroupDescription: "Pintasan:"

[Files]
Source: "..\dist\GameTranslateID.exe"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#AppExeName}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExeName}"; Tasks: desktopicon
Name: "{userappdata}\Microsoft\Internet Explorer\Quick Launch\{#AppName}"; Filename: "{app}\{#AppExeName}"; Tasks: quicklaunchicon

[Run]
Filename: "{app}\{#AppExeName}"; Description: "Jalankan {#AppName}"; Flags: nowait postinstall skipifsilent
