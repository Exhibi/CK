#define MyAppName "仓库管理系统"
#define MyAppVersion "1.0.0"
#define MyAppExeName "WarehouseManagement.exe"
[Setup]
AppId={{8E0F71F2-1A19-4E2B-8C53-8C4A6B8D7F10}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
DefaultDirName={autopf}\{#MyAppName}
DefaultGroupName={#MyAppName}
OutputDir=..\installer_output
OutputBaseFilename=仓库管理系统_V1.0_安装程序
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
PrivilegesRequired=admin
[Files]
Source: "..\dist\{#MyAppExeName}"; DestDir: "{app}"; Flags: ignoreversion
[Icons]
Name: "{autoprograms}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
; The database in %LOCALAPPDATA%\CKWarehouse is intentionally retained on uninstall.
