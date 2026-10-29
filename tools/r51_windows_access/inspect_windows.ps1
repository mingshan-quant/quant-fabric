# Read-only native facts. Run in the original project session; never elevates.
# No key contents, credentials, business DB, task changes or signing operation.
[CmdletBinding()]
param()
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
function Sha([byte[]]$raw) {
    $h = [Security.Cryptography.SHA256]::Create()
    try { return ([BitConverter]::ToString($h.ComputeHash($raw))).Replace('-','').ToLowerInvariant() }
    finally { $h.Dispose() }
}
function FactFile([string]$path, [int]$cap) {
    if (-not [IO.File]::Exists($path)) { return @{state='ABSENT'; path=$path} }
    $before = Get-Item -LiteralPath $path -Force
    if (($before.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0 -or $before.Length -gt $cap) {
        throw 'FIXED_FILE_REPARSE_OR_BOUND'
    }
    $s = [IO.File]::Open($path,[IO.FileMode]::Open,[IO.FileAccess]::Read,[IO.FileShare]::Read)
    try {
        if ($s.Length -gt $cap) { throw 'FIXED_FILE_BOUND' }
        $raw = New-Object byte[] ([int]$s.Length)
        $n=0; while ($n -lt $raw.Length) { $got=$s.Read($raw,$n,$raw.Length-$n); if($got -le 0){throw 'SHORT_READ'}; $n+=$got }
        $after = Get-Item -LiteralPath $path -Force
        if ($before.Length -ne $after.Length -or $before.LastWriteTimeUtc -ne $after.LastWriteTimeUtc) {throw 'FILE_CHANGED'}
        $acl=Get-Acl -LiteralPath $path
        return @{state='PRESENT';path=$path;bytes=$raw.Length;sha256=(Sha $raw);
            owner_sid=$acl.GetOwner([Security.Principal.SecurityIdentifier]).Value;
            sddl=$acl.GetSecurityDescriptorSddlForm([Security.AccessControl.AccessControlSections]::Access)}
    } finally { $s.Dispose() }
}
$identity=[Security.Principal.WindowsIdentity]::GetCurrent()
$principal=[Security.Principal.WindowsPrincipal]::new($identity)
$result=@{schema='qf.r51.windows-access-native-facts.v1';at=[datetime]::UtcNow.ToString('yyyy-MM-ddTHH:mm:ssZ');
    user_sid=$identity.User.Value;user_name=$identity.Name;
    elevated=$principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator);
    powershell_version=$PSVersionTable.PSVersion.ToString();process_64bit=[Environment]::Is64BitProcess;
    os_64bit=[Environment]::Is64BitOperatingSystem;os_version=[Environment]::OSVersion.Version.ToString();
    system_root=$env:SystemRoot;program_data=$env:ProgramData;powershell_home=$PSHOME}
try {$result.capability=Get-WindowsCapability -Online -Name 'OpenSSH.Server~~~~0.0.1.0' | Select-Object Name,State}
catch {$result.capability=@{state='UNKNOWN';error_type=$_.Exception.GetType().FullName}}
try {$result.sshd=@(Get-CimInstance Win32_Service -Filter "Name='sshd'" -OperationTimeoutSec 3 |
    Select-Object Name,State,StartMode,PathName,StartName,ProcessId)}
catch {$result.sshd=@{state='UNKNOWN';error_type=$_.Exception.GetType().FullName}}
try {$result.port22=@(Get-NetTCPConnection -State Listen | Where-Object LocalPort -eq 22 |
    Select-Object LocalAddress,LocalPort,OwningProcess)}
catch {$result.port22=@{state='UNKNOWN';error_type=$_.Exception.GetType().FullName}}
try {$result.network=@(Get-NetIPAddress -AddressFamily IPv4 -InterfaceAlias 'WLAN' |
    Select-Object IPAddress,PrefixLength,InterfaceAlias,InterfaceIndex,AddressState);
    $result.profiles=@(Get-NetConnectionProfile -InterfaceAlias 'WLAN' |
    Select-Object Name,InterfaceAlias,InterfaceIndex,NetworkCategory,IPv4Connectivity)}
