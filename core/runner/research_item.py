"""qf_thin research item driver (local research self-loop).

One item = one frozen (param, stage, timerange) evaluation:
  * main backtest (declared fee)
  * 2x cost backtest (fee doubled)
  * walk-forward folds (2 folds, chronological split of the item range)
  * lookahead-analysis and recursive-analysis (best effort, UNKNOWN on failure)

Only writes inside D:\\qf_thin. Data is read-only from the frozen datadir.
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

ROOT = os.environ.get("QF_THIN_ROOT", r"D:\qf_thin")
PY = os.environ.get("QF_THIN_PYTHON", r"C:\quant-fabric\freqtrade\freqtrade\.venv\Scripts\python.exe")
BASE_CFG = os.path.join(ROOT, "config", "qfthin_bt.json")
CFG_2X = os.path.join(ROOT, "config", "qfthin_bt_2x.json")
DATA_DIR = r"D:\quant-fabric\userdata\data"
LOCAL_ONLY = os.environ.get("QF_LOCAL_RESEARCH_ONLY") == "1"
ATTEMPT_ID = os.environ.get("QF_JOB_ATTEMPT")
LOCAL_EXECUTION = None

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


def exact_backtest_metrics(artifacts, invocation):
    """Financial metrics come from the unique stage-private original ZIP."""
    args,frozen = invocation["argv"],invocation["input_binding"]
    def arg(name):
        if args.count(name) != 1 or args.index(name)+1 >= len(args):raise ValueError("metrics_invocation_option")
        return args[args.index(name)+1]
    def pairs(rows):
        result = {}
        for key,value in rows:
            if key in result:raise ValueError("metrics_duplicate_json_key")
            result[key] = value
        return result
    def nonfinite(_):raise ValueError("metrics_nonfinite_json")
    def document(raw):return json.loads(raw,object_pairs_hook=pairs,parse_constant=nonfinite)
    if args[:3] != ["-m","freqtrade","backtesting"] or arg("--cache") != "none":
        raise ValueError("metrics_requires_fresh_backtesting")
    strategy,interval = arg("--strategy"),arg("--timerange")
    directory = Path(arg("--backtest-directory")).resolve()
    zipped = [a for a in artifacts if a["path"].endswith(".zip")]
    if len(zipped) != 1:raise ValueError("metrics_unique_fresh_zip_required")
    artifact = zipped[0];path = Path(artifact["path"])
    if (path.is_symlink() or path.resolve().parent != directory or not path.is_file()
            or path.stat().st_size != artifact["bytes"] or not 0 < path.stat().st_size <= 16_000_000
            or sha256_file(path) != artifact["sha256"]):raise ValueError("metrics_artifact_binding")
    cfg_path = Path(arg("--config"));cfg_raw = cfg_path.read_bytes();cfg = document(cfg_raw)
    if sha256_bytes(cfg_raw) != invocation["execution_config_sha256"] or cfg.get("datadir") != arg("--datadir"):
        raise ValueError("metrics_execution_config_binding")
    for name,pin in frozen["data_sha256"].items():
        source = Path(arg("--datadir"))/"futures"/name
        if (Path(name).name != name or source.is_symlink() or sha256_file(source) != pin):
            raise ValueError("metrics_data_changed")
    with zipfile.ZipFile(path) as archive:
        members = archive.infolist();names = [i.filename for i in members]
        if (not 1 <= len(members) <= 16 or len(set(names)) != len(names)
                or sum(i.file_size for i in members) > 64_000_000
                or any(i.is_dir() or i.flag_bits & 1 or i.file_size > 32_000_000
                    or Path(i.filename).name != i.filename or "\\" in i.filename
                    or (i.external_attr >> 16) & 0o170000 == 0o120000 for i in members)):
            raise ValueError("metrics_zip_boundary")
        reports = [n for n in names if n.endswith(".json") and not n.endswith("_config.json")]
        configs = [n for n in names if n.endswith("_config.json")]
        strategies = [n for n in names if n.endswith("_"+strategy+".py")]
        if len(reports) != 1 or len(configs) != 1 or len(strategies) != 1:raise ValueError("metrics_zip_members")
        report_raw,export_raw,source_raw = [archive.read(rows[0]) for rows in (reports,configs,strategies)]
        if sha256_bytes(source_raw) != frozen["strategy_sha256"]:raise ValueError("metrics_strategy_bytes")
        report,exported = document(report_raw),document(export_raw)
        if type(report) is not dict or type(report.get("strategy")) is not dict or set(report["strategy"]) != {strategy}:
            raise ValueError("metrics_strategy_class")
        result = report["strategy"][strategy]
        if (type(result) is not dict or result.get("strategy_name") != strategy or result.get("timerange") != interval
                or result.get("timeframe") != arg("--timeframe") or result.get("pairlist") != cfg["exchange"]["pair_whitelist"]):
            raise ValueError("metrics_report_input_binding")
        economics = ("fee","dry_run","stake_amount","dry_run_wallet","max_open_trades","trading_mode","margin_mode")
        if type(exported) is not dict or cfg.get("dry_run") is not True or any(exported.get(k) != cfg.get(k) for k in economics):
            raise ValueError("metrics_export_config_binding")
        count,trades = result.get("total_trades"),result.get("trades")
        if type(count) is not int or count < 0 or type(trades) is not list or len(trades) != count:
            raise ValueError("metrics_trade_count")
        values = {"trades":count,"Absolute profit":result.get("profit_total_abs"),"Profit factor":result.get("profit_factor"),
            "Absolute drawdown":result.get("max_drawdown_abs"),"Total profit %":result.get("profit_total"),
            "Starting balance":result.get("starting_balance"),"Final balance":result.get("final_balance")}
        if any(type(v) not in (int,float) or not math.isfinite(v) for v in values.values()):raise ValueError("metrics_required_numeric")
        values["Total profit %"] *= 100
        return values,{"source":"EXACT_FRESH_BACKTEST_ZIP_V1","invocation_binding":S.digest(invocation),
            "artifact":artifact,"report_member":reports[0],"report_sha256":sha256_bytes(report_raw),
            "strategy_sha256":sha256_bytes(source_raw),"execution_config_sha256":sha256_bytes(cfg_raw),
            "export_config_sha256":sha256_bytes(export_raw),"input_binding":frozen,"timerange":interval}


def run_freqtrade(args, tag, item_dir, *, auxiliary_limits=None, on_running=None):
    """Checkpoint each exact invocation; uncertain spawn state is never blindly rerun."""
    path = Path(item_dir) / (tag + ".execution.json")
    args = list(args)
    stage_dir = Path(item_dir)/"stages"/tag
    if LOCAL_ONLY:
        from producer import runtime_context_v1 as R
        if (LOCAL_EXECUTION is None or tag not in ("main","cost2x","wf1","wf2")
                or auxiliary_limits is not None or args[:3] != ["-m","freqtrade","backtesting"]):
            raise ValueError("local_exact_four_stage_contract")
        current = next((j for j in S.state_locked(ROOT)["supply"]["jobs"]
            if j.get("candidate_hash") == LOCAL_EXECUTION["job"]["candidate_hash"]),None)
        fresh = R.runner_context(ROOT,current,sys.modules[__name__])
        if any(fresh[k] != LOCAL_EXECUTION[k] for k in ("loaded","plan","public_cache")):
            raise ValueError("local_stage_runtime_or_plan_changed")
        job = LOCAL_EXECUTION["job"]
        if Path(item_dir).resolve() != (Path(ROOT)/"items"/job["item"]).resolve():raise ValueError("local_stage_item_path")
        config = Path(item_dir)/"execution"/("config_cost2x.json" if tag == "cost2x" else "config.json")
        expected_interval = split_timerange(job["timerange"])[int(tag[-1])-1] if tag.startswith("wf") else job["timerange"]
        if args != bt_args(str(config),"QFThin"+job["param_id"],expected_interval):
            raise ValueError("local_stage_frozen_arguments")
        if config.read_bytes() != S.canonical(R.backtest_config(fresh["context"],cost2x=tag == "cost2x"))+b"\n":
            raise ValueError("local_stage_frozen_execution_config")
        strategy_dir = Path(item_dir)/"execution/strategies"
        strategy_file = strategy_dir/("qfthin_"+job["param_id"].lower()+".py")
        if (set(strategy_dir.iterdir()) != {strategy_file} or strategy_file.is_symlink()
                or strategy_file.read_bytes() != fresh["plan"]["strategy_source"].encode()):
            raise ValueError("local_stage_only_frozen_strategy")
        R.C._safe(ROOT,str(stage_dir.relative_to(Path(ROOT))))
        for flag,value in (("--userdir",str(stage_dir/"user_data")),
                           ("--strategy-path",str(Path(item_dir)/"execution/strategies"))):
            if args.count(flag) != 1:raise ValueError("local_stage_argument")
            args[args.index(flag)+1] = value
        args += ["--backtest-directory",str(stage_dir/"artifacts")]
    invocation = {"argv": args, "python": PY, "input_binding": INPUT_BINDING}
    if LOCAL_ONLY:
        invocation.update(attempt_id=ATTEMPT_ID,runtime=LOCAL_EXECUTION["loaded"],
            public_cache=LOCAL_EXECUTION["public_cache"],execution_config_sha256=sha256_file(args[args.index("--config")+1]))
    if auxiliary_limits is not None:
        if (HISTORICAL_JOB or auxiliary_limits != {"wall_seconds": 300, "cpu_seconds": 400}
                or type(auxiliary_limits.get("wall_seconds")) is not int
                or type(auxiliary_limits.get("cpu_seconds")) is not int):
            raise ValueError("auxiliary_calibration_limits")
        invocation["auxiliary_limits"] = auxiliary_limits
    binding = S.digest(invocation)
    old = S.load(path, {})
    if old:
        if old.get("binding") != binding:
            raise ValueError("stage_input_changed")
        if old.get("status") == "EXITED":
            if LOCAL_ONLY:
                for stream in ("stdout","stderr"):
                    result = old["result"]
                    if S.file_hash(result[stream+"_path"]) != result[stream+"_sha256"]:
                        raise ValueError("stage_log_changed")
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
    if not HAVE_PSUTIL:
        raise RuntimeError("resource_sampler_unavailable")
    allowance = auxiliary_limits
    if HISTORICAL_JOB:
        import history_runtime as H
        allowance = H.reserve_stage(ROOT, HISTORICAL_JOB, tag, binding)
    env = dict(os.environ)
    if LOCAL_ONLY:
        env = {k:os.environ[k] for k in ("LANG","LC_ALL","TZ","OMP_NUM_THREADS","OPENBLAS_NUM_THREADS",
            "MKL_NUM_THREADS","NUMEXPR_NUM_THREADS") if k in os.environ}
        env.update(PATH=os.defpath,HOME=str(Path(item_dir)/"engine-home"))
    env.update(TMP=os.path.join(ROOT, "tmp"), TEMP=os.path.join(ROOT, "tmp"),
               PYTHONPYCACHEPREFIX=os.path.join(ROOT, "tmp", "pycache"), MPLCONFIGDIR=os.path.join(ROOT, "tmp", "mpl"))
    if LOCAL_ONLY:env["TMPDIR"] = env["TMP"]
    Path(env["TMP"]).mkdir(parents=True, exist_ok=True)
    stdout_path, stderr_path = Path(item_dir)/(tag+".stdout.txt"), Path(item_dir)/(tag+".stderr.txt")
    if LOCAL_ONLY:
        if stage_dir.exists() or stdout_path.exists() or stderr_path.exists():
            raise ValueError("local_orphan_stage_no_recompute")
        (stage_dir/"artifacts").mkdir(parents=True)
        (stage_dir/"user_data").mkdir()
    artifact_dir = stage_dir/"artifacts" if LOCAL_ONLY else None
    before = snapshot_results(artifact_dir)
    started, wall = utcnow(), time.monotonic()
    if LOCAL_ONLY:
        import resource
        child_usage_before = resource.getrusage(resource.RUSAGE_CHILDREN)
    receipt = {"status": "STARTING", "binding": binding, "started_at": started}
    if LOCAL_ONLY:receipt.update(invocation=invocation,started_monotonic_ns=time.monotonic_ns())
    S.atomic(path, receipt)
    peak_rss, peak_commit, cpu_by_pid = 0, 0, {}
    timed_out, resource_stop = False, None
    with stdout_path.open("xb" if LOCAL_ONLY else "wb") as out, stderr_path.open("xb" if LOCAL_ONLY else "wb") as err:
        child = subprocess.Popen([PY] + args, stdout=out, stderr=err, cwd=ROOT, env=env,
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
                memory = psutil.virtual_memory()
                if memory.available / memory.total < 0.25:
                    resource_stop = "memory_headroom_below_25pct"
            except psutil.NoSuchProcess:
                pass
            elapsed = time.monotonic() - wall
            if LOCAL_ONLY and (stdout_path.stat().st_size > 16_000_000 or stderr_path.stat().st_size > 16_000_000):
                resource_stop = "local_stage_log_bound"
            if LOCAL_ONLY:
                disk = shutil.disk_usage(ROOT)
                if disk.free < max(5*1024**3,disk.total*.05):resource_stop = "local_disk_headroom"
            timed_out = elapsed > (allowance["wall_seconds"] if allowance else 300)
            if allowance and elapsed * max(1, os.cpu_count() or 1) > allowance["cpu_seconds"]:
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
    raw = "" if LOCAL_ONLY else stdout_path.read_text(encoding="utf-8", errors="replace")
    artifact_error = None
    try:
        artifacts = [{"path": p, "bytes": os.path.getsize(p), "sha256": sha256_file(p)} for p in newest_artifact(before,artifact_dir)]
    except (OSError,ValueError) as exc:
        if not LOCAL_ONLY:raise
        artifacts,artifact_error = [],type(exc).__name__
    result = {"tag": tag, "argv": " ".join(args), "exit_code": code,
              "timed_out": timed_out, "resource_stop": resource_stop,
              "wall_seconds": round(time.monotonic()-wall, 3),
              "cpu_seconds": round(sum(cpu_by_pid.values()), 3), "peak_rss_bytes": peak_rss,
              "peak_commit_bytes": peak_commit if os.name == "nt" else None,
              "memory_note": "sampled process tree; commit only Windows private bytes; short-lived children may be missed",
              "stdout_path": str(stdout_path), "stderr_path": str(stderr_path),
              "metrics": parse_metrics(raw), "artifacts": artifacts}
    if LOCAL_ONLY:
        child_usage_after = resource.getrusage(resource.RUSAGE_CHILDREN)
        result.update(attempt_id=ATTEMPT_ID,invocation_binding=binding,
            stdout_sha256=S.file_hash(stdout_path),stderr_sha256=S.file_hash(stderr_path),
            monotonic_elapsed_ns=time.monotonic_ns()-receipt["started_monotonic_ns"],
            sampled_cpu_seconds_lower_bound=result["cpu_seconds"],
            cpu_seconds=round(child_usage_after.ru_utime+child_usage_after.ru_stime-child_usage_before.ru_utime-child_usage_before.ru_stime,6),
            cpu_source="kernel waited-children delta; sole sequential child; not wall times cores")
        try:
            if code != 0 or timed_out or resource_stop or artifact_error:raise ValueError("metrics_execution_failed")
            result["metrics"],result["metrics_evidence"] = exact_backtest_metrics(artifacts,invocation)
        except (ValueError,KeyError,TypeError,OSError,zipfile.BadZipFile) as exc:
            result["metrics_error"] = type(exc).__name__+":"+str(exc)[:120]
    receipt.update(status="EXITED", exited_at=utcnow(), result=result)
    if allowance:
        # A wall*logical-core upper bound prevents missed short-lived samples
        # from creating free CPU. Keep observed CPU separate from charged budget.
        result["cpu_seconds_budget_charge"] = max(result["cpu_seconds"],
            math.ceil(result["wall_seconds"] * max(1, os.cpu_count() or 1) * 1000) / 1000)
    S.atomic(path, receipt)
    if HISTORICAL_JOB:
        H.settle_stage(ROOT, HISTORICAL_JOB, tag, binding, result)
    return result


def newest_artifact(before, directory=None):
    res = str(directory) if directory is not None else os.path.join(ROOT, "user_data", "backtest_results")
    cands = []
    for name in os.listdir(res):
        p = os.path.join(res, name)
        if directory is not None and (Path(p).is_symlink() or not Path(p).is_file()
                or Path(p).stat().st_size > 16_000_000):raise ValueError("local_stage_artifact_bound")
        if os.path.isfile(p) and p not in before:
            cands.append((os.path.getmtime(p), p))
    if directory is not None and (len(cands) > 8 or sum(Path(p).stat().st_size for _,p in cands) > 32_000_000):
        raise ValueError("local_stage_artifacts_bound")
    cands.sort(key=(lambda row:row[1]) if directory is not None else None)
    return [p for _, p in cands]


def snapshot_results(directory=None):
    res = str(directory) if directory is not None else os.path.join(ROOT, "user_data", "backtest_results")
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
    global DATA_DIR, INPUT_BINDING, BASE_CFG, CFG_2X, HISTORICAL_JOB, LOCAL_EXECUTION, PY
    import input_versions as I
    # Local lookup is read-only. S.jobs may finish a legacy pending batch, which
    # is forbidden before the local execution contract has been verified.
    prior = S.state_locked(ROOT)["supply"]["jobs"]
    if not LOCAL_ONLY and any(j.get("item") == args.item and j.get("local_plan_id") for j in prior):
        raise ValueError("local_job_cannot_fall_back_to_legacy")
    queue = prior if LOCAL_ONLY else S.jobs(ROOT)
    reserved = next((j for j in queue if j["item"] == args.item), None)
    if (reserved or {}).get("local_plan_id") and not LOCAL_ONLY:
        raise ValueError("local_job_cannot_fall_back_to_legacy")
    if LOCAL_ONLY:
        from producer import runtime_context_v1 as R
        if (not os.environ.get("QF_THIN_ROOT") or not Path(ROOT).is_absolute()
                or not os.environ.get("QF_THIN_PYTHON") or args.replay or not args.skip_extra):
            raise ValueError("local_explicit_single_l1_runner")
        LOCAL_EXECUTION = R.runner_context(ROOT,reserved,sys.modules[__name__])
        LOCAL_EXECUTION["job"] = reserved
        PY = str(Path(sys.executable).resolve())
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
    if LOCAL_ONLY:
        INPUT_BINDING["public_market_metadata_sha256"] = LOCAL_EXECUTION["public_cache"]["sha256"]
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
    if LOCAL_ONLY:R.C._safe(ROOT,str(item_dir.relative_to(Path(ROOT))))
    item_dir.mkdir(parents=True, exist_ok=True)
    with S.lock(Path(ROOT)/"state/.core-research.lock", wait=False):
        # Actual interpreter import, never version inferred from install path.
        if LOCAL_ONLY:
            LOCAL_EXECUTION = R.runner_context(ROOT,reserved,sys.modules[__name__])
            LOCAL_EXECUTION["job"] = reserved
            version = LOCAL_EXECUTION["engine"]["freqtrade"]
        else:
            check = subprocess.run([PY, "-c", "import freqtrade; print(freqtrade.__version__)"], capture_output=True, text=True, timeout=20)
            version = check.stdout.strip()
            if check.returncode != 0 or version != "2026.9":raise ValueError("engine_version_mismatch")
        result_path = item_dir/"result.json"
        existing = S.load(result_path, {})
        if existing:
            if LOCAL_ONLY:raise ValueError("local_cached_result_requires_original_loop_recovery")
            if existing.get("input_binding") != INPUT_BINDING:
                raise ValueError("existing_result_input_changed")
            return 0 if existing.get("research_status") == "COMPLETE" else 1
        if LOCAL_ONLY:
            execution = item_dir/"execution";R.C._safe(ROOT,str(execution.relative_to(Path(ROOT))))
            clean = R.backtest_config(context)
            BASE_CFG,CFG_2X = str(execution/"config.json"),str(execution/"config_cost2x.json")
            doubled = R.backtest_config(context,cost2x=True)
            for path,value in ((BASE_CFG,clean),(CFG_2X,doubled)):S.exclusive(path,S.canonical(value)+b"\n")
            S.exclusive(execution/"strategies"/strategy_path.name,strategy_path.read_bytes())
            fee2,fee1 = doubled["fee"],clean["fee"]
        else:fee2,fee1 = make_2x_config()
        strategy = "QFThin"+args.param
        rec = {"item": args.item, "item_id": item_id, "param_id": args.param, "stage": args.stage,
               "timerange": args.timerange, "strategy_class": strategy, "replay": args.replay,
               "generated_at_utc": utcnow(), "input_binding": INPUT_BINDING, "engine_version": version,
               "candidate_hash": reserved["candidate_hash"] if reserved else None,
               "fees": {"declared": fee1, "doubled": fee2}, "runs": [], "walk_forward": []}
        if LOCAL_ONLY:
            rec.update(attempt_id=ATTEMPT_ID,local_plan_id=reserved["local_plan_id"],
                continuing_plan_id=reserved["continuing_plan_id"],research_purpose="DEVELOPMENT_ONLY",
                historical_dedup="UNKNOWN",first_discovery_countable=False,formal_qualification="NOT_EVALUATED",
                economic_evidence="INSUFFICIENT",funding_evidence="UNKNOWN",runtime=LOCAL_EXECUTION["loaded"],
                actual_engine=LOCAL_EXECUTION["engine"],public_cache=LOCAL_EXECUTION["public_cache"],trial_counts=R.trial_counts(ROOT))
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
            if r["exit_code"] != 0 or r["timed_out"] or r.get("resource_stop") or (LOCAL_ONLY and r.get("metrics_error")):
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
        if LOCAL_ONLY:
            rec["economic_evidence"] = "INSUFFICIENT" if rec["main"]["metrics"]["trades"] < 30 else "NOT_FORMALLY_EVALUATED"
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
