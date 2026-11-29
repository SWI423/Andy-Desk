; Andy 安装器（Inno Setup 6+）
; 用法：iscc packaging\andy_installer.iss
; 前置：先运行 packaging\build.ps1，确认 dist\Andy\Andy.exe 存在。
; 产物：dist\installer\Andy-Setup-1.0.0.exe
; 说明：默认装到当前用户目录，不需要管理员权限；用户数据仍在 %LOCALAPPDATA%\Andy，
;       卸载不会删除数据库、日志和知识库。

#define MyAppName "Andy"
#define MyAppVersion "1.0.0"
#define MyAppPublisher "Andy"
#define MyAppExeName "Andy.exe"

[Setup]
AppId={{7B2E4C1A-9D3F-4A62-8C15-2F6E9B0D4A71}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={localappdata}\Programs\Andy
DefaultGroupName=Andy
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=..\dist\installer
OutputBaseFilename=Andy-Setup-{#MyAppVersion}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
UninstallDisplayIcon={app}\{#MyAppExeName}
; 未购买代码签名证书时不签名；有证书请先运行 scripts\sign_build.ps1 再编译本脚本

[Languages]
Name: "chinesesimplified"; MessagesFile: "compiler:Languages\ChineseSimplified.isl"

[Tasks]
Name: "desktopicon"; Description: "创建桌面快捷方式"; GroupDescription: "附加任务："; Flags: unchecked

[Files]
Source: "..\dist\Andy\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion

[Icons]
Name: "{group}\Andy"; Filename: "{app}\{#MyAppExeName}"
Name: "{group}\卸载 Andy"; Filename: "{uninstallexe}"
Name: "{autodesktop}\Andy"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "启动 Andy"; Flags: nowait postinstall skipifsilent
