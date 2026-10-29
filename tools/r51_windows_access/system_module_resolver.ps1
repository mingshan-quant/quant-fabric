# Captured-SHA shared resolver, Windows PowerShell5.1. Definitions only.
# Existing fixed SYSTEM roots only; no install, GPO, account/service/FW operation.
$script:R51ResolvedSystemModules=@{}
function Get-R51SystemRoots {
    # Parentheses are intentional: PowerShell comma binds inside the RHS of +.
    $values=@(($PSHOME+'\Modules'),'C:\Program Files\WindowsPowerShell\Modules')
    if($values.Count -ne 2 -or $values[0] -cne ($PSHOME+'\Modules') -or
        $values[1] -cne 'C:\Program Files\WindowsPowerShell\Modules'){throw 'SYSTEM_ROOT_VALUES_INVALID'}
    return $values
}
function Assert-R51TrustedWindowsFileSystem([string]$Path){
    $full=[IO.Path]::GetFullPath($Path)
    $roots=Get-R51SystemRoots
    $trusted=@('S-1-5-18','S-1-5-32-544','S-1-5-80-956008885-3418522649-1831038044-1853292631-2271478464')
    $write=[Security.AccessControl.FileSystemRights]::Write -bor [Security.AccessControl.FileSystemRights]::Delete -bor
       [Security.AccessControl.FileSystemRights]::DeleteSubdirectoriesAndFiles -bor [Security.AccessControl.FileSystemRights]::ChangePermissions -bor
       [Security.AccessControl.FileSystemRights]::TakeOwnership
    $replace=[Security.AccessControl.FileSystemRights]::Delete -bor [Security.AccessControl.FileSystemRights]::DeleteSubdirectoriesAndFiles -bor
       [Security.AccessControl.FileSystemRights]::ChangePermissions -bor [Security.AccessControl.FileSystemRights]::TakeOwnership
    if([IO.Directory]::Exists($full)){$item=[IO.FileSystemInfo]([IO.DirectoryInfo]::new($full))}
    else{$item=[IO.FileSystemInfo]([IO.FileInfo]::new($full))}
    while($null -ne $item){
        if(-not $item.Exists -or ($item.Attributes -band [IO.FileAttributes]::ReparsePoint)){throw 'SYSTEM_MODULE_PATH_REPARSE_OR_MISSING'}
        $dir=$item -is [IO.DirectoryInfo]
        if($dir){$acl=[IO.Directory]::GetAccessControl($item.FullName)}else{$acl=[IO.File]::GetAccessControl($item.FullName)}
        if($trusted -notcontains $acl.GetOwner([Security.Principal.SecurityIdentifier]).Value){throw 'SYSTEM_MODULE_OWNER_NOT_TRUSTED'}
        $mask=$write
        # At the volume root, normal CreateFolder does not permit replacement of
        # the existing protected Windows/ProgramFiles namespace. Do check DELETE_CHILD.
        if($dir -and $null -eq $item.Parent){$mask=$replace}
        foreach($ace in $acl.GetAccessRules($true,$true,[Security.Principal.SecurityIdentifier])){
            if($ace.AccessControlType -ne [Security.AccessControl.AccessControlType]::Allow){continue}
            $inheritOnly=($ace.PropagationFlags -band [Security.AccessControl.PropagationFlags]::InheritOnly) -ne 0
            if($inheritOnly){
                # CREATOR OWNER applies to each descendant's real owner. Every
                # selected manifest/ancestor owner is independently checked above.
                if($ace.IdentityReference.Value -ceq 'S-1-3-0'){continue}
                $inModuleRoot=$false
                foreach($root in $roots){if($item.FullName -ieq $root -or $item.FullName.StartsWith($root+'\',[StringComparison]::OrdinalIgnoreCase)){$inModuleRoot=$true}}
                if(-not $inModuleRoot){continue}
            }
            if(($ace.FileSystemRights -band $mask) -ne 0 -and $trusted -notcontains $ace.IdentityReference.Value){throw 'SYSTEM_MODULE_PATH_NONROOT_WRITABLE'}
        }
        if($dir){$item=$item.Parent}else{$item=$item.Directory}
    }
}
function Assert-R51SystemSourcePath([string]$Path){
    $full=[IO.Path]::GetFullPath($Path);$inside=$false
    foreach($root in (Get-R51SystemRoots)){
        if($full.StartsWith($root+'\',[StringComparison]::OrdinalIgnoreCase)){$inside=$true}
    }
    if(-not $inside){throw 'MODULE_PATH_NOT_FIXED_SYSTEM_ROOT'}
    Assert-R51TrustedWindowsFileSystem $full
}
function Get-R51ExactSystemBindings {
    # Empirical acc4/c204 metadata only, never a GAC discovery directory.
    return @(
      @{name='CimCmdlets';source='CimCmdlets';command='CimCmdlets\Get-CimInstance';path='C:\Windows\Microsoft.Net\assembly\GAC_MSIL\Microsoft.Management.Infrastructure.CimCmdlets\v4.0_1.0.0.0__31bf3856ad364e35\Microsoft.Management.Infrastructure.CimCmdlets.dll'},
      @{name='Microsoft.PowerShell.Commands.Management.dll';source='Microsoft.PowerShell.Management';command='Microsoft.PowerShell.Management\Get-Service';path='C:\Windows\Microsoft.Net\assembly\GAC_MSIL\Microsoft.PowerShell.Commands.Management\v4.0_3.0.0.0__31bf3856ad364e35\Microsoft.PowerShell.Commands.Management.dll'},
      @{name='Microsoft.PowerShell.Commands.Utility.dll';source='Microsoft.PowerShell.Utility';command='Microsoft.PowerShell.Utility\Select-Object';path='C:\Windows\Microsoft.Net\assembly\GAC_MSIL\Microsoft.PowerShell.Commands.Utility\v4.0_3.0.0.0__31bf3856ad364e35\Microsoft.PowerShell.Commands.Utility.dll'},
      @{name='Microsoft.PowerShell.Security.dll';source='Microsoft.PowerShell.Security';command='Microsoft.PowerShell.Security\Get-Acl';path='C:\Windows\Microsoft.Net\assembly\GAC_MSIL\Microsoft.PowerShell.Security\v4.0_3.0.0.0__31bf3856ad364e35\Microsoft.PowerShell.Security.dll'}
    )
}
function Get-R51ExactSystemBinding([string]$ModuleName){
    foreach($binding in (Get-R51ExactSystemBindings)){
        if($ModuleName -ieq $binding.name){return $binding}
    }
    throw ('LOADED_MODULE_NAME_NOT_FIXED: '+$ModuleName)
}
function Assert-R51ExactSystemBinding([string]$ModuleName,[string]$ModulePath,[string]$ModuleType,
    [string]$CommandType,[string]$CommandSource,[string]$AssemblyPath){
    $binding=Get-R51ExactSystemBinding $ModuleName
    if($ModuleType -cne 'Binary' -or $CommandType -cne 'Cmdlet' -or $CommandSource -ine $binding.source -or
        -not [string]::Equals($ModulePath,$binding.path,[StringComparison]::OrdinalIgnoreCase) -or
        -not [string]::Equals($AssemblyPath,$binding.path,[StringComparison]::OrdinalIgnoreCase)){
        throw 'SYSTEM_IMPLEMENTATION_BINDING_NOT_EXACT'
    }
}
function Assert-R51LoadedModuleSource($Module){
    $path=[IO.Path]::GetFullPath([string]$Module.Path);$normal=$false
    foreach($root in (Get-R51SystemRoots)){
        if($path.StartsWith($root+'\',[StringComparison]::OrdinalIgnoreCase)){$normal=$true}
    }
    if($normal){Assert-R51SystemSourcePath $path;return}
    try{$binding=Get-R51ExactSystemBinding $Module.Name}catch{
        throw ('LOADED_MODULE_NOT_FIXED: '+$Module.Name+' | '+$path)
    }
    if([string]$Module.ModuleType -cne 'Binary' -or
       -not [string]::Equals($path,$binding.path,[StringComparison]::OrdinalIgnoreCase)){
        throw ('LOADED_MODULE_PATH_TYPE_NOT_FIXED: '+$Module.Name+' | '+$path)
    }
    # Only after exact name/path/type preselection: inspect the actual qualified
    # normal system binary cmdlet and compare its implementation assembly.
    $c=@(Microsoft.PowerShell.Core\Get-Command $binding.command -ErrorAction Stop)
    if($c.Count -ne 1 -or $c[0].CommandType -ne [Management.Automation.CommandTypes]::Cmdlet -or
       $null -eq $c[0].ImplementingType -or $c[0].ModuleName -ine $binding.source){
        throw ('SYSTEM_BINARY_CMDLET_NOT_FIXED: '+$Module.Name+' | '+$path)
    }
    Assert-R51ExactSystemBinding $Module.Name $path ([string]$Module.ModuleType) ([string]$c[0].CommandType) $c[0].Source $c[0].ImplementingType.Assembly.Location
    Assert-R51TrustedWindowsFileSystem $path
}
function Read-R51SystemManifest([string]$Path){
    Assert-R51SystemSourcePath $Path
    $stream=[IO.File]::Open($Path,[IO.FileMode]::Open,[IO.FileAccess]::Read,[IO.FileShare]::Read)
    try{
        if($stream.Length -le 0 -or $stream.Length -gt 262144){throw 'SYSTEM_MANIFEST_BOUND'}
        $raw=[Array]::CreateInstance([byte],[int]$stream.Length);$o=0
        while($o -lt $raw.Length){$n=$stream.Read($raw,$o,$raw.Length-$o);if($n -le 0){throw 'SYSTEM_MANIFEST_SHORT'};$o+=$n}
        Assert-R51SystemSourcePath $Path
        $sha=[Security.Cryptography.SHA256]::Create()
        try{return ([BitConverter]::ToString($sha.ComputeHash($raw))).Replace('-','').ToLowerInvariant()}finally{$sha.Dispose()}
    }finally{$stream.Dispose()}
}
function Select-R51SystemModuleCandidate([object[]]$Candidates){
    $best=$null
    foreach($c in $Candidates){
        if($null -eq $best -or $c.root_index -lt $best.root_index -or
            ($c.root_index -eq $best.root_index -and [version]$c.version -gt [version]$best.version)){$best=$c}
        elseif($c.root_index -eq $best.root_index -and [version]$c.version -eq [version]$best.version -and
            -not [string]::Equals($c.path,$best.path,[StringComparison]::OrdinalIgnoreCase)){throw 'SYSTEM_MODULE_SAME_VERSION_AMBIGUOUS'}
    }
    if($null -eq $best){throw 'SYSTEM_MODULE_NOT_AVAILABLE_IN_TRUSTED_ROOTS'}
    return $best
}
function Resolve-R51SystemModuleManifest([string]$Name){
    $allowed=@('Microsoft.PowerShell.Utility','Microsoft.PowerShell.Management','Microsoft.PowerShell.Security',
      'Microsoft.PowerShell.LocalAccounts','CimCmdlets','NetConnection','NetTCPIP','NetSecurity','Dism')
    if($Name -notin $allowed){throw 'MODULE_NAME_NOT_FIXED'}
    if($script:R51ResolvedSystemModules.ContainsKey($Name)){
        $old=$script:R51ResolvedSystemModules[$Name]
        if((Read-R51SystemManifest $old.path) -cne $old.sha256){throw 'SYSTEM_MODULE_CHANGED_DURING_ATTEMPT'}
        return [string]$old.path
    }
    $roots=Get-R51SystemRoots
    $candidates=@();$index=0
    foreach($root in $roots){
        $moduleBase=$root+'\'+$Name
        if(-not [IO.Directory]::Exists($moduleBase)){$index++;continue}
        Assert-R51SystemSourcePath $moduleBase
        $possible=@($moduleBase+'\'+$Name+'.psd1')
        $children=@([IO.Directory]::GetDirectories($moduleBase))
        if($children.Count -gt 128){throw 'SYSTEM_MODULE_VERSION_DIRECTORY_BOUND'}
        foreach($child in $children){
            [version]$version=$null
            if([version]::TryParse([IO.Path]::GetFileName($child),[ref]$version)){
                Assert-R51SystemSourcePath $child
                $possible+=,($child+'\'+$Name+'.psd1')
            }
        }
        foreach($path in $possible){
            if(-not [IO.File]::Exists($path)){continue}
            $sha=Read-R51SystemManifest $path
            # Exact trusted absolute manifest, no user PSModulePath discovery.
            $info=@(Microsoft.PowerShell.Core\Get-Module -ListAvailable -Name $path -ErrorAction Stop)
            if($info.Count -ne 1 -or $info[0].Name -ine $Name){throw 'SYSTEM_MODULE_METADATA_UNKNOWN'}
            if($null -ne $info[0].PowerShellVersion -and $info[0].PowerShellVersion -gt $PSVersionTable.PSVersion){continue}
            $editions=$info[0].PSObject.Properties['CompatiblePSEditions']
            if($null -ne $editions -and $null -ne $editions.Value -and @($editions.Value).Count -gt 0 -and 'Desktop' -notin @($editions.Value)){continue}
            $candidates+=@{path=[IO.Path]::GetFullPath($path);sha256=$sha;version=$info[0].Version.ToString();root_index=$index}
        }
        $index++
    }
    try{$selected=Select-R51SystemModuleCandidate $candidates}catch{
        if($_.Exception.Message -ceq 'SYSTEM_MODULE_NOT_AVAILABLE_IN_TRUSTED_ROOTS'){throw ('SYSTEM_MODULE_NOT_AVAILABLE_'+$Name)}
        throw
    }
    $script:R51ResolvedSystemModules[$Name]=$selected
    return [string]$selected.path
}

function Get-R51CommandMetadata($Command){
    $path=$null;$assembly=$null
    if($null -ne $Command.Module){$path=$Command.Module.Path}
    $implementing=$Command.PSObject.Properties['ImplementingType']
    if($null -ne $implementing -and $null -ne $implementing.Value){$assembly=$implementing.Value.Assembly.Location}
    return @{name=$Command.Name;source=$Command.Source;module_name=$Command.ModuleName;module_path=$path;
      command_type=[string]$Command.CommandType;assembly_path=$assembly}
}
function Assert-R51CommandMetadataEqual($Actual,$Expected){
    foreach($field in @('name','source','module_name','module_path','command_type','assembly_path')){
        if(-not [string]::Equals([string]$Actual.$field,[string]$Expected.$field,[StringComparison]::OrdinalIgnoreCase)){
            throw ('COMMAND_EXPORT_METADATA_MISMATCH_'+$field)
        }
    }
}
function Assert-R51QualifiedCommandMetadata([string]$Requested,$Actual,[string]$Selected,$Parent,$Exported,[object[]]$Nested){
    $parts=$Requested.Split([char]92)
    if($parts.Count -ne 2 -or -not $parts[0] -or -not $parts[1]){throw 'QUALIFIED_COMMAND_SHAPE'}
    $name=$parts[0];$leaf=$parts[1]
    $allowed=@('Microsoft.PowerShell.Core','Microsoft.PowerShell.Utility','Microsoft.PowerShell.Management',
      'Microsoft.PowerShell.Security','Microsoft.PowerShell.LocalAccounts','CimCmdlets','NetConnection','NetTCPIP','NetSecurity','Dism')
    if($name -notin $allowed -or $Actual.name -ine $leaf -or $Actual.command_type -ceq 'Alias'){
        throw 'QUALIFIED_COMMAND_NAME_OR_TYPE_UNKNOWN'
    }
    # Existing direct/Core rule: the qualified command itself identifies its
    # fixed parent source. No nested/other source is admitted by this branch.
    if($Actual.source -ieq $name -and $Actual.module_name -ieq $name){return 'DIRECT'}
    if($name -notin @('NetConnection','NetSecurity','NetTCPIP') -or $Actual.command_type -cne 'Function'){
        throw 'QUALIFIED_COMMAND_DELEGATION_NOT_FIXED'
    }
    if($null -eq $Parent -or $Parent.name -ine $name -or $Parent.module_type -cne 'Manifest' -or
       -not [string]::Equals([string]$Parent.path,$Selected,[StringComparison]::OrdinalIgnoreCase) -or
       [IO.Path]::GetExtension($Selected) -ine '.psd1'){
        throw 'QUALIFIED_PARENT_MANIFEST_NOT_SELECTED'
    }
    if($null -eq $Exported){throw 'QUALIFIED_PARENT_EXPORT_MISSING'}
    Assert-R51CommandMetadataEqual $Actual $Exported
    $path=[IO.Path]::GetFullPath([string]$Actual.module_path)
    if(-not [string]::Equals([IO.Path]::GetDirectoryName($path),[IO.Path]::GetDirectoryName($Selected),[StringComparison]::OrdinalIgnoreCase) -or
       [IO.Path]::GetExtension($path) -ine '.cdxml' -or $Actual.source -ine $Actual.module_name -or
       [IO.Path]::GetFileNameWithoutExtension($path) -ine $Actual.module_name){
        throw 'QUALIFIED_CDXML_NOT_DIRECT_PARENT_LEAF'
    }
    $matches=@()
    foreach($child in $Nested){
        if($child.name -ieq $Actual.module_name -and
           [string]::Equals([string]$child.path,$path,[StringComparison]::OrdinalIgnoreCase)){$matches+=,$child}
    }
    if($matches.Count -ne 1 -or $matches[0].module_type -cne 'Cim'){
        throw 'QUALIFIED_CDXML_NESTED_MODULE_NOT_EXACT'
    }
    return 'CDXML_DIRECT_EXPORT'
}
function Resolve-R51QualifiedSystemCommand([string]$Requested){
    $parts=$Requested.Split([char]92)
    $allowed=@('Microsoft.PowerShell.Core','Microsoft.PowerShell.Utility','Microsoft.PowerShell.Management',
      'Microsoft.PowerShell.Security','Microsoft.PowerShell.LocalAccounts','CimCmdlets','NetConnection','NetTCPIP','NetSecurity','Dism')
    if($parts.Count -ne 2 -or $parts[0] -notin $allowed -or -not $parts[1]){throw 'QUALIFIED_COMMAND_SHAPE_OR_MODULE'}
    $resolved=@(Microsoft.PowerShell.Core\Get-Command -Name $Requested -ErrorAction Stop)
    if($resolved.Count -ne 1){throw ('QUALIFIED_COMMAND_NOT_UNIQUE_'+$Requested)}
    $actual=Get-R51CommandMetadata $resolved[0]
    if($actual.source -ieq $parts[0] -and $actual.module_name -ieq $parts[0]){
        [void](Assert-R51QualifiedCommandMetadata $Requested $actual '' $null $null @())
        return $resolved[0]
    }
    # Resolve rechecks the original selected manifest SHA even on a cache hit;
    # it never selects a different manifest simply because a module is loaded.
    $selected=Resolve-R51SystemModuleManifest $parts[0]
    $tops=@(Microsoft.PowerShell.Core\Get-Module -Name $parts[0])
    if($tops.Count -ne 1){throw ('QUALIFIED_PARENT_MODULE_NOT_UNIQUE_'+$Requested)}
    $top=$tops[0]
    $parent=@{name=$top.Name;path=$top.Path;module_type=[string]$top.ModuleType}
    $exported=$null
    if($top.ExportedCommands.ContainsKey($parts[1])){$exported=Get-R51CommandMetadata $top.ExportedCommands[$parts[1]]}
    $nested=@()
    foreach($child in $top.NestedModules){$nested+=@{name=$child.Name;path=$child.Path;module_type=[string]$child.ModuleType}}
    [void](Assert-R51QualifiedCommandMetadata $Requested $actual $selected $parent $exported $nested)
    # Both namespace and owner/no-write/no-reparse ancestors are checked for the
    # exact direct child. A same-root arbitrary function is never sufficient.
    Assert-R51SystemSourcePath ([string]$actual.module_path)
    return $resolved[0]
}
