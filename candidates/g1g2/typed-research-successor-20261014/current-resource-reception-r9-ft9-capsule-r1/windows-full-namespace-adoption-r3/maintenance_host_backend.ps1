param(
 [Parameter(Mandatory=$true)][ValidateSet('Probe','ContainmentProbe','Disable','Enable','Start','Stop')][string]$Verb,
 [ValidatePattern('^[0-9a-f]{64}$')][string]$ExpectedFingerprint
)
$ErrorActionPreference='Stop'
$Base='C:\quant-fabric\workers\local-01'
$Work=Join-Path $Base 'work'
$HostSource=Join-Path $Base 'WorkerHost.ps1'
$Config=Join-Path $Base 'worker_config.local-01.json'
$TaskName='QuantFabric WorkerHost local-01'
$HostPin='58ef7f1c993365525c6d5c4e1851e6cb611c80ad4cbd90374b86ed14d78d6d32'
$Predicate='BACKEND_INPUT'

function Need($Condition,[string]$Code) {
    if (-not $Condition) {$script:Predicate=$Code;throw 'finite maintenance refusal'}
}
function Hash-Bytes([byte[]]$Bytes) {
    $h=[Security.Cryptography.SHA256]::Create()
    try {return ([BitConverter]::ToString($h.ComputeHash($Bytes))).Replace('-','').ToLowerInvariant()}
    finally {$h.Dispose()}
}
function Plain([string]$Path,[long]$Limit) {
    $Item=Get-Item -LiteralPath $Path -Force
    Need (-not $Item.PSIsContainer -and $Item.Length -le $Limit) 'FILE_BOUND'
    $Current=$Item
    while ($null -ne $Current) {
        Need (-not ($Current.Attributes -band [IO.FileAttributes]::ReparsePoint)) 'PATH_ALIAS'
        $Current=if ($Current -is [IO.FileInfo]) {$Current.Directory} else {$Current.Parent}
        if ($Current -is [string]) {$Current=Get-Item -LiteralPath $Current -Force}
    }
    # Exact bytes are only hashed/parsed privately, never emitted.
    $Stream=[IO.File]::Open($Path,[IO.FileMode]::Open,[IO.FileAccess]::Read,[IO.FileShare]::Read)
    try {
        Need ($Stream.Length -le $Limit) 'FILE_BOUND'
        $Bytes=New-Object byte[] $Stream.Length
        $Offset=0
        while ($Offset -lt $Bytes.Length) {
            $Count=$Stream.Read($Bytes,$Offset,$Bytes.Length-$Offset)
            Need ($Count -gt 0) 'FILE_SHORT_READ';$Offset+=$Count
        }
        return ,$Bytes
    } finally {$Stream.Dispose()}
}
function Check-Directory([string]$Path) {
    $Current=Get-Item -LiteralPath $Path -Force
    while ($null -ne $Current) {
        Need ($Current.PSIsContainer -and -not ($Current.Attributes -band [IO.FileAttributes]::ReparsePoint)) 'DIRECTORY_ALIAS'
        $Acl=Get-Acl -LiteralPath $Current.FullName
        $Allowed=@('S-1-5-18','S-1-5-32-544',$script:UserSid)
        $Owner=$Acl.GetOwner([Security.Principal.SecurityIdentifier]).Value
        # The drive root commonly belongs to TrustedInstaller; check ownership
        # and write grants for the actual fixed project subtree only.
        if ($Current.FullName.StartsWith('C:\quant-fabric',[StringComparison]::OrdinalIgnoreCase)) {
            Need ($Allowed -contains $Owner) 'DIRECTORY_OWNER'
            foreach ($Ace in $Acl.Access) {
                $Sid=$Ace.IdentityReference.Translate([Security.Principal.SecurityIdentifier]).Value
                $Writes=[Security.AccessControl.FileSystemRights]::WriteData -bor [Security.AccessControl.FileSystemRights]::AppendData -bor [Security.AccessControl.FileSystemRights]::WriteExtendedAttributes -bor [Security.AccessControl.FileSystemRights]::WriteAttributes -bor [Security.AccessControl.FileSystemRights]::Delete -bor [Security.AccessControl.FileSystemRights]::DeleteSubdirectoriesAndFiles -bor [Security.AccessControl.FileSystemRights]::ChangePermissions -bor [Security.AccessControl.FileSystemRights]::TakeOwnership
                if ($Ace.AccessControlType -eq 'Allow' -and ($Ace.FileSystemRights -band $Writes)) {
                    Need ($Allowed -contains $Sid) 'UNQUALIFIED_DIRECTORY_WRITER'
                }
            }
        }
        $Current=$Current.Parent
    }
}
function Task-Snapshot {
    $Task=Get-ScheduledTask -TaskName $TaskName -TaskPath '\' -ErrorAction Stop
    Need (@($Task.Actions).Count -eq 1) 'TASK_ACTION_COUNT'
    $Action=@($Task.Actions)[0]
    $Arguments='-NoProfile -ExecutionPolicy Bypass -File "'+$HostSource+'" -NodeId "local-01" -ConfigPath "'+$Config+'"'
    Need ($Action.Execute -eq 'powershell.exe' -and $Action.Arguments -ceq $Arguments -and $Action.WorkingDirectory -eq $Base) 'TASK_ACTION'
    Need ($Task.Principal.UserId -in @('SYSTEM','S-1-5-18') -and $Task.Principal.RunLevel -eq 'Highest' -and $Task.Settings.MultipleInstances -eq 'IgnoreNew') 'TASK_PRINCIPAL_OR_MULTIPLE'
    $Xml=Export-ScheduledTask -TaskName $TaskName -TaskPath '\' -ErrorAction Stop
    Need ($Xml -notmatch '<Repetition>' -and $Xml -match '<ExecutionTimeLimit>PT0S</ExecutionTimeLimit>') 'TASK_SETTINGS'
    $Parsed=New-Object Xml.XmlDocument
    $Parsed.PreserveWhitespace=$false;$Parsed.LoadXml($Xml)
    $Ns=[Xml.XmlNamespaceManager]::new($Parsed.NameTable);$Ns.AddNamespace('t',$Parsed.DocumentElement.NamespaceURI)
    $Enabled=$Parsed.SelectSingleNode('/t:Task/t:Settings/t:Enabled',$Ns)
    Need ($null -ne $Enabled) 'TASK_ENABLED_FIELD'
    $WasEnabled=$Enabled.InnerText -eq 'true'
    # Only our own task enabled bit is normalized. Any other task XML change,
    # action, principal, trigger or restart contract invalidates the fingerprint.
    $Enabled.InnerText='true'
    return @{Task=$Task;Enabled=$WasEnabled;XmlSha=(Hash-Bytes ([Text.Encoding]::UTF8.GetBytes($Xml)));Fingerprint=(Hash-Bytes ([Text.Encoding]::UTF8.GetBytes($Parsed.OuterXml)))}
}

