"""Immutable TEST packaging and independent bounded outbox delivery (contract v1)."""
import argparse
import json
import os
from pathlib import Path
import re
import tempfile
import time
import urllib.error
import urllib.request
import zipfile
from datetime import datetime, timezone, timedelta
import contract_v1 as C
import supply_core as S

ROOT = Path(r"D:\qf_thin")
FILES = ("strategy.py", "params.json", "config_fragment.json", "evidence.json")


def encode(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + "\n").encode()


def validate_result(result, item, param):
    if result.get("research_status") != "COMPLETE":
        raise ValueError("research_not_complete")
    if result.get("item") != item or result.get("param_id") != param:
        raise ValueError("result_identity")
    stages = [result.get("main", {}), result.get("cost2x", {})] + result.get("walk_forward", [])
    if len(stages) != 4 or any(r.get("exit_code") != 0 or r.get("timed_out") or r.get("resource_stop") for r in stages):
        raise ValueError("research_incomplete_or_failed")
    if result.get("strategy_class") != "QFThin" + param:
        raise ValueError("strategy_identity")


def build_files(root, result, param):
    rules = S.load(root / "freeze/rules.json")
    cfg = S.load(root / "config/qfthin_bt.json")
    data = result.get("input_binding", {}).get("data_sha256")
    if not data:
        raise ValueError("result_input_binding_missing")
    strategy = (root / ("strategies/qfthin_%s.py" % param.lower())).read_bytes()
    if S.digest(strategy) != result["input_binding"].get("strategy_sha256"):
        raise ValueError("strategy_changed_since_research")
    metric = result["main"].get("metrics", {})
    e = {"data_interval": result["timerange"], "data_sha256": S.digest(data),
         "freqtrade_version": result.get("engine_version", "UNKNOWN"),
         "fee_basis": {"declared": result["fees"]["declared"], "doubled": result["fees"]["doubled"]},
         "funding_basis": {"declared": rules["costs"].get("funding_rate", "UNKNOWN"), "verified_application": "UNKNOWN"},
         "trade_count": metric.get("trades", "UNKNOWN"), "profit": metric.get("Absolute profit", "UNKNOWN"),
         "max_drawdown": metric.get("Absolute drawdown", "UNKNOWN"),
         "walk_forward": [{"timerange": x["timerange"], "metrics": x.get("metrics", {}), "exit_code": x["exit_code"]} for x in result["walk_forward"]],
         "double_cost": result["cost2x"].get("metrics", {}), "lookahead": "UNKNOWN", "recursive": "UNKNOWN",
         "decision": "TEST", "generated_at": result["generated_at_utc"],
         "research_result_sha256": S.file_hash(root / "items" / result["item"] / "result.json"),
         "candidate_hash": result.get("candidate_hash", "UNKNOWN"),
         "qualification": "NOT_QUALIFIED_TWO_FOLDS_ONLY", "source_frozen_parameters": True}
    # The complete strategy source freezes each family's actual parameters. Never label MR/BO as EMA.
    config = {"pairs": cfg["exchange"]["pair_whitelist"], "timeframe": cfg.get("timeframe", "1h"),
              "trading_mode": "futures", "margin_mode": "isolated", "leverage_max": 1}
    return {"strategy.py": strategy, "params.json": encode({}),
            "config_fragment.json": encode(config), "evidence.json": encode(e)}