catch {$result.network=@{state='UNKNOWN';error_type=$_.Exception.GetType().FullName}}
try {$result.firewall_profiles=@(Get-NetFirewallProfile -PolicyStore ActiveStore |
    Select-Object Name,Enabled,DefaultInboundAction,AllowLocalFirewallRules,AllowInboundRules);
    $rules=@(Get-NetFirewallRule -PolicyStore ActiveStore -Enabled True -Direction Inbound -Action Allow)
    if($rules.Count -gt 1024){throw 'FIREWALL_ENUM_BOUND'}
    $selected=@(); foreach($rule in $rules){
        $ports=@($rule | Get-NetFirewallPortFilter)
        foreach($port in $ports){
            if([string]$port.Protocol -notin @('TCP','6','Any','256')){continue}
            # Include Any/dynamic/ranged ports for later exact review; do not infer they are safe.
            if(([string]$port.LocalPort -eq '22') -or ([string]$port.LocalPort -notmatch '^\d+$')){
                $app=@($rule | Get-NetFirewallApplicationFilter | Select-Object Program)
                $svc=@($rule | Get-NetFirewallServiceFilter | Select-Object Service)
                $addr=@($rule | Get-NetFirewallAddressFilter | Select-Object LocalAddress,RemoteAddress)
                $selected+=@{name=$rule.Name;profile=[string]$rule.Profile;source=[string]$rule.PolicyStoreSourceType;
                    port=[string]$port.LocalPort;protocol=[string]$port.Protocol;app=$app;service=$svc;address=$addr}
            }
        }
    }; $result.possible_tcp22_rules=$selected
} catch {$result.firewall_profiles=@{state='UNKNOWN';error_type=$_.Exception.GetType().FullName}}
try {$u=Get-LocalUser -Name 'qfmigrate' -ErrorAction Stop;
    $result.qfmigrate=@{state='PRESENT';sid=$u.SID.Value;enabled=$u.Enabled}}
catch {if($_.Exception.GetType().Name -eq 'UserNotFoundException'){$result.qfmigrate=@{state='ABSENT'}}
    else{$result.qfmigrate=@{state='UNKNOWN';error_type=$_.Exception.GetType().FullName}}}
try {$r=[Microsoft.Win32.Registry]::LocalMachine.OpenSubKey('SOFTWARE\OpenSSH',$false)
    if($null -eq $r){$result.default_shell=@{state='REGISTRY_KEY_ABSENT_DEFAULT_CMD'}}
    else{try{$result.default_shell=@{state='READ';value=$r.GetValue('DefaultShell',$null);
        option=$r.GetValue('DefaultShellCommandOption',$null)}}finally{$r.Dispose()}}}
catch {$result.default_shell=@{state='UNKNOWN';error_type=$_.Exception.GetType().FullName}}
$result.fixed_files=@()
foreach($item in @(@('D:\qf_thin\handoff\R46_PREFLIGHT_20261028.json',4096),
    @('D:\qf_thin\producer\engineering_client_v1.py',100000),@('D:\qf_thin\producer\contract_v1.py',20000),
    @('C:\ProgramData\ssh\sshd_config',32768))){
    try {$result.fixed_files+=FactFile ([string]$item[0]) ([int]$item[1])}
    catch {$result.fixed_files+=@{state='UNKNOWN';path=[string]$item[0];error_type=$_.Exception.GetType().FullName}}
}
$raw=$result | ConvertTo-Json -Depth 9 -Compress
if([Text.Encoding]::UTF8.GetByteCount($raw) -gt 32768){throw 'FACT_OUTPUT_BOUND'}
[Console]::Out.WriteLine($raw)