try {
    $Identity=[Security.Principal.WindowsIdentity]::GetCurrent()
    $Principal=New-Object Security.Principal.WindowsPrincipal($Identity)
    Need ($Principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) 'ADMINISTRATOR_REQUIRED'
    $script:UserSid=$Identity.User.Value
    Check-Directory $Base;Check-Directory $Work
    $HostBytes=Plain $HostSource 65536;Need ((Hash-Bytes $HostBytes) -eq $HostPin) 'HOST_SOURCE'
    # Containment acts ONLY on the already-bound fixed original task. Mutable
    # config must not prevent Disable/Stop or closure observation; it never
    # supplies their task/path/Host identity. No config is read in these verbs.
    $ConfigSha=$null
    if ($Verb -notin @('Disable','Stop','ContainmentProbe')) {
        $script:Predicate='CONFIG_READ'
        $ConfigBytes=Plain $Config 1048576
        $script:Predicate='CONFIG_JSON'
        $PrivateConfig=[Text.Encoding]::UTF8.GetString($ConfigBytes) | ConvertFrom-Json
        $ActualWork=[string]$PrivateConfig.work_dir
        $ActualLog=[string]$PrivateConfig.log_dir
        Need ((-not $ActualWork -or $ActualWork -eq $Work) -and (-not $ActualLog -or $ActualLog -eq (Join-Path $Base 'logs'))) 'CONFIG_LAYOUT'
        Need ((-not $PrivateConfig.node_id -or [string]$PrivateConfig.node_id -eq 'local-01')) 'CONFIG_NODE'
        $ConfigSha=Hash-Bytes $ConfigBytes
    }
    $Before=Task-Snapshot
    if ($Verb -ne 'Probe' -or $ExpectedFingerprint) {
        Need ($ExpectedFingerprint -and $Before.Fingerprint -eq $ExpectedFingerprint) 'TASK_EXPECTED_FINGERPRINT'
    }
    if ($Verb -eq 'Disable') {Disable-ScheduledTask -TaskName $TaskName -TaskPath '\' -ErrorAction Stop | Out-Null}
    if ($Verb -eq 'Enable') {Enable-ScheduledTask -TaskName $TaskName -TaskPath '\' -ErrorAction Stop | Out-Null}
    if ($Verb -eq 'Stop') {
        Need (-not $Before.Enabled) 'STOP_REQUIRES_DISABLED_TASK'
        Stop-ScheduledTask -TaskName $TaskName -TaskPath '\' -ErrorAction Stop
    }
    if ($Verb -eq 'Start') {
        Need ($Before.Enabled -and $Before.Task.State -ne 'Running') 'START_STATE'
        Need (-not (Test-Path -LiteralPath (Join-Path $Work 'worker_host_stop_requested.json'))) 'START_STOP_MARKER'
        Start-ScheduledTask -TaskName $TaskName -TaskPath '\' -ErrorAction Stop
    }
    $After=Task-Snapshot
    Need ($After.Fingerprint -eq $Before.Fingerprint) 'TASK_CHANGED_DURING_ACTION'
    if ($Verb -eq 'Disable') {Need (-not $After.Enabled) 'DISABLE_UNCONFIRMED'}
    if ($Verb -in @('Enable','Start')) {Need $After.Enabled 'ENABLE_UNCONFIRMED'}

    $All=@(Get-CimInstance Win32_Process -ErrorAction Stop)
    Need ($All.Count -le 4096) 'PROCESS_INVENTORY_BOUND'
    $Node=New-Object Collections.Generic.List[object]
    $Unreadable=0
    foreach ($Process in $All) {
        $Cmd=[string]$Process.CommandLine
        if (-not $Cmd) {
            if ([string]$Process.Name -match '^(python(w|[0-9.]*)?|py|powershell|pwsh)\.exe$') {$Unreadable++}
            continue
        }
        # Conservative ORIGINAL-node candidate scan, not a general process kill
        # or a claim that all D writers in the machine are absent.
        $NodeMention=$Cmd.IndexOf('local-01',[StringComparison]::OrdinalIgnoreCase) -ge 0
        $WorkerMention=$Cmd.IndexOf('local_worker_client.py',[StringComparison]::OrdinalIgnoreCase) -ge 0
        $HostMention=$Cmd.IndexOf('WorkerHost.ps1',[StringComparison]::OrdinalIgnoreCase) -ge 0
        if ($NodeMention -and ($WorkerMention -or $HostMention)) {
            $Kind=if ($WorkerMention) {'worker'} else {'host'}
            $Node.Add(@{pid=[int]$Process.ProcessId;parent_pid=[int]$Process.ParentProcessId;kind=$Kind;
                creation_utc=$Process.CreationDate.ToUniversalTime().ToString('o');command_sha256=(Hash-Bytes ([Text.Encoding]::UTF8.GetBytes($Cmd)))})
        }
    }
    Need ($Node.Count -le 32) 'NODE_PROCESS_BOUND'
    $Drive=Get-CimInstance Win32_LogicalDisk -Filter "DeviceID='C:'" -ErrorAction Stop
    $Result=@{status='OK';task_xml_sha256=$After.XmlSha;task_fingerprint=$After.Fingerprint;
        task_enabled=$After.Enabled;task_state=[string]$After.Task.State;host_source_sha256=(Hash-Bytes $HostBytes);
        config_sha256=$ConfigSha;free_bytes=[long]$Drive.FreeSpace;
        node_processes=@($Node.ToArray());unreadable_candidate_processes=$Unreadable}
    $Result | ConvertTo-Json -Depth 6 -Compress | Write-Output
    exit 0
} catch {
    @{status='REFUSED';predicate=$Predicate;raw_error_exported=$false} | ConvertTo-Json -Compress | Write-Output
    exit 2
}
