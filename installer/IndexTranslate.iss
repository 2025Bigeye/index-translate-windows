; Index-Translate 开箱即用安装器 (Inno Setup 6)
; 构建: build.ps1 调用 ISCC.exe（使用仓库内 installer\ChineseSimplified.isl 中文语言文件）
; 产物: dist\Index-Translate-Setup-<version>.exe
#ifndef AppVersion
  #define AppVersion "1.1.0"
#endif
#ifndef AppId
  #define AppId "{{8F3C1B5E-2D4A-4C6B-9F7E-1A2B3C4D5E6F}"
#endif
#define AppName "Index-Translate 本地翻译服务"
#define AppShortName "Index-Translate"
#define AppPublisher "Index-Translate Community (based on IndexTeam)"
#define AppURL "https://github.com/2025Bigeye/index-translate-windows"

[Setup]
AppId={#AppId}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher={#AppPublisher}
AppPublisherURL={#AppURL}
AppSupportURL={#AppURL}
DefaultDirName={localappdata}\Programs\IndexTranslate
DefaultGroupName=Index-Translate
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\dist
OutputBaseFilename=Index-Translate-Setup-{#AppVersion}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
SetupIconFile=..\assets\icons\v2\ico\app.ico
CloseApplications=no
DisableReadyPage=yes
UninstallDisplayName={#AppName}
UninstallDisplayIcon={app}\assets\icons\app.ico
VersionInfoVersion={#AppVersion}.0
VersionInfoDescription={#AppName} 安装程序
VersionInfoProductName={#AppShortName}

[Languages]
Name: "zh"; MessagesFile: "ChineseSimplified.isl"
Name: "en"; MessagesFile: "compiler:Default.isl"

[Types]
Name: "full"; Description: "完整安装（本地翻译引擎 + 翻译控制台 + 命令行）"
Name: "custom"; Description: "自定义安装"; Flags: iscustom

[Components]
Name: "service"; Description: "本地翻译引擎（后台代理、OpenAI 兼容接口与自检）"; Types: full custom; Flags: fixed
Name: "gui"; Description: "翻译控制台（插件配置、服务状态、托盘常驻）"; Types: full custom; Flags: fixed
Name: "cli"; Description: "命令行翻译（translate 命令与 PATH）"; Types: full custom

[Tasks]
Name: "desktopicon"; Description: "创建桌面快捷方式（翻译控制台、使用说明等）"; GroupDescription: "附加任务："; Flags: checkedonce
Name: "startup"; Description: "开机自动启动本地翻译服务"; GroupDescription: "附加任务："; Flags: checkedonce

[Files]
Source: "..\app\*"; DestDir: "{app}\app"; Excludes: "*.log,*.bak,*.bak.*,*.pid,__pycache__,*.pyc"; Flags: recursesubdirs createallsubdirs ignoreversion
Source: "..\runtime\python\*"; DestDir: "{app}\runtime\python"; Flags: recursesubdirs createallsubdirs ignoreversion
; core service: controller + first-run + CLI translation helper (the console imports translate() from it to run its connectivity test)
Source: "..\tools\itproxy.py"; DestDir: "{app}\tools"; Flags: ignoreversion
Source: "..\tools\first_run.py"; DestDir: "{app}\tools"; Flags: ignoreversion
Source: "..\tools\translate_cli.py"; DestDir: "{app}\tools"; Flags: ignoreversion
Source: "..\tools\settings_store.py"; DestDir: "{app}\tools"; Flags: ignoreversion
Source: "..\tools\tray_win.py"; DestDir: "{app}\tools"; Flags: ignoreversion
Source: "..\tools\translator_ui.py"; DestDir: "{app}\tools"; Flags: ignoreversion
Source: "..\assets\icons\v2\ico\*.ico"; DestDir: "{app}\assets\icons"; Flags: ignoreversion
Source: "launch_proxy.vbs"; DestDir: "{app}\bin"; Flags: ignoreversion
Source: "stop_proxy.vbs"; DestDir: "{app}\bin"; Flags: ignoreversion
Source: "translate.bat"; DestDir: "{app}\bin"; Components: cli; Flags: ignoreversion
Source: "translator_ui.vbs"; DestDir: "{app}\bin"; Flags: ignoreversion
Source: "write_config.bat"; DestDir: "{app}\bin"; Flags: ignoreversion
Source: "open_config_dir.bat"; DestDir: "{app}\bin"; Flags: ignoreversion
Source: "self_check.bat"; DestDir: "{app}\bin"; Flags: ignoreversion
; 安装产物以纯文本提供，避免 .md 无关联程序弹出“打开方式/病毒”恐慌
Source: "..\README_INSTALL.md"; DestDir: "{app}"; DestName: "README_INSTALL.txt"; Flags: ignoreversion
Source: "..\LICENSE"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\third_party\THIRD_PARTY_NOTICES.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\app\LICENSE"; DestDir: "{app}\app"; Flags: ignoreversion

[Icons]
Name: "{group}\翻译控制台"; Filename: "{app}\runtime\python\pythonw.exe"; Parameters: """{app}\tools\translator_ui.py"""; WorkingDir: "{app}"; IconFilename: "{app}\assets\icons\gui.ico"
Name: "{group}\命令行翻译"; Filename: "{app}\bin\translate.bat"; WorkingDir: "{app}\bin"; IconFilename: "{app}\assets\icons\cli.ico"; Components: cli
Name: "{group}\启动翻译服务"; Filename: "{app}\runtime\python\pythonw.exe"; Parameters: """{app}\tools\first_run.py"" init"; WorkingDir: "{app}"; IconFilename: "{app}\assets\icons\service-start.ico"; Flags: runminimized
Name: "{group}\停止翻译服务"; Filename: "{app}\runtime\python\pythonw.exe"; Parameters: """{app}\tools\itproxy.py"" stop"; WorkingDir: "{app}"; IconFilename: "{app}\assets\icons\service-stop.ico"
Name: "{group}\自检服务状态"; Filename: "{app}\bin\self_check.bat"; WorkingDir: "{app}\bin"; IconFilename: "{app}\assets\icons\self-check.ico"
Name: "{group}\写入沉浸式翻译配置"; Filename: "{app}\bin\write_config.bat"; WorkingDir: "{app}\bin"; IconFilename: "{app}\assets\icons\config.ico"
Name: "{group}\打开数据目录"; Filename: "{app}\bin\open_config_dir.bat"; WorkingDir: "{app}\bin"; IconFilename: "{app}\assets\icons\config.ico"
Name: "{group}\安装说明"; Filename: "{app}\README_INSTALL.txt"; IconFilename: "{app}\assets\icons\app.ico"
Name: "{group}\卸载 {#AppShortName}"; Filename: "{uninstallexe}"; IconFilename: "{app}\assets\icons\uninstall.ico"
Name: "{autodesktop}\翻译控制台"; Filename: "{app}\runtime\python\pythonw.exe"; Parameters: """{app}\tools\translator_ui.py"""; WorkingDir: "{app}"; IconFilename: "{app}\assets\icons\gui.ico"; Tasks: desktopicon
Name: "{autodesktop}\使用说明"; Filename: "{app}\README_INSTALL.txt"; WorkingDir: "{app}"; IconFilename: "{app}\assets\icons\app.ico"; Tasks: desktopicon
Name: "{autodesktop}\命令行翻译"; Filename: "{app}\bin\translate.bat"; WorkingDir: "{app}\bin"; IconFilename: "{app}\assets\icons\cli.ico"; Tasks: desktopicon; Components: cli
Name: "{autodesktop}\启动翻译服务"; Filename: "{app}\runtime\python\pythonw.exe"; Parameters: """{app}\tools\first_run.py"" init"; WorkingDir: "{app}"; IconFilename: "{app}\assets\icons\service-start.ico"; Tasks: desktopicon; Flags: runminimized

[Run]
; 首次运行：初始化数据目录 + 启动服务 + 自检 + 写 welcome.txt
Filename: "{app}\runtime\python\pythonw.exe"; Parameters: """{app}\tools\first_run.py"" init"; WorkingDir: "{app}"; StatusMsg: "正在启动本地翻译服务并自检…"; Flags: runhidden waituntilterminated
; 完成后直接打开翻译控制台（防配错主入口），不再自动打开说明文件
Filename: "{app}\runtime\python\pythonw.exe"; Parameters: """{app}\tools\translator_ui.py"""; WorkingDir: "{app}"; Description: "打开翻译控制台"; Flags: postinstall nowait skipifsilent

[UninstallRun]
Filename: "{app}\runtime\python\python.exe"; Parameters: """{app}\tools\translator_ui.py"" --quit"; Flags: runhidden; RunOnceId: "StopConsole"
Filename: "{app}\runtime\python\python.exe"; Parameters: """{app}\tools\itproxy.py"" stop"; Flags: runhidden; RunOnceId: "StopProxy"

[UninstallDelete]
Type: filesandordirs; Name: "{app}\bin"
Type: filesandordirs; Name: "{app}\tools"
Type: filesandordirs; Name: "{app}\app"
Type: filesandordirs; Name: "{app}\runtime"

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "IndexTranslateProxy"; ValueData: """{app}\runtime\python\pythonw.exe"" ""{app}\tools\first_run.py"" start"; Flags: uninsdeletevalue; Tasks: startup
; 把 bin 目录加入当前用户 PATH，终端可直接输入 translate
Root: HKCU; Subkey: "Environment"; ValueType: expandsz; ValueName: "Path"; ValueData: "{olddata};{app}\bin"; Check: NeedsAddPath('{app}\bin'); Components: cli

[Code]
function NeedsAddPath(Param: string): Boolean;
var
  OrigPath: string;
begin
  if not RegQueryStringValue(HKCU, 'Environment', 'Path', OrigPath) then
  begin
    Result := True;
    exit;
  end;
  Result := Pos(';' + Uppercase(Param) + ';', ';' + Uppercase(OrigPath) + ';') = 0;
end;

procedure RemoveFromPath(Param: string);
var
  OrigPath, NewPath: string;
begin
  if RegQueryStringValue(HKCU, 'Environment', 'Path', OrigPath) then
  begin
    NewPath := OrigPath;
    StringChangeEx(NewPath, ';' + Param, '', True);
    StringChangeEx(NewPath, Param + ';', '', True);
    if NewPath <> OrigPath then
      RegWriteExpandStringValue(HKCU, 'Environment', 'Path', NewPath);
  end;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if CurUninstallStep = usPostUninstall then
    RemoveFromPath(ExpandConstant('{app}\bin'));
end;
// 升级安装前（准备安装时 {app} 已解析）：只关闭/停止当前目标安装目录的旧控制台
// （托盘进程）与旧服务，避免占用被覆盖文件与端口冲突；不触碰其它目录的副本。
procedure CurStepChanged(CurStep: TSetupStep);
var
  ResultCode: Integer;
  OldPy, OldScript, OldUi, OldDir: String;
begin
  if CurStep = ssInstall then
  begin
    OldDir := ExpandConstant('{app}');
    OldPy := OldDir + '\runtime\python\python.exe';
    OldScript := OldDir + '\tools\itproxy.py';
    OldUi := OldDir + '\tools\translator_ui.py';
    if FileExists(OldPy) and FileExists(OldUi) then
      Exec(OldPy, '"' + OldUi + '" --quit', '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
    if FileExists(OldPy) and FileExists(OldScript) then
      Exec(OldPy, '"' + OldScript + '" stop', '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
  end;
end;
