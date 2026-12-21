[Setup]
AppId=GoodsAgentAdvisor
AppName=Goods Agent Advisor
AppVersion=3.2.1
DefaultDirName={localappdata}\Programs\GoodsAgentAdvisor
PrivilegesRequired=lowest
OutputDir=..\release
OutputBaseFilename=Goods-Advisor-3.2.1-Setup
Compression=lzma2/fast
SolidCompression=yes
SetupIconFile=..\assets\goods.ico
UninstallDisplayIcon={app}\GoodsAdvisor.exe
[Files]
Source: "..\assets\goods.ico"; DestDir: "{app}"; DestName: "GoodsAdvisor-311.ico"; Flags: ignoreversion
Source: "..\dist321\GoodsAdvisor\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion
Source: "..\extension\*"; DestDir: "{app}\extension"; Flags: recursesubdirs ignoreversion
[Icons]
Name: "{autoprograms}\Goods Agent Advisor"; Filename: "{app}\GoodsAdvisor.exe"; IconFilename: "{app}\GoodsAdvisor-311.ico"; IconIndex: 0; WorkingDir: "{app}"
Name: "{autodesktop}\Goods Agent Advisor"; Filename: "{app}\GoodsAdvisor.exe"; IconFilename: "{app}\GoodsAdvisor-311.ico"; IconIndex: 0; WorkingDir: "{app}"
[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueName: "GoodsAgentAdvisor"; Flags: uninsdeletevalue dontcreatekey


