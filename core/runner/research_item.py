"""qf_thin research item driver (local research self-loop).

One item = one frozen (param, stage, timerange) evaluation:
  * main backtest (declared fee)
  * 2x cost backtest (fee doubled)
  * walk-forward folds (2 folds, chronological split of the item range)
  * lookahead-analysis and recursive-analysis (best effort, UNKNOWN on failure)

Only writes inside the configured node root. Data stays in the frozen datadir.
"""
import argparse
import hashlib
import json
import math
import os
import re
import shutil
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "producer"))
import supply_core as S
import subprocess
import time
import zipfile
from datetime import datetime, timedelta, timezone

ROOT = os.environ.get("QF_THIN_ROOT", str(Path(__file__).resolve().parents[1]))
PY = os.environ.get("QF_THIN_PYTHON", sys.executable)
BASE_CFG = os.path.join(ROOT, "config", "qfthin_bt.json")
CFG_2X = os.path.join(ROOT, "config", "qfthin_bt_2x.json")
DATA_DIR = os.environ.get("QF_THIN_DATA_DIR", os.path.join(ROOT, "data"))

try:
    import psutil  # type: ignore
    HAVE_PSUTIL = True
except Exception:  # noqa: BLE001
    HAVE_PSUTIL = False

NUM = re.compile(r"-?\d+(?:\.\d+)?")
HISTORICAL_JOB = None