def package(root, item, param, signer=None):
    root = Path(root)
    if not item.isdigit() or not re.fullmatch(r"[A-Za-z0-9_]{1,80}", param):
        raise ValueError("item_spec")
    result = S.load(root / "items" / item / "result.json")
    validate_result(result, item, param)
    bound = result.get("input_binding", {})
    if (bound.get("config_sha256") != S.file_hash(root / "config/qfthin_bt.json")
            or bound.get("evaluation_sha256") != S.digest(S.load(root / "freeze/rules.json"))):
        raise ValueError("research_configuration_or_rules_changed")
    producer = S.load(root / "handoff/HANDOFF.json")["producer_id"]
    pid = producer + "-item" + item + "-" + param + "-r40v1"
    pdir, outpath = root / "packages" / pid, root / "outbox" / (pid + ".queued")
    with S.lock(root / "state/.core-pack.lock"):
        # The archive, manifest and outbox survive crashes; never re-sign an existing package.
        if pdir.exists():
            manifest = S.load(pdir / "manifest.json")
            for name in FILES:
                raw = (pdir / name).read_bytes()
                if manifest["files"][name] != {"bytes": len(raw), "sha256": S.digest(raw)}:
                    raise ValueError("existing_package_changed")
        else:
            files = build_files(root, result, param)
            if any(not 0 < len(v) <= 1_000_000 for v in files.values()):
                raise ValueError("package_file_size")
            if signer is None:
                from cryptography.hazmat.primitives import serialization
                signer = serialization.load_pem_private_key((root / "handoff/keys/producer_ed25519.pem").read_bytes(), password=None)
            generated = datetime.now(timezone.utc)
            manifest = {"schema_version": 1, "producer_id": producer, "package_version": "r40-item-" + item,
                        "test": True, "strategy_class": result["strategy_class"],
                        "generated_at": C.rfc3339_z(generated), "expires_at": C.rfc3339_z(generated + timedelta(days=30)),
                        "files": {name: {"bytes": len(raw), "sha256": S.digest(raw)} for name, raw in files.items()}}
            manifest["signature"] = signer.sign(C.canonical_bytes(manifest)).hex()
            pdir.parent.mkdir(parents=True, exist_ok=True)
            stage = Path(tempfile.mkdtemp(prefix=pid + ".", dir=pdir.parent))
            for name, raw in files.items():
                (stage / name).write_bytes(raw)
            (stage / "manifest.json").write_bytes(encode(manifest))
            os.rename(stage, pdir)
        unsigned = {k: v for k, v in manifest.items() if k != "signature"}
        mh = S.digest(C.canonical_bytes(unsigned))
        archive = pdir.with_suffix(".zip")
        if not archive.exists():
            tmp = archive.with_suffix(".zip.part")
            with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
                for name in FILES + ("manifest.json",):
                    info = zipfile.ZipInfo(name, (2026, 1, 1, 0, 0, 0))
                    info.compress_type = zipfile.ZIP_DEFLATED
                    z.writestr(info, (pdir / name).read_bytes())
            os.replace(tmp, archive)
        with zipfile.ZipFile(archive) as z:
            if sorted(z.namelist()) != sorted(FILES + ("manifest.json",)):
                raise ValueError("existing_archive_members")
            if any(z.read(name) != (pdir/name).read_bytes() for name in FILES + ("manifest.json",)):
                raise ValueError("existing_archive_changed")
        if not outpath.exists():
            S.atomic(outpath, {"schema_version": 1, "package_id": pid, "zip": str(archive),
                     "archive_sha256": S.file_hash(archive), "manifest_sha256": mh,
                     "status": "QUEUED", "attempts": 0, "next_attempt_epoch": 0, "created_at": S.now()})
        # Research record is published only after immutable outbox exists.
        metrics, costs = result["main"].get("metrics", {}), result["cost2x"].get("metrics", {})
        rule = S.load(root/"freeze/rules.json")["keep_rules"]
        keep = (isinstance(metrics.get("trades"), int) and metrics["trades"] >= rule.get("min_trades", 20)
                and isinstance(metrics.get("Absolute profit"), (int,float)) and metrics["Absolute profit"] > rule.get("min_profit_total_abs_usdt", 0)
                and isinstance(metrics.get("Profit factor"), (int,float)) and metrics["Profit factor"] >= rule.get("min_profit_factor", 1.05)
                and isinstance(metrics.get("Absolute drawdown"), (int,float)) and metrics["Absolute drawdown"] <= rule.get("max_drawdown_abs_usdt", 50))
        record = {"classification": "RESEARCH_ITEM", "package_id": pid, "item": item,
                  "param_id": param, "stage": result["stage"], "timerange": result["timerange"],
                  "candidate_hash": result.get("candidate_hash"), "package_sha256": mh,
                  "test": True, "economic_qualification": "UNKNOWN", "at": S.now(),
                  "recorded_at_utc": S.now(), "verdict": "KEEP" if keep else "TEST",
                  "metrics": {"trades": metrics.get("trades", "UNKNOWN"),
                              "absolute_profit_usdt": metrics.get("Absolute profit", "UNKNOWN"),
                              "profit_factor": metrics.get("Profit factor", "UNKNOWN"),
                              "max_drawdown_usdt": metrics.get("Absolute drawdown", "UNKNOWN")},
                  "cost_2x": costs, "walk_forward_folds": result["walk_forward"],
                  "lookahead": "UNKNOWN", "recursive": "UNKNOWN", "engine_exit": result["main"]["exit_code"],
                  "wall_seconds_main": result["main"].get("wall_seconds"),
                  "manifest_idempotency_hash": mh, "package_zip": str(archive),
                  "package_zip_bytes": archive.stat().st_size, "upload_status": "QUEUED"}
        S.append_once(root / "records/qfthin_research.jsonl", record, "package_id", pid)
        return S.load(outpath)


