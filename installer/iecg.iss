; ================================================================
; Skrip Inno Setup untuk installer Windows aplikasi I-ECG
; Dibangun otomatis oleh GitHub Actions (.github/workflows/release.yml):
;   ISCC.exe /DAppVersion=1.0.0 installer\iecg.iss
; Masukan: folder dist\I-ECG hasil PyInstaller (installer\iecg.spec)
; ================================================================
#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif

[Setup]
AppId={{6C1F7E2A-3B4D-4E8F-9A21-5D7C0B9E1F42}
AppName=I-ECG (Intelligent ECG System)
AppVersion={#AppVersion}
AppVerName=I-ECG {#AppVersion}
AppPublisher=Teknik Elektro Universitas Negeri Semarang
AppPublisherURL=https://github.com/ysftr411/I-ECG-UNNES-2026
AppSupportURL=https://iecg-docs.vercel.app
AppUpdatesURL=https://github.com/ysftr411/I-ECG-UNNES-2026/releases/latest
DefaultDirName={autopf}\I-ECG
DefaultGroupName=I-ECG
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
OutputDir=Output
OutputBaseFilename=I-ECG-Setup
SetupIconFile=iecg.ico
UninstallDisplayIcon={app}\I-ECG.exe
UninstallDisplayName=I-ECG (Intelligent ECG System)
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
CloseApplications=yes
VersionInfoVersion={#AppVersion}
VersionInfoProductName=I-ECG

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[InstallDelete]
; Saat memperbarui versi, hapus pustaka lama agar tidak tercampur dengan versi baru
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "..\dist\I-ECG\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\I-ECG"; Filename: "{app}\I-ECG.exe"
Name: "{group}\Uninstall I-ECG"; Filename: "{uninstallexe}"
Name: "{autodesktop}\I-ECG"; Filename: "{app}\I-ECG.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\I-ECG.exe"; Description: "{cm:LaunchProgram,I-ECG}"; Flags: nowait postinstall skipifsilent
