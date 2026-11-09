#ifndef SDM_VERSION
  #error SDM_VERSION must be supplied by build.ps1
#endif
[Setup]
#ifdef SDM_TEST_BUILD
AppId={{DA66AE91-880E-4ED8-977D-9AC2298A341B}
#else
AppId={{7D41A428-758B-4932-A29D-03767B5E5587}
#endif
AppName=SDM
AppVersion={#SDM_VERSION}
DefaultDirName={localappdata}\Programs\SDM
DefaultGroupName=SDM
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
OutputDir=dist
OutputBaseFilename=SDM-Setup-{#SDM_VERSION}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
UninstallDisplayIcon={app}\SDM.exe
SetupIconFile=assets\sdm.ico

[Languages]
Name: "turkish"; MessagesFile: "compiler:Languages\Turkish.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Masaüstü kısayolu oluştur"; Flags: unchecked
Name: "operaextension"; Description: "Opera eklentisini hazırla ve yükleme sayfasını aç"; Flags: unchecked
Name: "chromeextension"; Description: "Chrome eklentisini hazırla ve yükleme sayfasını aç"; Flags: unchecked
Name: "torrentfirewall"; Description: "Torrent bağlantılarına izin ver (özel ağlar, Windows yönetici onayı)"; Flags: unchecked

[Files]
Source: "dist\SDM\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "UPSTREAM-NOTICES.md"; DestDir: "{app}\notices"; Flags: ignoreversion
Source: "README*.md"; DestDir: "{app}\notices"; Flags: ignoreversion
Source: "dist\SDMHost\*"; DestDir: "{app}\browser-host"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "extension\*"; DestDir: "{app}\extension"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "extension-setup.html"; DestDir: "{app}"; Flags: ignoreversion

[Registry]
Root: HKCU; Subkey: "Software\Google\Chrome\NativeMessagingHosts\com.sdm.bridge"; ValueType: string; ValueName: ""; ValueData: "{app}\browser-host\com.sdm.bridge.json"; Flags: uninsdeletekey; Tasks: chromeextension
Root: HKCU; Subkey: "Software\Google\Chrome\NativeMessagingHosts\com.sdm.bridge"; ValueType: string; ValueName: ""; ValueData: "{app}\browser-host\com.sdm.bridge.json"; Flags: uninsdeletekey; Tasks: operaextension
Root: HKCU; Subkey: "Software\Opera Software\NativeMessagingHosts\com.sdm.bridge"; ValueType: string; ValueName: ""; ValueData: "{app}\browser-host\com.sdm.bridge.json"; Flags: uninsdeletekey; Tasks: operaextension

[Icons]
Name: "{group}\SDM"; Filename: "{app}\SDM.exe"
Name: "{autodesktop}\SDM"; Filename: "{app}\SDM.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\extension-setup.html"; Flags: shellexec postinstall skipifsilent; Tasks: operaextension chromeextension; Description: "Eklenti kurulum adımlarını göster"
Filename: "{win}\explorer.exe"; Parameters: """{app}\extension"""; Flags: nowait skipifsilent; Tasks: operaextension chromeextension
Filename: "{code:GetOperaPath}"; Parameters: "opera://extensions"; Flags: nowait skipifsilent; Tasks: operaextension; Check: OperaAvailable
Filename: "{code:GetChromePath}"; Parameters: "chrome://extensions"; Flags: nowait skipifsilent; Tasks: chromeextension; Check: ChromeAvailable
Filename: "{app}\SDM.exe"; Description: "SDM'yi aç"; Flags: nowait postinstall skipifsilent
Filename: "{app}\SDM.exe"; Flags: nowait; Check: SilentReopen

[Code]
const
  TorrentFirewallAddScript =
    '$created = @(); try {' +
    'foreach ($protocol in @(''TCP'', ''UDP'')) {' +
    '  $name = $prefix + $protocol;' +
    '  $rule = Get-NetFirewallRule -Name $name -ErrorAction SilentlyContinue;' +
    '  if ($rule) {' +
    '    $app = $rule | Get-NetFirewallApplicationFilter;' +
    '    if ($app.Program -ne $p) { throw ''Rule owner mismatch''; }' +
    '  } else {' +
    '    $created += $name;' +
    '    New-NetFirewallRule -Name $name -DisplayName (''SDM Torrent '' + $protocol)' +
    '      -Group ''SDM Torrent'' -Direction Inbound -Action Allow -Enabled True' +
    '      -Program $p -Protocol $protocol -LocalPort ''49152-65535'' -Profile Private | Out-Null;' +
    '  }' +
    '}' +
    '} catch {' +
    ' foreach ($name in $created) { Remove-NetFirewallRule -Name $name -ErrorAction SilentlyContinue; }' +
    ' throw;' +
    '}';

  TorrentFirewallRemoveScript =
    'foreach ($protocol in @(''TCP'', ''UDP'')) {' +
    '  $rule = Get-NetFirewallRule -Name ($prefix + $protocol) -ErrorAction SilentlyContinue;' +
    '  if ($rule) {' +
    '    $app = $rule | Get-NetFirewallApplicationFilter;' +
    '    if ($app.Program -eq $p) { $rule | Remove-NetFirewallRule; }' +
    '  }' +
    '}';

function TorrentFirewallKey: String;
begin
  Result := GetSHA256OfUnicodeString(Lowercase(ExpandConstant('{app}\SDM.exe')));
end;

function RunTorrentFirewall(Remove: Boolean): Boolean;
var
  AppPath, Script, Params: String;
  Code: Integer;
begin
  AppPath := ExpandConstant('{app}\SDM.exe');
  StringChangeEx(AppPath, '''', '''''', True);
  Script := '$ErrorActionPreference = ''Stop''; $p = ''' + AppPath + '''; ' +
    '$prefix = ''SDM-Torrent-' + TorrentFirewallKey + '-''; ';
  if Remove then Script := Script + TorrentFirewallRemoveScript
  else Script := Script + TorrentFirewallAddScript;
  Params := '-NoProfile -NonInteractive -WindowStyle Hidden -Command "' + Script + '"';
  Result := ShellExec('runas', ExpandConstant('{sys}\WindowsPowerShell\v1.0\powershell.exe'),
    Params, '', SW_HIDE, ewWaitUntilTerminated, Code);
  if Result then Result := Code = 0;
end;

function SilentReopen: Boolean;
begin
  #ifdef SDM_TEST_BUILD
  Result := False;
  #else
  Result := WizardSilent and (ExpandConstant('{param:SDMNOOPEN|0}') <> '1');
  #endif
end;

function GetOperaPath(Param: String): String;
begin
  Result := ExpandConstant('{localappdata}\Programs\Opera\launcher.exe');
  if not FileExists(Result) then Result := ExpandConstant('{autopf}\Opera\launcher.exe');
  if not FileExists(Result) then Result := ExpandConstant('{localappdata}\Programs\Opera GX\launcher.exe');
end;

function OperaAvailable: Boolean;
begin
  Result := FileExists(GetOperaPath(''));
end;

function GetChromePath(Param: String): String;
begin
  Result := ExpandConstant('{autopf}\Google\Chrome\Application\chrome.exe');
  if not FileExists(Result) then Result := ExpandConstant('{localappdata}\Google\Chrome\Application\chrome.exe');
end;

function ChromeAvailable: Boolean;
begin
  Result := FileExists(GetChromePath(''));
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  HostPath, JsonText: String;
begin
  if CurStep = ssPostInstall then begin
    HostPath := ExpandConstant('{app}\browser-host\SDMHost.exe');
    StringChangeEx(HostPath, '\', '\\', True);
    JsonText := '{"name":"com.sdm.bridge","description":"SDM browser bridge","path":"' + HostPath + '","type":"stdio","allowed_origins":["chrome-extension://eipmgfnkhpeaefhjpbgkccckcacafjkj/"]}';
    SaveStringToFile(ExpandConstant('{app}\browser-host\com.sdm.bridge.json'), JsonText, False);
    #ifndef SDM_TEST_BUILD
    if (not WizardSilent) and WizardIsTaskSelected('torrentfirewall') then begin
      if RunTorrentFirewall(False) then
        RegWriteDWordValue(HKCU, 'Software\SDM\TorrentFirewall', TorrentFirewallKey, 1)
      else
        MsgBox('Torrent güvenlik duvarı izni eklenmedi. İstersen kurulumu bu seçenekle yeniden çalıştırabilirsin.', mbInformation, MB_OK);
    end;
    #endif
  end;
end;

procedure RemoveTorrentAssociation;
var
  Command, Kind: String;
begin
  { 2.0.1: undo file_association.register; keys another torrent app owns are left alone. }
  if RegQueryStringValue(HKCU, 'Software\Classes\magnet\shell\open\command', '', Command) and
     (Pos(Lowercase(ExpandConstant('{app}\SDM.exe')), Lowercase(Command)) > 0) then
    RegDeleteKeyIncludingSubkeys(HKCU, 'Software\Classes\magnet');
  if RegQueryStringValue(HKCU, 'Software\Classes\.torrent', '', Kind) and (Kind = 'SDM.Torrent') then
    RegDeleteValue(HKCU, 'Software\Classes\.torrent', '');
  RegDeleteValue(HKCU, 'Software\Classes\.torrent\OpenWithProgids', 'SDM.Torrent');
  RegDeleteKeyIncludingSubkeys(HKCU, 'Software\Classes\SDM.Torrent');
  RegDeleteKeyIncludingSubkeys(HKCU, 'Software\SDM\Capabilities');
  RegDeleteValue(HKCU, 'Software\RegisteredApplications', 'SDM');
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  Enabled: Cardinal;
begin
  if CurUninstallStep = usUninstall then
    RemoveTorrentAssociation;
  #ifndef SDM_TEST_BUILD
  if (CurUninstallStep = usUninstall) and (not UninstallSilent) then begin
    if RegQueryDWordValue(HKCU, 'Software\SDM\TorrentFirewall', TorrentFirewallKey, Enabled) and (Enabled = 1) then begin
      if RunTorrentFirewall(True) then
        RegDeleteValue(HKCU, 'Software\SDM\TorrentFirewall', TorrentFirewallKey)
      else
        Log('SDM torrent kuralları kaldırılamadı.');
    end;
  end;
  #endif
end;