def upload_once(root=ROOT):
    """At most one existing r40 outbox per call; all network failure remains here."""
    from refresh_hub_status import HUB, opener
    root = Path(root)
    control = S.control(root)
    if control["pause_upload"]:
        return {"state": "UPLOAD_PAUSED"}
    with S.lock(root / "state/.core-upload.lock", wait=False):
        for path in sorted((root / "outbox").glob("*.queued")):
            row = S.load(path)
            if row.get("schema_version") != 1 or not row.get("manifest_sha256"):
                continue  # preserve legacy outbox; no implicit re-signing or migration
            if row["status"] in ("VERIFIED", "DRYRUN", "LIVE", "REJECTED", "NEEDS_REPAIR"):
                continue
            if row.get("next_attempt_epoch", 0) > time.time():
                continue
            archive = Path(row["zip"])
            if archive.parent.resolve() != (root / "packages").resolve() or not archive.is_file() or S.file_hash(archive) != row["archive_sha256"]:
                raise ValueError("outbox_archive_identity")
            if archive.stat().st_size > 4_000_000:
                raise ValueError("outbox_archive_size")
            req = urllib.request.Request(HUB + "/api/research/package", data=archive.read_bytes(), method="POST", headers={"Content-Type": "application/zip"})
            try:
                with opener().open(req, timeout=20) as response:
                    raw = response.read(50001)
                    if len(raw) > 50000:
                        raise ValueError("receipt_size")
                    receipt = json.loads(raw)
                if not receipt.get("receipt_id") or receipt.get("status") not in ("RECEIVED", "VERIFIED", "DRYRUN", "LIVE", "REJECTED"):
                    raise ValueError("receipt_schema")
                rh = receipt.get("package_sha256", receipt.get("manifest_sha256", receipt.get("digest")))
                if rh is not None and rh != row["manifest_sha256"]:
                    raise ValueError("receipt_identity")
                row.update(status=receipt["status"], receipt=receipt, received_at=S.now(), attempts=row.get("attempts", 0)+1, next_attempt_epoch=int(time.time()+60))
            except Exception as exc:
                code = exc.code if isinstance(exc, urllib.error.HTTPError) else None
                fault = str(code) if code is not None else type(exc).__name__
                repeats = row.get("same_error_count", 0)+1 if row.get("last_error") == fault else 1
                row.update(status="NEEDS_REPAIR" if repeats >= 2 and code in (400, 401, 403, 422) else "RETRY",
                           last_error=fault, same_error_count=repeats, attempts=row.get("attempts", 0)+1,
                           next_attempt_epoch=int(time.time()+min(3600, 30*2**min(row.get("attempts", 0), 7))))
            S.atomic(path, row)
            return {"state": row["status"], "package_sha256": row["manifest_sha256"]}
        return {"state": "NO_DUE_OUTBOX"}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=str(ROOT))
    ap.add_argument("--items", nargs="*", default=[])
    ap.add_argument("--upload-once", action="store_true")
    a = ap.parse_args()
    try:
        if a.upload_once:
            print(S.canonical(upload_once(a.root)).decode())
        elif a.items:
            for spec in a.items:
                item, param = spec.split(":")
                row = package(Path(a.root), item, param)
                print("PACKAGED", item, row["manifest_sha256"])
        else:
            raise ValueError("items_required")
        return 0
    except Exception as exc:
        print("pack_error", type(exc).__name__)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