def utcnow():
    return datetime.now(timezone.utc).isoformat()


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def make_2x_config():
    with open(BASE_CFG, encoding="utf-8") as fh:
        cfg = json.load(fh)
    base_fee = cfg.get("fee", 0.0005)
    cfg["fee"] = round(base_fee * 2, 6)
    with open(CFG_2X, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(cfg, fh, indent=2)
    return cfg["fee"], base_fee


def parse_metrics(stdout):
    """Parse the freqtrade SUMMARY METRICS table into a dict."""
    out = {}
    for line in stdout.splitlines():
        if not line.startswith("|"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) != 2:
            continue
        key, val = cells
        if not key or key.startswith("-"):
            continue
        m = NUM.search(val.replace(",", ""))
        if key in (
            "Absolute profit", "Total profit %", "CAGR %", "Sharpe (closed trades)",
            "Sortino (closed trades)", "Calmar (closed trades)", "SQN", "Profit factor",
            "Expectancy (Ratio)", "Market change", "Total trade volume",
            "Avg. stake amount", "Absolute drawdown", "Max % of account underwater",
            "Starting balance", "Final balance",
        ):
            out[key] = float(m.group(0)) if m else val
        elif key in ("Total/Daily Avg Trades",):
            out["trades"] = int(val.split("/")[0].strip())
        elif key in ("Backtesting from", "Backtesting to", "Trading Mode"):
            out[key] = val
    return out


def _analysis_import_bootstrap(source_root, package_sha256, reason):
    package = source_root / 'producer/__init__.py'
    if (not source_root.is_absolute() or source_root.resolve() != source_root
            or package.resolve() != package or not package.is_file()
            or sha256_file(package) != package_sha256):
        raise ValueError(reason)
    return (
        'import sys,hashlib;from pathlib import Path;'
        'p=Path(' + repr(str(package)) + ');'
        '(p.resolve()==p and hashlib.sha256(p.read_bytes()).hexdigest()==' + repr(package_sha256) +
        ') or (_ for _ in ()).throw(ValueError(' + repr(reason) + '));'
        'sys.path.insert(0,' + repr(str(source_root)) + ');import producer,types,json;'
        '(producer.__file__==str(p)) or (_ for _ in ()).throw(ValueError(' + repr(reason) + '));'
    )


def observation_command(args, item_dir, binding):
    """Source-pinned observer inside this same child, not another job lifecycle."""
    funding = binding.get('research_funding_clock')
    pin = binding.get('backtest_observation')
    f8_recursive=binding.get('f8_recursive_adapter');f8_analysis=binding.get('f8_analysis_adapter')
    if f8_recursive is not None and f8_analysis is not None:raise ValueError('f8_child_runner_contract')
    f8=f8_recursive if f8_recursive is not None else f8_analysis;f8_setup=''
    generic=binding.get('generic_analysis_adapter')
    if generic is not None:
        contract=generic.get('contract') if type(generic)is dict else None
        activity_keys={'activity_path','activity_sha256','original_futures_dir'}
        activity=type(contract)is dict and bool(activity_keys & set(contract))
        names=('expression_snapshot_v1','backtest_observation','expression_generic_analysis_child_v1')
        if activity:names=('expression_snapshot_v1','backtest_observation','expression_inputs_v1',
                           'expression_generic_activity_v1','expression_generic_analysis_child_v1')
        v4=type(contract)is dict and 'v4_startup' in contract
        forward=type(contract)is dict and 'forward' in contract
        if v4:names=names[:-1]+('expression_startup_identity_research_v1',names[-1])
        if forward:names=names[:-1]+('expression_renderer_research_v1',names[-1])
        if (f8 is not None or pin is not None or funding is None or type(generic) is not dict
                or set(generic) not in ({'modules','contract'},{'modules','contract','package_sha256'})
                or forward and not v4 or v4 and 'package_sha256' in generic or type(generic['modules']) is not list
                or len(generic['modules'])!=len(names) or type(contract) is not dict
                or (activity and not activity_keys<=set(contract))
                or args[:2]!=['-m','freqtrade'] or len(args)<3
                or args[2] not in ('lookahead-analysis','recursive-analysis')):
            raise ValueError('generic_child_runner_contract')
        generic_clock=contract.get('clock_ms')
        expected_tag=('generic_recursive_'+str(generic_clock) if generic_clock is not None else
                      'lookahead' if args[2]=='lookahead-analysis' else 'recursive')
        if (contract.get('candidate_hash')!=binding.get('candidate_hash')
                or contract.get('attempt_id')!=binding.get('attempt_id') or contract.get('mode')!=args[2]
                or binding.get('stage_tag')!=expected_tag
                or any(args.count(flag)!=1 for flag in ('--timerange','--datadir','--strategy-path','--strategy'))
                or args[args.index('--datadir')+1]!=contract.get('data_root')
                or args[args.index('--timerange')+1]!=contract.get('timerange')):
            raise ValueError('generic_child_runner_contract')
        if v4:
            proposal=contract.get('v4_startup');requested=proposal.get('requested') if type(proposal)is dict else None
            if (type(requested) not in (list,tuple) or len(requested)!=4 or any(type(x)is not int or x<=0 for x in requested)
                    or type(contract.get('receipt_path'))is not str or type(contract.get('receipt_sha256'))is not str):
                raise ValueError('generic_child_runner_contract')
            startup_args=[str(x) for x in requested]
        else:startup_args=['25','30','40']
        package_sha256=contract.get('package_sha256') if v4 else generic.get('package_sha256')
        bound_package=v4 or 'package_sha256' in generic
        import_error='generic_v4_import_root_changed' if v4 else 'generic_child_import_root_changed'
        source_root=Path(item_dir).parent.parent
        if v4 and contract.get('source_root')!=str(source_root):
            raise ValueError(import_error)
        if v4 and args[2]=='recursive-analysis' and (args.count('--startup-candle')!=1
                or args[args.index('--startup-candle')+1:]!=startup_args):
            raise ValueError('generic_child_runner_contract')
        if generic_clock is not None and (type(generic_clock)is not int or generic_clock%3600000
                or args[2]!='recursive-analysis' or args.count('--startup-candle')!=1
                or args[args.index('--startup-candle')+1:]!=startup_args
                or contract['timerange']!=str(generic_clock//1000-24*3600)+'-'+str(generic_clock//1000+3600)):
            raise ValueError('generic_child_runner_contract')
        strategy=Path(contract.get('strategy_path',''));name=args[args.index('--strategy')+1]
        pattern='QFForward[0-9a-f]{16}' if forward else 'QFThinNR[0-9a-f]{16}'
        filename=name.lower()+'.py' if forward else 'qfthin_'+name[len('QFThin'):].lower()+'.py'
        if (not re.fullmatch(pattern,name)
                or strategy.parent!=Path(item_dir)/'execution'/'strategies'
                or str(strategy.parent)!=args[args.index('--strategy-path')+1]
                or strategy.name!=filename):
            raise ValueError('generic_child_runner_strategy')
        if forward:
            proof=contract['forward']
            identifiers={'analysis_plan_id','finite_source_sha256','terminal_target_sha256'}
            ancestor=Path(item_dir)/'execution'/'finite-strategy.py'
            if (type(proof) is not dict or set(proof)!=identifiers|{'finite_source_path','strategy_class'}
                    or any(type(proof[key]) is not str or not re.fullmatch('[0-9a-f]{64}',proof[key])
                           for key in identifiers)
                    or proof['strategy_class']!=name or proof['finite_source_path']!=str(ancestor)
                    or ancestor.is_symlink() or ancestor.resolve()!=ancestor or not ancestor.is_file()
                    or sha256_file(ancestor)!=proof['finite_source_sha256']):
                raise ValueError('generic_child_runner_forward_binding')
        if bound_package:
            pieces=[_analysis_import_bootstrap(source_root,package_sha256,import_error)]
        else:pieces=['import producer,sys,types,hashlib,json;']
        for name,entry in zip(names,generic['modules']):
            if type(entry) is not dict or set(entry)!={'path','bytes','sha256'}:raise ValueError('generic_child_runner_source')
            path=Path(entry['path'])
            if (not path.is_absolute() or path.resolve()!=path or path.is_symlink() or not path.is_file()
                    or (bound_package and not v4 and path.parent!=source_root/'producer')
                    or path.name!=name+'.py' or path.stat().st_size!=entry['bytes'] or sha256_file(path)!=entry['sha256']):
                raise ValueError('generic_child_runner_source')
            qualified='producer.'+name
            pieces.append('p='+repr(str(path))+';b=open(p,"rb").read();'
                '(len(b)=='+repr(entry['bytes'])+' and hashlib.sha256(b).hexdigest()=='+repr(entry['sha256'])+') or '
                '(_ for _ in ()).throw(ValueError("generic_child_runner_source"));'
                'm=types.ModuleType('+repr(qualified)+');m.__file__=p;'
                'exec(compile(b,p,"exec"),m.__dict__);sys.modules[m.__name__]=m;setattr(producer,'+repr(name)+',m);')
        pieces.append('attach_funding=m.install(json.loads('+repr(S.canonical(contract).decode())+'));')
        f8_setup=''.join(pieces)
    if f8 is not None:
        names=('expression_inputs_v1','expression_snapshot_v1','expression_b_structural_v1',
               'expression_f8_recursive_proof_v1',
               'expression_f8_recursive_child_v1' if f8_recursive is not None else 'expression_f8_analysis_child_v1')
        if (type(f8) is not dict or set(f8)!={'modules','contract'} or funding is None
                or args[:2]!=['-m','freqtrade'] or len(args)<3
                or args[2] not in (('recursive-analysis',) if f8_recursive is not None else ('lookahead-analysis','recursive-analysis'))
                or pin is not None
                or type(f8['modules']) is not list or len(f8['modules'])!=len(names)
                or type(f8['contract']) is not dict
                or f8['contract'].get('candidate_hash')!=binding.get('candidate_hash')
                or f8['contract'].get('attempt_id')!=binding.get('attempt_id')
                or (f8_recursive is not None and binding.get('stage_tag')!='f8_recursive_'+str(f8['contract'].get('clock_ms')))
                or (f8_analysis is not None and (f8['contract'].get('mode')!=args[2]
                    or binding.get('stage_tag')!=('lookahead' if args[2]=='lookahead-analysis' else 'recursive')))):
            raise ValueError('f8_child_runner_contract')
        contract=f8['contract'];clock=contract.get('clock_ms')
        if (args.count('--timerange')!=1 or args.count('--datadir')!=1
                or args.count('--strategy-path')!=1 or args.count('--strategy')!=1
                or args[args.index('--datadir')+1]!=contract.get('data_root')
                or (f8_analysis is not None and args[args.index('--timerange')+1]!=contract.get('timerange'))):
            raise ValueError('f8_child_runner_arguments')
        if f8_recursive is not None and (type(clock) is not int or clock%3600000 or clock<200*3600000
                or args.count('--startup-candle')!=1
                or args[args.index('--timerange')+1]!=str(clock//1000-200*3600)+'-'+str(clock//1000+3600)
                or args[args.index('--startup-candle')+1:]!=['192','199','256','288','312']):
            raise ValueError('f8_child_runner_arguments')
        name=args[args.index('--strategy')+1]
        strategy=Path(contract.get('strategy_path',''))
        if (not re.fullmatch('QFThinNR[0-9a-f]{16}',name)
                or strategy.parent!=Path(item_dir)/'execution'/'strategies'
                or str(strategy.parent)!=args[args.index('--strategy-path')+1]
                or strategy.name!='qfthin_'+name[len('QFThin'):].lower()+'.py'):
            raise ValueError('f8_child_runner_strategy')
        source_root=Path(item_dir).parent.parent
        manifest_sha256=os.environ.get('QF_NODE_SOURCE_MANIFEST_SHA256')
        bound_package=manifest_sha256 is not None or os.environ.get('QF_LOCAL_RESEARCH_ONLY')=='1'
        if bound_package:
            manifest=source_root/'NODE_SOURCE_MANIFEST.json'
            reason='f8_child_import_root_changed'
            if (not manifest.is_absolute() or manifest.resolve()!=manifest or not manifest.is_file()
                    or not re.fullmatch(r'[0-9a-f]{64}',manifest_sha256 or '')):
                raise ValueError(reason)
            with manifest.open('rb') as source:
                raw=source.read(524289)
            if len(raw)>524288 or hashlib.sha256(raw).hexdigest()!=manifest_sha256:
                raise ValueError(reason)
            try:
                package_sha256=json.loads(raw)['files']['producer/__init__.py']['sha256']
            except (ValueError,KeyError,TypeError) as error:
                raise ValueError(reason) from error
            pieces=[_analysis_import_bootstrap(source_root,package_sha256,reason)]
        else:
            pieces=['import producer,sys,types,hashlib,json;']
        for name,entry in zip(names,f8['modules']):
            if (type(entry) is not dict or set(entry)!={'path','bytes','sha256'}
                    or type(entry.get('path')) is not str or type(entry.get('bytes')) is not int
                    or not isinstance(entry.get('sha256'),str)):
                raise ValueError('f8_child_runner_source')
            path=Path(entry['path'])
            if (not path.is_absolute() or path.resolve()!=path or path.is_symlink() or not path.is_file()
                    or (bound_package and path.parent!=source_root/'producer')
                    or path.name!=name+'.py' or path.stat().st_size!=entry['bytes']
                    or sha256_file(path)!=entry['sha256']):
                raise ValueError('f8_child_runner_source')
            qualified='producer.'+name
            pieces.append('p='+repr(str(path))+';b=open(p,"rb").read();'
                '(len(b)=='+repr(entry['bytes'])+' and hashlib.sha256(b).hexdigest()=='+repr(entry['sha256'])+') or '
                '(_ for _ in ()).throw(ValueError("f8_child_runner_source"));'
                'm=types.ModuleType('+repr(qualified)+');m.__file__=p;'
                'exec(compile(b,p,"exec"),m.__dict__);sys.modules[m.__name__]=m;setattr(producer,'+repr(name)+',m);')
        payload=repr(S.canonical(f8['contract']).decode())
        pieces.append('m.install(json.loads('+payload+'));')
        f8_setup=''.join(pieces)
    funding_setup = None
    if funding is not None:
        allowed = ('backtesting', 'lookahead-analysis', 'recursive-analysis')
        if (type(funding) is not dict or set(funding) not in ({'path','bytes','sha256','contract'},
                                                               {'path','bytes','sha256','contract','lineage'})
                or args[:2] != ['-m','freqtrade'] or len(args) < 3 or args[2] not in allowed
                or args[2] == 'backtesting' and (args.count('--cache') != 1
                    or args.index('--cache')+1 >= len(args)
                    or args[args.index('--cache')+1] != 'none')
                or type(funding['contract']) is not dict
                or funding['contract'].get('method') != 'RAW_MS_FUNDING_EXIT_ENTRY_V1'):
            raise ValueError('research_funding_runner_contract')
        module = Path(funding['path'])
        if (not module.is_absolute() or module.resolve() != module or module.is_symlink()
                or module.name != 'research_funding_clock.py' or module.stat().st_size != funding['bytes']
                or sha256_file(module) != funding['sha256']):
            raise ValueError('research_funding_runner_source_changed')
        pairs=funding['contract'].get('pairs',{})
        if type(pairs) is not dict or any(type(value) is not dict for value in pairs.values()):
            raise ValueError('research_funding_runner_contract')
        parent_needed=any('archive_parent' in value for value in pairs.values())
        if parent_needed != ('lineage' in funding):
            raise ValueError('research_funding_runner_lineage_binding')
        lineage_code=''
        if parent_needed:
            lineage_pin=funding['lineage']
            if type(lineage_pin) is not dict or set(lineage_pin)!={'path','bytes','sha256'}:
                raise ValueError('research_funding_runner_lineage_binding')
            helper=Path(lineage_pin['path'])
            if (not helper.is_absolute() or helper.resolve()!=helper or helper.is_symlink()
                    or helper.name!='funding_source_lineage_v1.py' or not helper.is_file()
                    or helper.stat().st_size!=lineage_pin['bytes'] or sha256_file(helper)!=lineage_pin['sha256']):
                raise ValueError('research_funding_runner_lineage_changed')
            lineage_code=('import producer,sys,types,hashlib;'
                'p='+repr(str(helper))+';b=open(p,"rb").read();'
                '(len(b)=='+repr(lineage_pin['bytes'])+' and hashlib.sha256(b).hexdigest()=='+repr(lineage_pin['sha256'])+') or '
                '(_ for _ in ()).throw(ValueError("research_funding_runner_lineage_changed"));'
                'h=types.ModuleType("producer.funding_source_lineage_v1");h.__file__=p;'
                'exec(compile(b,p,"exec"),h.__dict__);'
                'sys.modules[h.__name__]=h;producer.funding_source_lineage_v1=h;')
        code = (lineage_code+'import importlib.util,json;'
            's=importlib.util.spec_from_file_location("_qf_research_funding_clock",'+repr(str(module))+');'
            'm=importlib.util.module_from_spec(s);s.loader.exec_module(m);')
        contract = repr(S.canonical(funding['contract']).decode())
        if generic is not None:
            setup = (f8_setup + code + 'funding_contract=json.loads(' + contract + ');'
                     'attach_funding is None or attach_funding(funding_contract,m.load_events);'
                     'm.run(funding_contract)')
            return ['-c', setup] + args[2:]
        if pin is None:
            return ['-c', f8_setup+code+'m.run(json.loads('+contract+'))'] + args[2:]
        funding_setup = code+'funding_state=m.install(json.loads('+contract+'))\n'
    if pin is None:
        return args
    if (type(pin) is not dict or set(pin) - {'codec','engine'} != {'path','bytes','sha256'}
            or 'codec' in pin and pin['codec'] != 'gzip'
            or 'engine' in pin and pin['engine'] not in ('2026.10','2026.11')
            or args[:3] != ['-m','freqtrade','backtesting']
            or args.count('--cache') != 1 or args[args.index('--cache')+1] != 'none'):
        raise ValueError('backtest_observer_contract')
    module = Path(pin['path'])
    if (not module.is_absolute() or module.resolve() != module or module.is_symlink()
            or module.name != 'backtest_observation.py' or module.stat().st_size != pin['bytes']
            or sha256_file(module) != pin['sha256']):
        raise ValueError('backtest_observer_source_changed')
    name = 'observations.jsonl.gz' if 'codec' in pin else 'observations.jsonl'
    output = Path(item_dir)/'user_data/backtest_results'/name
    code = ('import importlib.util,json;'
        's=importlib.util.spec_from_file_location("_qf_backtest_observation",'+repr(str(module))+');'
        'm=importlib.util.module_from_spec(s);s.loader.exec_module(m);'
        'm.run('+repr(str(output))+',json.loads('+repr(S.canonical(binding).decode())+'))')
    if funding_setup is not None:
        # The observer sees this same SDK wallet with raw settlements applied.
        # Both extensions remain confined to one source-pinned child.
        code = funding_setup + "try:\n    " + code + "\nfinally:\n    funding_state['restore']()"
    return ['-c',code]+args[2:]


class _WarmBacktestChild:
    """Fresh Linux child of a single-threaded, import-only parent."""

    def __init__(self, main, argv, *, stdout, stderr, cwd, env, creationflags):
        self.returncode = None
        sys.stdout.flush()
        sys.stderr.flush()
        self.pid = os.fork()
        if self.pid != 0:
            return
        status = 1
        try:
            os.dup2(stdout.fileno(), 1)
            os.dup2(stderr.fileno(), 2)
            # Match Popen close_fds. In particular, a stage must not keep
            # the outer worker's research lock alive after its owner exits.
            limit = max(map(int, os.listdir("/proc/self/fd"))) + 1
            os.closerange(3, limit)
            os.chdir(cwd)
            os.environ.clear()
            os.environ.update(env)
            sys.argv[:] = argv[2:]
            sys.pycache_prefix = env.get("PYTHONPYCACHEPREFIX")
            main(argv[3:])
            status = 0
        except SystemExit as error:
            status = int(error.code or 0)
        except BaseException:
            import traceback
            traceback.print_exc()
        finally:
            try:
                sys.stdout.flush()
                sys.stderr.flush()
            finally:
                os._exit(status)

    def poll(self):
        if self.returncode is None:
            pid, status = os.waitpid(self.pid, os.WNOHANG)
            if pid:
                self.returncode = os.waitstatus_to_exitcode(status)
        return self.returncode

    def wait(self, timeout=None):
        if self.returncode is None:
            if timeout is None:
                _, status = os.waitpid(self.pid, 0)
                self.returncode = os.waitstatus_to_exitcode(status)
            else:
                deadline = time.monotonic() + timeout
                while self.poll() is None:
                    if time.monotonic() >= deadline:
                        raise subprocess.TimeoutExpired("Freqtrade backtesting", timeout)
                    time.sleep(0.02)
        return self.returncode

    def terminate(self):
        import signal
        if self.poll() is None:
            os.kill(self.pid, signal.SIGTERM)

    def kill(self):
        import signal
        if self.poll() is None:
            os.kill(self.pid, signal.SIGKILL)


def warm_backtest_launcher():
    """Preload imports only when this launch's existing thread budget is one."""
    threads = ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS")
    if (sys.platform != "linux" or os.environ.get("PYTHONDONTWRITEBYTECODE") != "1"
            or any(os.environ.get(key) != "1" for key in threads)):
        return None
    task_dir = "/proc/self/task"
    if len(os.listdir(task_dir)) != 1:
        return None

    from importlib import import_module
    from freqtrade.main import main
    import_module("freqtrade.optimize.backtesting")
    if len(os.listdir(task_dir)) != 1:
        return None

    def launch(argv, **options):
        if len(os.listdir(task_dir)) != 1:
            return subprocess.Popen(argv, **options)
        return _WarmBacktestChild(main, argv, **options)

    return launch


def _cpu_budget_bound(*, logical=None, cgroup_root='/sys/fs/cgroup',
                      cgroup_file='/proc/self/cgroup'):
    """Conservative capacity bound, honoring visible cgroup-v2 ancestors.

    Unknown hierarchy falls back to the old logical-core upper bound. A full
    logical-core period is added for bandwidth scheduling at interval edges.
    """
    logical = max(1, os.cpu_count() or 1) if logical is None else logical
    if type(logical) is not int or logical < 1: raise ValueError('cpu_budget_logical')
    fallback={'cores':float(logical),'edge_seconds':0.0,'source':'UNKNOWN_LOGICAL_CORES'}
    try:
        rows=Path(cgroup_file).read_text().splitlines()
        paths=[r[3:] for r in rows if r.startswith('0::')]
        if len(paths)!=1 or not paths[0].startswith('/') or '..' in Path(paths[0]).parts:
            return fallback
        root=Path(cgroup_root).resolve(strict=True)
        leaf=(root/paths[0].lstrip('/')).resolve(strict=True)
        if not leaf.is_relative_to(root):return fallback
        limits=[];node=leaf
        while True:
            parts=(node/'cpu.max').read_text().split()
            if len(parts)!=2: return fallback
            quota,period=parts;period=int(period)
            if period<=0:return fallback
            if quota!='max':
                quota=int(quota)
                if quota<=0:return fallback
                burst_path=node/'cpu.max.burst'
                burst=int(burst_path.read_text().strip()) if burst_path.exists() else 0
                if burst<0:return fallback
                limits.append((quota/period, logical*period/1_000_000 + burst/1_000_000))
            if node==root:break
            node=node.parent
        if not limits:return {'cores':float(logical),'edge_seconds':0.0,'source':'CGROUP_V2_UNLIMITED'}
        cores=min(float(logical),*(x[0] for x in limits))
        # Any one ancestor bounds consumption; select its own edge allowance.
        candidates=[x for x in limits if x[0]==cores]
        edge=min(x[1] for x in candidates) if candidates else 0.0
        return {'cores':cores,'edge_seconds':edge,'source':'CGROUP_V2_QUOTA'}
    except (OSError,ValueError,OverflowError):return fallback


def _fine_auxiliary_allowed(binding,args,tag,limits,configured):
    generic=(re.fullmatch(r'generic_recursive_[0-9]{13}',tag) is not None
             and type(binding.get('generic_analysis_adapter')) is dict
             and len(args)>2 and args[2]=='recursive-analysis')
    return (binding.get('fine_analysis_execution') is True and configured
        and args[:2]==['-m','freqtrade'] and len(args)>2
        and args[2] in ('lookahead-analysis','recursive-analysis') and binding.get('stage_tag')==tag
        and (tag in ('lookahead','recursive') or re.fullmatch(r'f8_recursive_[0-9]{13}',tag) is not None or generic)
        and limits=={'wall_seconds':None,'cpu_seconds':None})


def run_freqtrade(args, tag, item_dir, *, auxiliary_limits=None, on_running=None, backtest_launcher=None):
    """Checkpoint each exact invocation; uncertain spawn state is never blindly rerun."""
    path = Path(item_dir) / (tag + ".execution.json")
    invocation = {"argv": args, "python": PY, "input_binding": INPUT_BINDING}
    child_args = observation_command(args, item_dir, INPUT_BINDING)
    if backtest_launcher is not None and (args[:3] != ["-m", "freqtrade", "backtesting"]
            or child_args != args or args.count("--cache") != 1
            or args[args.index("--cache")+1:args.index("--cache")+2] != ["none"]
            or HISTORICAL_JOB or auxiliary_limits is not None):
        raise ValueError("warm_backtest_requires_plain_invocation")
    native_h9 = INPUT_BINDING.get('native_h9_profile') == 'R55_NATIVE_H9_ETH_TEST_V1'
    configured = INPUT_BINDING.get('configured_test_profile') == 'R55_CONFIGURED_STUDY_TEST_V1'
    bound_analysis = native_h9 or configured
    fresh_csv = None
    if bound_analysis:
        identities = ('attempt_id','candidate_hash','native_h9_version' if native_h9 else 'configured_plan_id')
        if (not all(type(INPUT_BINDING.get(k)) is str and re.fullmatch('[0-9a-f]{64}',INPUT_BINDING[k])
                    for k in identities)
                or auxiliary_limits is None):
            raise ValueError('native_h9_original_invocation_identity')
        invocation['attempt_id'] = INPUT_BINDING['attempt_id']
        if tag == 'lookahead':
            option='--lookahead-analysis-exportfilename'
            expected=Path(item_dir)/'lookahead.csv'
            if (args[:3] != ['-m','freqtrade','lookahead-analysis'] or args.count(option)!=1
                    or args.index(option)+1>=len(args) or args[args.index(option)+1]!=str(expected)
                    or not expected.is_absolute() or expected.resolve()!=expected):
                raise ValueError('native_h9_fixed_fresh_csv_path')
            fresh_csv=expected
    if auxiliary_limits is not None:
        standard=(auxiliary_limits=={"wall_seconds":300,"cpu_seconds":400}
                  and type(auxiliary_limits.get('wall_seconds')) is int
                  and type(auxiliary_limits.get('cpu_seconds')) is int)
        fine=_fine_auxiliary_allowed(INPUT_BINDING,args,tag,auxiliary_limits,configured)
        if HISTORICAL_JOB or not (standard or fine):raise ValueError("auxiliary_calibration_limits")
        invocation["auxiliary_limits"] = auxiliary_limits
    binding = S.digest(invocation)
    old = S.load(path, {})
    if old:
        if old.get("binding") != binding:
            raise ValueError("stage_input_changed")
        if old.get("status") == "EXITED":
            if bound_analysis and (old.get('invocation')!=invocation
                    or old['result'].get('invocation_binding')!=binding
                    or old['result'].get('attempt_id')!=invocation['attempt_id']):
                raise ValueError('native_h9_prior_execution_original_required')
            if bound_analysis:
                for stream in ('stdout','stderr'):
                    log=Path(item_dir)/(tag+'.'+stream+'.txt')
                    if (log.is_symlink() or old['result'].get(stream+'_path')!=str(log)
                            or sha256_file(log)!=old['result'].get(stream+'_sha256')):
                        raise ValueError('native_h9_prior_log_changed')
            for art in old["result"].get("artifacts", []):
                if S.file_hash(art["path"]) != art["sha256"]:
                    raise ValueError("stage_artifact_changed")
            if HISTORICAL_JOB:
                import history_runtime as H
                H.settle_stage(ROOT, HISTORICAL_JOB, tag, binding, old["result"])
            return old["result"]
        if old.get("pid") and old.get("born"):
            alive = S.process_alive(old["pid"], old["born"])
            if alive is not False:
                raise BlockingIOError("prior_stage_alive_or_unverifiable")
        raise RuntimeError("prior_stage_exit_unknown_requires_reconciliation")
    if fresh_csv is not None and os.path.lexists(fresh_csv):
        raise ValueError('native_h9_prior_csv_requires_inspection')
    if not HAVE_PSUTIL:
        raise RuntimeError("resource_sampler_unavailable")
    cpu_bound = _cpu_budget_bound()
    allowance = auxiliary_limits
    if HISTORICAL_JOB:
        import history_runtime as H
        allowance = H.reserve_stage(ROOT, HISTORICAL_JOB, tag, binding)
    env = dict(os.environ)
    env.update(TMP=os.path.join(ROOT, "tmp"), TEMP=os.path.join(ROOT, "tmp"),
               PYTHONPYCACHEPREFIX=os.path.join(ROOT, "tmp", "pycache"), MPLCONFIGDIR=os.path.join(ROOT, "tmp", "mpl"))
    Path(env["TMP"]).mkdir(parents=True, exist_ok=True)
    stdout_path, stderr_path = Path(item_dir)/(tag+".stdout.txt"), Path(item_dir)/(tag+".stderr.txt")
    before = snapshot_results()
    started, wall = utcnow(), time.monotonic()
    receipt = {"status": "STARTING", "binding": binding, "started_at": started}
    if bound_analysis or 'backtest_observation' in INPUT_BINDING:
        receipt['invocation']=invocation
        if fresh_csv is not None:receipt['artifact_preimage']={'path':str(fresh_csv),'exists':False}
    S.atomic(path, receipt)
    peak_rss, peak_commit, cpu_by_pid = 0, 0, {}
    timed_out, resource_stop = False, None
    with stdout_path.open("wb") as out, stderr_path.open("wb") as err:
        launch = subprocess.Popen if backtest_launcher is None else backtest_launcher
        child = launch([PY] + child_args, stdout=out, stderr=err, cwd=ROOT, env=env,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        process = psutil.Process(child.pid)
        receipt.update(status="RUNNING", pid=child.pid, born=process.create_time())
        S.atomic(path, receipt)
        if on_running is not None:
            try:
                on_running(path, dict(receipt))
            except BaseException:
                # Only the just-created root and its current descendants; a
                # venv launcher can have a distinct real Python child.
                children = process.children(recursive=True) if process.is_running() else []
                for member in children[::-1]:
                    try: member.terminate()
                    except psutil.NoSuchProcess: pass
                child.terminate()
                _, still = psutil.wait_procs(children, timeout=3)
                for member in still:
                    try: member.kill()
                    except psutil.NoSuchProcess: pass
                try: child.wait(timeout=3)
                except subprocess.TimeoutExpired: child.kill(); child.wait()
                raise
        while child.poll() is None:
            try:
                tree = [process] + process.children(recursive=True)
                rss, committed = 0, 0
                for member in tree:
                    try:
                        mi, ct = member.memory_info(), member.cpu_times()
                        rss += mi.rss
                        committed += getattr(mi, "private", mi.vms)
                        cpu_by_pid[(member.pid, member.create_time())] = ct.user + ct.system
                    except (psutil.NoSuchProcess, psutil.AccessDenied):
                        pass
                peak_rss, peak_commit = max(peak_rss, rss), max(peak_commit, committed)
                # Resource pressure controls the next admission. A valid child
                # retains its original identity and explicit execution budget.
            except psutil.NoSuchProcess:
                pass
            elapsed = time.monotonic() - wall
            wall_limit=allowance["wall_seconds"] if allowance else 300
            timed_out = wall_limit is not None and elapsed > wall_limit
            if allowance and allowance["cpu_seconds"] is not None and elapsed * cpu_bound["cores"] + cpu_bound["edge_seconds"] > allowance["cpu_seconds"]:
                resource_stop = "historical_conservative_cpu_budget"
            if timed_out or resource_stop:
                # Only descendants of this freshly created process; never historical PIDs.
                children = process.children(recursive=True) if process.is_running() else []
                for member in children[::-1]:
                    try: member.terminate()
                    except psutil.NoSuchProcess: pass
                child.terminate()
                _, still = psutil.wait_procs(children, timeout=3)
                for member in still:
                    try: member.kill()
                    except psutil.NoSuchProcess: pass
                try: child.wait(timeout=3)
                except subprocess.TimeoutExpired: child.kill(); child.wait()
                break
            time.sleep(0.25)
    code = child.wait()
    raw = stdout_path.read_text(encoding="utf-8", errors="replace")
    artifacts = [{"path": p, "bytes": os.path.getsize(p), "sha256": sha256_file(p)} for p in newest_artifact(before)]
    if fresh_csv is not None and os.path.lexists(fresh_csv):
        if (fresh_csv.is_symlink() or not fresh_csv.is_file() or fresh_csv.resolve()!=fresh_csv
                or not 0<fresh_csv.stat().st_size<=50000):
            raise ValueError('native_h9_csv_original_bound')
        artifacts.append({'path':str(fresh_csv),'bytes':fresh_csv.stat().st_size,'sha256':sha256_file(fresh_csv)})
    result = {"tag": tag, "argv": " ".join(args), "exit_code": code,
              "timed_out": timed_out, "resource_stop": resource_stop,
              "wall_seconds": round(time.monotonic()-wall, 3),
              "cpu_seconds": round(sum(cpu_by_pid.values()), 3), "peak_rss_bytes": peak_rss,
              "peak_commit_bytes": peak_commit if os.name == "nt" else None,
              "memory_note": "sampled process tree; commit only Windows private bytes; short-lived children may be missed",
              "stdout_path": str(stdout_path), "stderr_path": str(stderr_path),
              "metrics": parse_metrics(raw), "artifacts": artifacts}
    if isinstance(child, _WarmBacktestChild):
        result["backtest_launch"] = "PRELOADED_DISTINCT_CHILD"
    if bound_analysis:
        result.update(invocation_binding=binding,attempt_id=invocation['attempt_id'],
            stdout_sha256=sha256_file(stdout_path),stderr_sha256=sha256_file(stderr_path))
    if 'backtest_observation' in INPUT_BINDING:
        result['execution_argv'] = [PY]+child_args
    receipt.update(status="EXITED", exited_at=utcnow(), result=result)
    if allowance:
        # A wall*logical-core upper bound prevents missed short-lived samples
        # from creating free CPU. Keep observed CPU separate from charged budget.
        result["cpu_seconds_budget_charge"] = max(result["cpu_seconds"],
            math.ceil((result["wall_seconds"] * cpu_bound["cores"] + cpu_bound["edge_seconds"]) * 1000) / 1000)
        result["cpu_budget_capacity"] = cpu_bound
    S.atomic(path, receipt)
    if HISTORICAL_JOB:
        H.settle_stage(ROOT, HISTORICAL_JOB, tag, binding, result)
    return result


def newest_artifact(before):
    res = os.path.join(ROOT, "user_data", "backtest_results")
    cands = []
    for name in os.listdir(res):
        p = os.path.join(res, name)
        if os.path.isfile(p) and p not in before:
            cands.append((os.path.getmtime(p), p))
    cands.sort()
    return [p for _, p in cands]


def snapshot_results():
    res = os.path.join(ROOT, "user_data", "backtest_results")
    if not os.path.isdir(res):
        return set()
    return {os.path.join(res, n) for n in os.listdir(res)}


def trades_fingerprint(zip_path):
    """Hash the canonicalised per-trade payload, ignoring zip/compression metadata."""
    if not zip_path or not zip_path.lower().endswith(".zip") or not os.path.exists(zip_path):
        return None
    try:
        with zipfile.ZipFile(zip_path) as zf:
            names = [n for n in zf.namelist() if n.lower().endswith((".json", ".csv"))]
            if not names:
                return {"files": zf.namelist(), "hash": None}
            names.sort()
            buf = []
            for n in names:
                data = zf.read(n)
                if n.lower().endswith(".json"):
                    try:
                        obj = json.loads(data.decode("utf-8"))
                        buf.append(json.dumps(obj, sort_keys=True, separators=(",", ":")).encode("utf-8"))
                        continue
                    except Exception:  # noqa: BLE001
                        pass
                buf.append(data)
            return {"files": names, "hash": sha256_bytes(b"\x00".join(buf))}
    except Exception as exc:  # noqa: BLE001
        return {"error": "%s: %s" % (type(exc).__name__, exc)}


def split_timerange(tr):
    a, b = tr.split("-")
    fmt = "%Y%m%d"
    start = datetime.strptime(a, fmt)
    end = datetime.strptime(b, fmt)
    mid = start + (end - start) / 2
    mid = mid.replace(hour=0, minute=0)
    return [
        (start.strftime(fmt) + "-" + mid.strftime(fmt)),
        (mid.strftime(fmt) + "-" + end.strftime(fmt)),
    ]


def bt_args(cfg, strategy, timerange):
    return [
        "-m", "freqtrade", "backtesting",
        "--config", cfg,
        "--datadir", DATA_DIR,
        "--userdir", os.path.join(ROOT, "user_data"),
        "--strategy-path", os.path.join(ROOT, "strategies"),
        "--strategy", strategy,
        "--timeframe", "1h",
        "--timerange", timerange,
        "--export", "trades",
        "--cache", "none",
    ]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--item", required=True)
    ap.add_argument("--param", required=True)
    ap.add_argument("--stage", required=True)
    ap.add_argument("--timerange", required=True)
    ap.add_argument("--replay", action="store_true")
    ap.add_argument("--skip-extra", action="store_true")
    args = ap.parse_args()
    if not args.item.isdigit() or not re.fullmatch(r"[A-Za-z0-9_]{1,80}", args.param):
        raise ValueError("item_identity")
    global DATA_DIR, INPUT_BINDING, BASE_CFG, CFG_2X, HISTORICAL_JOB
    import input_versions as I
    reserved = next((j for j in S.jobs(ROOT) if j["item"] == args.item), None)
    historical_context_job = reserved if reserved and reserved.get("historical_version") else None
    # Old H is input provenance only for cost jobs; never reopen/charge its study.
    HISTORICAL_JOB = historical_context_job if historical_context_job and not reserved.get("cost_context") else None
    if historical_context_job and args.replay:
        raise ValueError("historical_replay_not_a_new_candidate")
    context = I.resolve(ROOT, reserved)
    BASE_CFG = str(context["config_path"])
    # Per-item derivative configuration cannot overwrite another input's double-cost basis.
    CFG_2X = str(Path(ROOT)/"items"/args.item/"config_cost2x.json") if context["input_version"] or historical_context_job or context.get("pair_context_id") or context.get("cost_context") else str(Path(ROOT)/"config/qfthin_bt_2x.json")
    cfg, rules = context["config"], context["rules"]
    DATA_DIR = cfg["datadir"]
    strategy_path = Path(ROOT)/("strategies/qfthin_%s.py" % args.param.lower())
    INPUT_BINDING = {"strategy_sha256": S.file_hash(strategy_path), "data_sha256": context["data_sha256"],
                     "config_sha256": S.file_hash(BASE_CFG), "evaluation_sha256": S.digest(rules)}
    if context["input_version"]:
        INPUT_BINDING["input_version"] = context["input_version"]
    if context.get("pair_context_id"):
        INPUT_BINDING.update({key: context[key] for key in
            ("pair", "pair_context_id", "pair_context_manifest_sha256")})
    if context.get("cost_context"):
        INPUT_BINDING["cost_context"] = context["cost_context"]
    if historical_context_job:
        INPUT_BINDING["historical_version"] = historical_context_job["historical_version"]
        INPUT_BINDING["history_protocol"] = "R41-history-v1"
    if reserved and (reserved["param_id"] != args.param or reserved["timerange"] != args.timerange or reserved["stage"] != args.stage
                     or reserved["strategy_sha256"] != INPUT_BINDING["strategy_sha256"]
                     or any(reserved.get(k) != INPUT_BINDING[k] for k in ("data_sha256", "evaluation_sha256", "config_sha256"))):
        raise ValueError("reservation_mismatch")
    item_id = args.item + ("-replay" if args.replay else "")
    item_dir = Path(ROOT)/"items"/item_id
    item_dir.mkdir(parents=True, exist_ok=True)
    with S.lock(Path(ROOT)/"state/.core-research.lock", wait=False):
        # Actual interpreter import, never version inferred from install path.
        check = subprocess.run([PY, "-c", "import freqtrade; print(freqtrade.__version__)"], capture_output=True, text=True, timeout=20)
        version = check.stdout.strip()
        if check.returncode != 0 or version != "2026.9":
            raise ValueError("engine_version_mismatch")
        fee2, fee1 = make_2x_config()
        result_path = item_dir/"result.json"
        existing = S.load(result_path, {})
        if existing:
            if existing.get("input_binding") != INPUT_BINDING:
                raise ValueError("existing_result_input_changed")
            return 0 if existing.get("research_status") == "COMPLETE" else 1
        strategy = "QFThin"+args.param
        rec = {"item": args.item, "item_id": item_id, "param_id": args.param, "stage": args.stage,
               "timerange": args.timerange, "strategy_class": strategy, "replay": args.replay,
               "generated_at_utc": utcnow(), "input_binding": INPUT_BINDING, "engine_version": version,
               "candidate_hash": reserved["candidate_hash"] if reserved else None,
               "fees": {"declared": fee1, "doubled": fee2}, "runs": [], "walk_forward": []}
        if context.get("pair_context_id"):
            rec.update({key: context[key] for key in ("pair", "pair_context_id", "pair_context_manifest_sha256")})
        stages = [("main", BASE_CFG, args.timerange), ("cost2x", CFG_2X, args.timerange)]
        history_folds = None
        if historical_context_job:
            import historical_research_v1 as HR
            history_folds = HR.folds(args.timerange)
            rec.update(historical_version=historical_context_job["historical_version"],history_protocol="R41-history-v1",
                       formal_qualification="NOT_EVALUATED",new_forward_evidence=False)
        intervals = [f["validation_interval"] for f in history_folds] if history_folds else split_timerange(args.timerange)
        stages += [("wf%d" % i, BASE_CFG, interval) for i, interval in enumerate(intervals, 1)]
        for tag, config, interval in stages:
            r = run_freqtrade(bt_args(config, strategy, interval), tag, str(item_dir))
            r["timerange"] = interval
            rec["runs"].append(r)
            if tag.startswith("wf"):
                if history_folds:
                    r.update(history_folds[int(tag[2:])-1])
                rec["walk_forward"].append(r)
            else:
                rec[tag] = r
            if r["exit_code"] != 0 or r["timed_out"] or r.get("resource_stop"):
                rec.update(research_status="FAILED", failed_stage=tag, completed_at=utcnow())
                S.atomic(result_path, rec)
                return 1
        if not args.skip_extra:
            rec["lookahead"] = run_freqtrade(["-m", "freqtrade", "lookahead-analysis",
                "--config", BASE_CFG, "--datadir", DATA_DIR, "--userdir", os.path.join(ROOT,"user_data"),
                "--strategy-path", os.path.join(ROOT,"strategies"), "--strategy",strategy,
                "--timeframe","1h","--timerange",args.timerange,"--cache","none"], "lookahead", str(item_dir))
            rec["recursive"] = run_freqtrade(["-m", "freqtrade", "recursive-analysis",
                "--config",BASE_CFG,"--userdir",os.path.join(ROOT,"user_data"),
                "--strategy-path",os.path.join(ROOT,"strategies"),"--strategy",strategy], "recursive", str(item_dir))
        else:
            rec["lookahead"] = {"status": "UNKNOWN", "reason": "skipped_by_original_loop_flag"}
            rec["recursive"] = {"status": "UNKNOWN", "reason": "skipped_by_original_loop_flag"}
        rec.update(research_status="COMPLETE", completed_at=utcnow())
        if context.get("cost_context"):
            import cost_application_runtime_v1 as Cost
            Cost.attach(rec, context)
        S.atomic(result_path, rec)
        print("RESEARCH_COMPLETE", args.item, args.param)
        return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print("research_error", type(exc).__name__)
        raise SystemExit(1)
