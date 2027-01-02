; AgentWatch Windows Inno Setup Installer Script (Python-free, user-level install)
#ifndef MyAppVersion
  #define MyAppVersion "1.2.0"
#endif

[Setup]
AppId={{8F9E7D6C-4B3A-4210-9F8E-7D6C5B4A3210}
AppName=AgentWatch
AppVersion={#MyAppVersion}
AppPublisher=duxuyango
AppPublisherURL=https://github.com/duxuyango/AgentWatch
AppSupportURL=https://github.com/duxuyango/AgentWatch/issues
DefaultDirName={autopf}\AgentWatch
DefaultGroupName=AgentWatch
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
OutputDir=..\dist\installers
OutputBaseFilename=AgentWatch-v{#MyAppVersion}-Setup
SetupIconFile=..\assets\agentwatch.ico
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern
ArchitecturesInstallIn64BitMode=x64compatible
UninstallDisplayIcon={app}\AgentWatch.exe

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Create a Desktop shortcut / 创建桌面快捷方式"; GroupDescription: "Additional shortcuts:"; Flags: checkedonce
Name: "autostart"; Description: "Start AgentWatch minimized on Windows login / 开机静默自启"; GroupDescription: "Startup:"; Flags: unchecked

[Files]
Source: "..\dist\AgentWatch\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\AgentWatch"; Filename: "{app}\AgentWatch.exe"
Name: "{group}\Uninstall AgentWatch"; Filename: "{uninstallexe}"
Name: "{autodesktop}\AgentWatch"; Filename: "{app}\AgentWatch.exe"; Tasks: desktopicon

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "AgentWatch"; ValueData: """{app}\AgentWatch.exe"" --minimized"; Flags: uninsdeletevalue; Tasks: autostart

[Run]
Filename: "{app}\AgentWatch.exe"; Description: "Launch AgentWatch / 立即启动 AgentWatch"; Flags: nowait postinstall skipifsilent
