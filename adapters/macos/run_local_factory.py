"""Explicit adoption tool for one local ARM64 factory, never an installer daemon.

Default prints a reviewable plan. --execute seeds exclusive named volumes from
an exact source/input inventory, then starts the original loop with no network,
private key, host mount, package signing, upload or new scheduler.
"""
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import re
import subprocess

MAX_FILES = 20000
MAX_RUNTIME_BYTES = 256 * 1024**2
MAX_DATA_BYTES = 4 * 1024**3
FORBIDDEN = {".git", ".ssh", ".aws", ".config", "keys", "private_keys", "tokens", "node_modules", ".venv"}


def raw_json(path, maximum=2 * 1024**2):
    path = Path(path)
    if path.is_symlink() or not path.is_file() or not 0 < path.stat().st_size <= maximum:
        raise ValueError("mini_manifest_bound")
    def pairs(rows):
        value = {}
        for key, item in rows:
            if key in value:
                raise ValueError("mini_duplicate_manifest_field")
            value[key] = item
        return value
    return json.loads(path.read_bytes(), object_pairs_hook=pairs,
                      parse_constant=lambda _: (_ for _ in ()).throw(ValueError("mini_nonfinite_json")))


def inventory(root, maximum):
    root = Path(root)
    if root.resolve(strict=True) != root or not root.is_dir():
        raise ValueError("mini_physical_input_directory")
    result, total = {}, 0
    for path in sorted(root.rglob("*")):
        relative = path.relative_to(root).as_posix()
        if (path.is_symlink() or any(part.lower() in FORBIDDEN for part in path.relative_to(root).parts)
                or path.suffix.lower() in {".pem", ".key", ".p12", ".pfx"}
                or path.name.startswith(".env")):
            raise ValueError("mini_forbidden_input")
        if path.is_dir():
            continue
        stat = path.stat()
        if not path.is_file() or stat.st_nlink != 1:
            raise ValueError("mini_input_not_regular")
        total += stat.st_size
        if len(result) >= MAX_FILES or total > maximum:
            raise ValueError("mini_inventory_bound")
        result[relative] = {"bytes": stat.st_size, "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}
    return result


def prepare(node, public_egress_network=None):
    if node["schema_version"] != 2:
        raise ValueError("mini_schema2_required")
    root, data = Path(node["root"]), Path(node["data_dir"])
    source_path = root/"NODE_SOURCE_MANIFEST.json"
    source = raw_json(source_path)
    source_hash = hashlib.sha256(source_path.read_bytes()).hexdigest()
    if source_hash != node["source_manifest_sha256"] or source.get("source_commit") != node["source_commit"]:
        raise ValueError("mini_source_release_binding")
    inputs = raw_json(root/"NODE_INPUT_MANIFEST.json")
    if set(inputs) != {"schema_version", "files", "historical_dedup"} or inputs["schema_version"] != 1:
        raise ValueError("mini_input_manifest_schema")
    if inputs["historical_dedup"] not in {"UNKNOWN", "VERIFIED"}:
        raise ValueError("mini_history_dedup_state")
    observed = inventory(root, MAX_RUNTIME_BYTES)
    expected = dict(source["files"])
    if set(expected) & set(inputs["files"]):
        raise ValueError("mini_input_overwrites_source")
    expected.update(inputs["files"])
    for name in ("NODE_SOURCE_MANIFEST.json", "NODE_INPUT_MANIFEST.json"):
        expected[name] = observed.get(name)
    if observed != expected:
        raise ValueError("mini_exact_runtime_inventory")
    # Frozen research configurations may contain public exchange/cache settings,
    # never account credentials. Parse JSON structurally, not by dumping values.
    def check(value):
        if isinstance(value, dict):
            for key, item in value.items():
                if key.lower() in {"key", "secret", "password", "token", "apikey", "api_key", "api_secret"} and item:
                    raise ValueError("mini_account_credential_forbidden")
                check(item)
        elif isinstance(value, list):
            for item in value:
                check(item)
    for name in inputs["files"]:
        if name.endswith(".json"):
            check(raw_json(root/name, MAX_RUNTIME_BYTES))
    data_rows = inventory(data, MAX_DATA_BYTES)
    data_manifest = raw_json(root/"freeze/mini_data_manifest.json")
    if data_manifest != {"schema_version": 1, "files": data_rows}:
        raise ValueError("mini_frozen_public_data_inventory")
    public = None
    if public_egress_network is not None:
        if not re.fullmatch(r"qf-mini-public-[a-z0-9-]{1,80}", public_egress_network):
            raise ValueError("mini_internal_public_network_name")
        public = raw_json(root/"freeze/public_egress.json")
        endpoint = "http://qf-public-egress:8080/https://fapi.binance.com/fapi/v1"
        if (set(public) != {"schema_version", "plan_id", "metadata_sha256", "proxy_source_sha256", "endpoint"}
                or type(public["schema_version"]) is not int or public["schema_version"] != 1
                or public["endpoint"] != endpoint
                or any(not isinstance(public[k], str) or not re.fullmatch(r"[0-9a-f]{64}", public[k]) for k in
                       ("plan_id", "metadata_sha256", "proxy_source_sha256"))):
            raise ValueError("mini_public_egress_freeze")
        config = raw_json(root/"config/qfthin_bt.json")
        ccxt = config.get("exchange", {}).get("ccxt_config", {})
        if (ccxt.get("urls", {}).get("api", {}).get("fapiPublic") != endpoint
                or ccxt.get("options", {}).get("fetchMarkets", {}).get("types") != ["linear"]
                or any(ccxt.get(k) for k in ("proxyUrl", "httpProxy", "httpsProxy", "socksProxy", "proxies"))
                or config.get("exchange", {}).get("ccxt_sync_config")
                or config.get("exchange", {}).get("ccxt_async_config")):
            raise ValueError("mini_public_official_endpoint_binding")
        if (hashlib.sha256((data/"public_metadata/exchangeInfo.json").read_bytes()).hexdigest() != public["metadata_sha256"]
                or hashlib.sha256((root/"producer/public_market_proxy_v1.py").read_bytes()).hexdigest() != public["proxy_source_sha256"]):
            raise ValueError("mini_public_source_metadata_binding")
    # Docker's stable name is the per-node adoption CAS across source revisions.
    # A different source may not silently create a second original parent.
    name = "qf-mini-" + node["node_id"]
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{1,120}", name):
        raise ValueError("mini_volume_identity")
    return {"schema_version": 1, "state": "PREPARED_NOT_STARTED", "container": name,
            "runtime_volume": name + "-runtime", "data_volume": name + "-data",
            "source_manifest_sha256": source_hash, "data_manifest_sha256": hashlib.sha256(
                json.dumps(data_manifest, sort_keys=True, separators=(",", ":")).encode()).hexdigest(),
            "host_mounts": [], "network": public_egress_network or "none", "producer_id": "research-01",
            "public_egress": public,
            "historical_dedup": inputs["historical_dedup"], "signed": False, "upload": False,
            "input_manifest_sha256": hashlib.sha256((root/"NODE_INPUT_MANIFEST.json").read_bytes()).hexdigest(),
            "cpu_limit": min(4, node["runtime"]["total_threads"]),
            "required_next_interface": "HOST_RESTRICTED_EXISTING_RESULT_PACKAGE_SUMMARY_IO_NOT_IMPLEMENTED"}


def validate_existing(node, plan, current, image_id):
    """An existing name or label alone does not prove a safe recovery target."""
    config,host=current.get('Config',{}),current.get('HostConfig',{})
    expected_cmd=['-B','/qf/runtime/producer/loop.py','--root','/qf/runtime','--resident']
    expected_mounts={('volume',plan['runtime_volume'],'/qf/runtime',True),
                     ('volume',plan['data_volume'],'/qf/data',False)}
    mounts={(m.get('Type'),m.get('Name'),m.get('Destination'),m.get('RW')) for m in current.get('Mounts',[])}
    env=dict(value.split('=',1) for value in config.get('Env',[]) if '=' in value)
    qf={'QF_THIN_ROOT':'/qf/runtime','QF_THIN_DATA_DIR':'/qf/data','QF_THIN_PYTHON':'/usr/local/bin/python',
        'QF_LOCAL_RESEARCH_ONLY':'1','QF_RESEARCH_CONCURRENCY':'1','QF_TOTAL_RESEARCH_THREADS':str(node['runtime']['total_threads']),
        'QF_HISTORY_DEDUP':plan['historical_dedup']}
    if plan['network']!='none':qf['QF_PUBLIC_METADATA_SHA256']=plan['public_egress']['metadata_sha256']
    if (current.get('Image')!=image_id or config.get('Labels',{}).get('qf.source_manifest')!=plan['source_manifest_sha256']
            or config.get('User')!='1000:1000' or config.get('Entrypoint')!=['python'] or config.get('Cmd')!=expected_cmd
            or mounts!=expected_mounts or len(current.get('Mounts',[]))!=2
            or host.get('NetworkMode')!=plan['network'] or host.get('ReadonlyRootfs') is not True
            or host.get('Privileged') is not False or host.get('PortBindings')
            or host.get('NanoCpus')!=plan['cpu_limit']*1_000_000_000 or host.get('Memory')!=node['runtime']['memory_bytes']
            or host.get('PidsLimit')!=256 or set(host.get('CapDrop',[]))!={'ALL'} or host.get('CapAdd')
            or host.get('RestartPolicy')!={'Name':'no','MaximumRetryCount':0}
            or host.get('SecurityOpt') not in (['no-new-privileges'],['no-new-privileges:true'])
            or {k:v for k,v in env.items() if k.startswith('QF_')}!=qf
            or any(env.get(k) for k in ('HTTP_PROXY','HTTPS_PROXY','ALL_PROXY','NO_PROXY','http_proxy','https_proxy','all_proxy','no_proxy'))
            or any(re.search(r'(^|_)(api_?key|secret|token|password)(_|$)',k,re.I) for k in env)):
        raise ValueError('mini_existing_container_identity')


def execute(node, plan, *, resume_existing=False):
    """Create once; never overwrite or reset an existing runtime/data volume."""
    prefix = ["docker", "--context", node["runtime"]["docker_context"]]
    def run(*args, check=True):
        return subprocess.run(prefix + list(args), capture_output=True, text=True, check=check, timeout=120)
    image = node["runtime"]["image"]
    metadata = json.loads(run("image", "inspect", image).stdout)[0]
    if metadata.get("Architecture") != "arm64" or metadata.get("Os") != "linux":
        raise ValueError("mini_installed_image_not_linux_arm64")
    info = json.loads(run("info", "--format", "{{json .}}").stdout)
    if info.get("Architecture") not in {"aarch64", "arm64"} or info.get("NCPU") != 14 or info.get("MemTotal", 0) < 39 * 1024**3:
        raise ValueError("mini_existing_vm_shape")
    if plan["network"] != "none":
        network = json.loads(run("network", "inspect", plan["network"]).stdout)[0]
        if not network.get("Internal") or network.get("Driver") != "bridge":
            raise ValueError("mini_public_network_must_be_internal")
        # A finite public-only probe verifies that the proxy cache is the exact
        # original frozen alongside the data, before the factory is created.
        check = "import os;[os.environ.pop(k,None) for k in ('HTTP_PROXY','HTTPS_PROXY','ALL_PROXY','NO_PROXY','http_proxy','https_proxy','all_proxy','no_proxy')];import urllib.request,hashlib;u='http://qf-public-egress:8080/https://fapi.binance.com/fapi/v1/exchangeInfo';r=urllib.request.urlopen(u,timeout=65);b=r.read(8000001);assert len(b)<=8000000 and hashlib.sha256(b).hexdigest()==" + repr(plan["public_egress"]["metadata_sha256"]) + ";print('FROZEN_PUBLIC_METADATA_VERIFIED')"
        verified = run("run", "--rm", "--pull", "never", "--network", plan["network"], "--read-only",
                       "--cap-drop", "ALL", "--security-opt", "no-new-privileges", "--entrypoint", "python", image, "-B", "-c", check)
        if "FROZEN_PUBLIC_METADATA_VERIFIED" not in verified.stdout:
            raise ValueError("mini_public_cache_unverified")
    existing = run("container", "inspect", plan["container"], check=False)
    if existing.returncode == 0:
        current = json.loads(existing.stdout)[0]
        validate_existing(node,plan,current,metadata['Id'])
        if current['State']['Running']:
            return {**plan,'state':'EXISTING_RUNNING'}
        if not resume_existing:
            return {**plan,'state':'EXISTING_EXITED_REQUIRES_RECOVERY_START','exit_code':current['State'].get('ExitCode')}
        if current['State'].get('Status')!='exited' or current['State'].get('Pid')!=0 or current['State'].get('Dead'):
            raise ValueError('mini_existing_exit_unknown_no_restart')
        verify_source="import pathlib,json,hashlib; r=pathlib.Path('/qf/runtime'); p=r/'NODE_SOURCE_MANIFEST.json'; assert hashlib.sha256(p.read_bytes()).hexdigest()=="+repr(plan['source_manifest_sha256'])+"; m=json.loads(p.read_bytes()); assert all(not (r/n).is_symlink() and (r/n).stat().st_size==v['bytes'] and hashlib.sha256((r/n).read_bytes()).hexdigest()==v['sha256'] for n,v in m['files'].items()); print('EXISTING_FROZEN_SOURCE_VERIFIED')"
        checked=run('run','--rm','--pull','never','--network','none','--read-only','--cap-drop','ALL',
            '--security-opt','no-new-privileges','--user','1000:1000','--cpus','1','--memory','256m','--pids-limit','32',
            '--mount','type=volume,src='+plan['runtime_volume']+',dst=/qf/runtime,readonly',
            '--entrypoint','python',image,'-I','-B','-c',verify_source)
        if 'EXISTING_FROZEN_SOURCE_VERIFIED' not in checked.stdout:
            raise ValueError('mini_existing_source_unverified')
        run('start',plan['container'])
        return {**plan,'state':'EXISTING_STARTED_ORIGINAL_LOOP_RECONCILES','business_recovery_verified':False}
    older=run('ps','-a','--filter','name=^'+plan['container']+'-','--format','{{.Names}}')
    if older.stdout.strip():
        raise ValueError('mini_other_release_or_seed_requires_reconciliation')
    for kind in ("runtime", "data"):
        volume = plan[kind + "_volume"]
        if run("volume", "inspect", volume, check=False).returncode == 0:
            raise ValueError("mini_orphan_volume_requires_reconciliation_no_overwrite")
        run("volume", "create", "--label", "qf.node=" + node["node_id"],
            "--label", "qf.source_manifest=" + plan["source_manifest_sha256"], volume)
    # A finite seed container owns only these two fresh named volumes. No host
    # filesystem or Docker socket is mounted. Copy is followed by in-volume
    # inventory verification before any research entry point can execute.
    seed = plan["container"] + "-seed"
    verify = """import os,json,hashlib,pathlib
r=pathlib.Path('/qf/runtime'); d=pathlib.Path('/qf/data')
assert hashlib.sha256((r/'NODE_SOURCE_MANIFEST.json').read_bytes()).hexdigest()==os.environ['QF_EXPECTED_SOURCE'],'source_manifest_copy_changed'
assert hashlib.sha256((r/'NODE_INPUT_MANIFEST.json').read_bytes()).hexdigest()==os.environ['QF_EXPECTED_INPUT'],'input_manifest_copy_changed'
source=json.loads((r/'NODE_SOURCE_MANIFEST.json').read_bytes()); inputs=json.loads((r/'NODE_INPUT_MANIFEST.json').read_bytes())
expected=dict(source['files']);expected.update(inputs['files'])
assert {p.relative_to(r).as_posix() for p in r.rglob('*') if p.is_file()}==set(expected)|{'NODE_SOURCE_MANIFEST.json','NODE_INPUT_MANIFEST.json'},'runtime_extra_file'
assert not any(p.is_symlink() for p in r.rglob('*')),'runtime_symlink'
for n,row in expected.items():
 p=r/n
 assert p.is_file() and not p.is_symlink() and p.stat().st_size==row['bytes'] and hashlib.sha256(p.read_bytes()).hexdigest()==row['sha256'],'runtime_copy_changed'
data=json.loads((r/'freeze/mini_data_manifest.json').read_bytes())['files']
assert {p.relative_to(d).as_posix() for p in d.rglob('*') if p.is_file()}==set(data),'data_extra_file'
assert not any(p.is_symlink() for p in d.rglob('*')),'data_symlink'
for n,row in data.items():
 p=d/n
 assert p.is_file() and not p.is_symlink() and p.stat().st_size==row['bytes'] and hashlib.sha256(p.read_bytes()).hexdigest()==row['sha256'],'data_copy_changed'
for base in (r,d):
 os.chown(base,1000,1000)
 for p in base.rglob('*'): os.chown(p,1000,1000)
print('EXACT_VOLUME_COPY_VERIFIED')
"""
    common = ["--pull", "never", "--network", "none", "--read-only", "--cap-drop", "ALL",
              "--security-opt", "no-new-privileges", "--tmpfs", "/tmp:rw,nosuid,noexec,size=256m"]
    run("create", "--name", seed, *common, "--user", "0", "--cap-add", "CHOWN",
        "--env", "QF_EXPECTED_SOURCE=" + plan["source_manifest_sha256"],
        "--env", "QF_EXPECTED_INPUT=" + plan["input_manifest_sha256"],
        "--mount", "type=volume,src=" + plan["runtime_volume"] + ",dst=/qf/runtime",
        "--mount", "type=volume,src=" + plan["data_volume"] + ",dst=/qf/data",
        "--entrypoint", "python", image, "-c", verify)
    run("cp", node["root"] + "/.", seed + ":/qf/runtime")
    run("cp", node["data_dir"] + "/.", seed + ":/qf/data")
    result = run("start", "-a", seed)
    if "EXACT_VOLUME_COPY_VERIFIED" not in result.stdout:
        raise ValueError("mini_volume_copy_unverified")
    run("rm", seed)
    env = {"QF_THIN_ROOT": "/qf/runtime", "QF_THIN_DATA_DIR": "/qf/data",
           "QF_THIN_PYTHON": "/usr/local/bin/python", "QF_LOCAL_RESEARCH_ONLY": "1",
           "QF_RESEARCH_CONCURRENCY": "1", "QF_TOTAL_RESEARCH_THREADS": str(node["runtime"]["total_threads"]),
           "QF_HISTORY_DEDUP": plan["historical_dedup"], "PYTHONDONTWRITEBYTECODE": "1"}
    if plan["network"] != "none":
        env["QF_PUBLIC_METADATA_SHA256"] = plan["public_egress"]["metadata_sha256"]
    for proxy_key in ("HTTP_PROXY","HTTPS_PROXY","ALL_PROXY","NO_PROXY","http_proxy","https_proxy","all_proxy","no_proxy"):
        env[proxy_key] = ""
    arguments = []
    for key, value in env.items():
        arguments += ["--env", key + "=" + value]
    factory_common = list(common)
    factory_common[factory_common.index("--network") + 1] = plan["network"]
    run("create", "--name", plan["container"], *factory_common, "--user", "1000:1000",
        "--label", "qf.source_manifest=" + plan["source_manifest_sha256"],
        "--cpus", str(plan['cpu_limit']), "--memory", str(node["runtime"]["memory_bytes"]), "--pids-limit", "256",
        "--mount", "type=volume,src=" + plan["runtime_volume"] + ",dst=/qf/runtime",
        "--mount", "type=volume,src=" + plan["data_volume"] + ",dst=/qf/data,readonly",
        *arguments, "--entrypoint", "python", image, "-B", "/qf/runtime/producer/loop.py",
        "--root", "/qf/runtime", "--resident")
    run("start", plan["container"])
    return {**plan, "state": "LOCAL_FACTORY_STARTED_NOT_BUSINESS_ACCEPTED"}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--node-config", required=True)
    parser.add_argument("--execute", action="store_true")
    parser.add_argument('--resume-existing',action='store_true',help='resume only the same validated stopped container; no recreate/reset')
    parser.add_argument("--public-egress-network", help="explicit reviewed internal public GET scope; default has no network")
    args = parser.parse_args()
    if args.resume_existing and not args.execute:
        raise ValueError('mini_resume_requires_explicit_execute')
    root = Path(__file__).resolve().parents[2]
    spec = importlib.util.spec_from_file_location("qf_node_runtime", root/"producer/node_runtime_v1.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    node = module.load_node(args.node_config, require_paths=True)
    plan = prepare(node, args.public_egress_network)
    print(json.dumps(execute(node, plan,resume_existing=args.resume_existing) if args.execute else plan, sort_keys=True))


if __name__ == "__main__":
    main()
