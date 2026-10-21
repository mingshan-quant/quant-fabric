# One v1784 protected-profile bootstrap. Actual signed Main scope is required.
# No Task/UAC/credential/SSH-key creation or general command interface.
$ErrorActionPreference='Stop'
$Root='C:\Users\v1784\AppData\Local\QuantFabric\fixed-forward213-r1'
$Ssh='C:\Windows\System32\OpenSSH\ssh-keygen.exe'
$Python='C:\quant-fabric\workers\local-01\worker-venv\Scripts\python.exe'
$Namespace='qf-local01-pointer-forward213-v1'
$Public='ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAINoPyEoXohhNIsQVET1jfZssCfM75j5PrUSD90Tk9DdT'
function Need($ok,$code){if(-not $ok){throw $code}}
function Hash([byte[]]$b){$h=[Security.Cryptography.SHA256]::Create();try{return ([BitConverter]::ToString($h.ComputeHash($b))).Replace('-','').ToLowerInvariant()}finally{$h.Dispose()}}
function Plain($p,$cap){$i=Get-Item -LiteralPath $p -Force;Need (-not $i.PSIsContainer -and $i.Length -le $cap) 'BOUND';$x=$i;while($null -ne $x){Need (-not ($x.Attributes -band [IO.FileAttributes]::ReparsePoint)) 'ALIAS';$x=if($x -is [IO.FileInfo]){$x.Directory}else{$x.Parent}};return ,[IO.File]::ReadAllBytes($p)}
function Protected($p){$a=Get-Acl -LiteralPath $p;$sid=[Security.Principal.WindowsIdentity]::GetCurrent().User.Value;$ok=@($sid,'S-1-5-18','S-1-5-32-544');Need ($ok -contains $a.GetOwner([Security.Principal.SecurityIdentifier]).Value) 'OWNER';foreach($e in $a.Access){$who=$e.IdentityReference.Translate([Security.Principal.SecurityIdentifier]).Value;Need (-not($e.AccessControlType -eq 'Allow' -and ($e.FileSystemRights -band 852310) -and $ok -notcontains $who)) 'FOREIGN_WRITER'}}
try{
 Need ([Security.Principal.WindowsIdentity]::GetCurrent().Name -match '\\v1784$') 'FIXED_ACTOR'
 Protected 'C:\Users\v1784\AppData\Local'
 if(-not(Test-Path -LiteralPath $Root)){New-Item -ItemType Directory -Path $Root | Out-Null}
 Protected $Root
 Need ((Hash (Plain $Ssh 2097152)) -ceq 'c9dc170cd161db87e75eb6cf282f1325005b9e35628b9a36cb19883a8be1a34f') 'SSH_BINARY'
 Need ((Hash (Plain $Python 524288)) -ceq 'da39450b4e33ae80583f197b1654bb7e0d5298c7f29ffd2161ac1ad557c7f0c6') 'PYTHON_BINARY'
 $Payload=Plain (Join-Path $Root 'approved213.json') 8192
 $null=Plain (Join-Path $Root 'approved213.json.sig') 4096
 $Line='cloud-hub-01 namespaces="'+$Namespace+'" '+$Public+"`n"
 $Signers=Join-Path $Root 'allowed_signers'
 $Bytes=[Text.Encoding]::UTF8.GetBytes($Line)
 if(Test-Path -LiteralPath $Signers){Need ((Hash (Plain $Signers 1024)) -ceq (Hash $Bytes)) 'SIGNER_CONFLICT'}else{$s=[IO.File]::Open($Signers,'CreateNew','Write','None');try{$s.Write($Bytes,0,$Bytes.Length);$s.Flush($true)}finally{$s.Dispose()}}
 # Native stdin bytes, not PowerShell text-pipeline encoding or a passphrase.
 $psi=New-Object Diagnostics.ProcessStartInfo;$psi.FileName=$Ssh
 $psi.Arguments='-Y verify -f "'+$Signers+'" -I cloud-hub-01 -n '+$Namespace+' -s "'+(Join-Path $Root 'approved213.json.sig')+'"'
 $psi.UseShellExecute=$false;$psi.CreateNoWindow=$true;$psi.RedirectStandardInput=$true;$psi.RedirectStandardOutput=$true;$psi.RedirectStandardError=$true
 $p=[Diagnostics.Process]::Start($psi);$p.StandardInput.BaseStream.Write($Payload,0,$Payload.Length);$p.StandardInput.Close();if(-not $p.WaitForExit(10000)){$p.Kill();$null=$p.WaitForExit(3000);throw 'OWN_VERIFY_CHILD_TIMEOUT'};Need ($p.ExitCode -eq 0) 'AUTHORIZED_SIGNATURE'
 $v=[Text.Encoding]::UTF8.GetString($Payload)|ConvertFrom-Json
 Need ($PSCommandPath -ceq (Join-Path $Root 'bootstrap_fixed_forward213.ps1') -and (Hash (Plain $PSCommandPath 16384)) -ceq $v.bootstrap_sha256) 'SIGNED_BOOTSTRAP_PIN'
 $Main=Plain (Join-Path $Root 'Root-approved-forward213.Main.json') 8192
 Need ($v.Main_ref.path -ceq 'MAIN_LOCAL01_FORWARD213_MAINTENANCE_APPROVAL_R1.json' -and $Main.Length -eq $v.Main_ref.bytes -and (Hash $Main) -ceq $v.Main_ref.sha256) 'SIGNED_MAIN_WHOLE_REF'
 $Scope=[Text.Encoding]::UTF8.GetString($Main)|ConvertFrom-Json
 Need ($v.schema -ceq 'local01_fixed_forward213_signed_file_maintenance_v1' -and $v.node -ceq 'local-01' -and $v.action -ceq 'forward213' -and $Scope.schema -ceq 'local01_fixed_forward213_Main_scope_v1' -and $Scope.node -ceq 'local-01' -and $Scope.action -ceq 'forward213' -and $Scope.namespace -ceq $Namespace) 'MAIN_SCOPE'
 $Now=[DateTimeOffset]::UtcNow;$Begin=[DateTimeOffset]::Parse($v.issued_utc);$End=[DateTimeOffset]::Parse($v.expires_utc)
 Need ($Begin.Offset.Ticks -eq 0 -and $End.Offset.Ticks -eq 0 -and $Begin -le $Now -and $Now -lt $End -and ($End-$Begin).TotalSeconds -le 600) 'WINDOW'
 Need ($v.source_bundle.name -ceq 'local01-fixed-forward213-source-r1.zip' -and $v.source_bundle.bytes -gt 0 -and $v.source_bundle.bytes -le 131072) 'SOURCE_BUNDLE'
 $Code=@'
import hashlib,json,pathlib,ssl,sys,time,urllib.request
try:
 r=pathlib.Path('C:/Users/v1784/AppData/Local/QuantFabric/fixed-forward213-r1');p=json.loads((r/'approved213.json').read_bytes());c=json.loads(pathlib.Path('C:/quant-fabric/workers/local-01/worker_config.local-01.json').read_bytes())
 assert c['node_id']=='local-01' and c['hub_api_url'].rstrip('/')=='https://47.239.19.85:18080'
 ca=c.get('hub_ca_file') or 'C:/quant-fabric/workers/local-01/work/worker_releases/V1.1.23.193/cloud_hub_worker_ca.pem'
 class No(urllib.request.HTTPRedirectHandler):
  def redirect_request(self,*a,**k):raise ValueError('REDIRECT')
 o=urllib.request.build_opener(urllib.request.ProxyHandler({}),urllib.request.HTTPSHandler(context=ssl.create_default_context(cafile=ca)),No())
 u='https://47.239.19.85:18080/api/package/local01-fixed-forward213-source-r1.zip';q=urllib.request.Request(u,headers={'Authorization':'Bearer '+c['worker_api_token'],'Accept-Encoding':'identity'})
 start=time.monotonic()
 with o.open(q,timeout=5) as a:
  assert a.status==200 and a.geturl()==u and a.headers.get('X-QF-Package-Access')=='node-bound-v1' and a.headers.get('Content-Encoding','identity')=='identity' and not a.headers.get('Transfer-Encoding')
  assert int(a.headers['Content-Length'])==p['source_bundle']['bytes'];parts=[];n=0
  while True:
   assert time.monotonic()-start<30
   x=a.read1(min(16384,131073-n))
   if not x:break
   parts.append(x);n+=len(x);assert n<=131072
  b=b''.join(parts)
 assert len(b)==p['source_bundle']['bytes'] and hashlib.sha256(b).hexdigest()==p['source_bundle']['sha256']
 with (r/'source.zip').open('xb') as w:w.write(b)
except BaseException as e:
 print(type(e).__name__);sys.exit(2)
'@
 & $Python -I -B -S -c $Code
 Need ($LASTEXITCODE -eq 0) 'PRIVATE_SOURCE_GET'
 Add-Type -AssemblyName System.IO.Compression.FileSystem
 $Zip=[IO.Compression.ZipFile]::OpenRead((Join-Path $Root 'source.zip'))
 try{
  $Names=@('fixed_forward213.py','windows_io.py','lifecycle.original.py');Need ($Zip.Entries.Count -eq 3) 'EXACT_MEMBERS'
  $Seen=@{}
  foreach($e in $Zip.Entries){Need ($Names -ccontains $e.FullName -and -not $Seen.ContainsKey($e.FullName) -and $e.Length -gt 0 -and $e.Length -le 65536) 'CLOSED_MEMBER';$Seen[$e.FullName]=$true;$m=New-Object IO.MemoryStream;$s=$e.Open();try{$s.CopyTo($m);$b=$m.ToArray()}finally{$s.Dispose();$m.Dispose()};$pin=$v.program_pins.($e.FullName);Need ($b.Length -eq $pin.bytes -and (Hash $b) -ceq $pin.sha256) 'PROGRAM_PIN';$dest=Join-Path $Root $e.FullName;$w=[IO.File]::Open($dest,'CreateNew','Write','None');try{$w.Write($b,0,$b.Length);$w.Flush($true)}finally{$w.Dispose()}}
 }finally{$Zip.Dispose()}
 Protected $Root
 & $Python -I -B -S (Join-Path $Root 'windows_io.py') --execute
 exit $LASTEXITCODE
}catch{Write-Output ('HELD '+$_.Exception.GetType().Name);exit 2}
