; 布置工坊 —— Windows 安装程序（Inno Setup 6）
; 不要直接双击编译：由 工具\打包安装包.py 读取版本号并传入 AppVersion。
;
; 首次安装显示向导：可手动改安装目录、可勾选创建桌面快捷方式。
; 安装版下次在软件内更新时传入 /DIR=当前目录，原地升级。
; v1.8.0 起安装版是目录式：{app}\布置工坊.exe 与 {app}\_internal 必须一起安装；
; 运行环境已解包在安装目录，更新重启不用再释放一份到临时目录。单文件便携版不在安装包内。
; 程序文件在 {app}；首次启动时应用在同目录创建 用户数据\（工程、备份、导出、设置）。

#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif
#ifndef AppVersion4
  #define AppVersion4 "0.0.0.0"
#endif

[Setup]
; 升级必须沿用同一个 AppId，不能随版本改变。
AppId={{188F2896-3A2C-4333-B627-DF24F18D3348}
AppName=布置工坊
AppVersion={#AppVersion}
AppVerName=布置工坊 {#AppVersion}
AppPublisher=A177-Narrow-field
AppPublisherURL=https://github.com/A177-Narrow-field/buzhi-layout-studio
AppSupportURL=https://github.com/A177-Narrow-field/buzhi-layout-studio/issues
AppUpdatesURL=https://github.com/A177-Narrow-field/buzhi-layout-studio/releases

VersionInfoVersion={#AppVersion4}
VersionInfoProductName=布置工坊
VersionInfoProductVersion={#AppVersion4}
VersionInfoDescription=布置工坊 {#AppVersion} 安装程序
VersionInfoCompany=A177-Narrow-field

; 安装给当前用户，无需管理员权限。默认 D 盘或其他盘可在向导的安装位置页手动选择。
PrivilegesRequired=lowest
DisableDirPage=no
UsePreviousAppDir=no
DefaultDirName={sd}\布置工坊
DefaultGroupName=布置工坊
DisableProgramGroupPage=yes
AllowNoIcons=yes

ArchitecturesAllowed=x64compatible
MinVersion=10.0

OutputDir=..\发布
OutputBaseFilename=Buzhi-Layout-Studio-Setup
SetupIconFile=..\资源\app_icon.ico
UninstallDisplayIcon={app}\布置工坊.exe
UninstallDisplayName=布置工坊 {#AppVersion}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
; 就地升级时由安装程序负责关掉仍在退出的旧窗口，避免程序 EXE 被占用。
CloseApplications=yes
RestartApplications=no

[Languages]
Name: "cn"; MessagesFile: "ChineseSimplified.isl"

[Tasks]
Name: "desktopicon"; Description: "创建桌面快捷方式"; GroupDescription: "附加快捷方式："; Flags: checkedonce

[Files]
; v1.8.0：目录版的主程序与 _internal 一起装入 {app}；不能再取发布目录里的单文件便携版。
Source: "..\发布\安装载荷\布置工坊\布置工坊.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\发布\安装载荷\布置工坊\_internal\*"; DestDir: "{app}\_internal"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\资源\app_icon.ico"; DestDir: "{app}"; DestName: "布置工坊.ico"; Flags: ignoreversion
Source: "..\README.md"; DestDir: "{app}"; DestName: "使用说明.md"; Flags: ignoreversion
Source: "..\..\CHANGELOG.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\..\LICENSE"; DestDir: "{app}"; Flags: ignoreversion
; v1.6.7：从旧的 onefile 更新器启动时，安装程序会继承旧进程的 _PYI_* 标记。
; 自动重启不直接运行 EXE，而由这个 ASCII 启动器清除标记并用官方 RESET=1 启动。
Source: "launch-clean.cmd"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\布置工坊"; Filename: "{app}\布置工坊.exe"; IconFilename: "{app}\布置工坊.ico"; IconIndex: 0
Name: "{group}\卸载 布置工坊"; Filename: "{uninstallexe}"
Name: "{autodesktop}\布置工坊"; Filename: "{app}\布置工坊.exe"; IconFilename: "{app}\布置工坊.ico"; IconIndex: 0; Tasks: desktopicon

[Run]
; 不直接 Filename: "{app}\布置工坊.exe"：旧版更新器污染的环境会让新 onefile 跳过解压。
Filename: "{sys}\cmd.exe"; Parameters: "/d /c """"{app}\launch-clean.cmd"" ""{app}\布置工坊.exe"""""; Description: "立即运行 布置工坊"; Flags: runhidden nowait postinstall

[UninstallDelete]
; v1.6.2 起彻底卸载：程序自带的用户数据（工程 / 备份 / 导出 / 设置 / 模板 / 更新缓存）一并永久删除，不留残留。
Type: filesandordirs; Name: "{app}\用户数据"
Type: dirifempty; Name: "{app}"
