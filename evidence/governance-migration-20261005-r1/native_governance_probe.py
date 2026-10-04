"""One bounded, tool-free run of the installed Hermes; never an acceptance signer."""

import argparse
import hashlib
import json
import os
import sys
import faulthandler
from datetime import datetime, timezone
from pathlib import Path


def save(path, value):
    data = json.dumps(value, ensure_ascii=False, indent=2) + "\n"
    with path.open("x", encoding="utf-8") as handle:
        handle.write(data)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--inspect-request", action="store_true")
    parser.add_argument("--reasoning-effort", choices=["high", "max"])
    parser.add_argument("--directory", type=Path, required=True)
    args = parser.parse_args()
    directory = args.directory.resolve()
    request = (directory / "HERMES_GOVERNANCE_REQUEST.md").read_bytes()
    request_hash = hashlib.sha256(request).hexdigest()
    marker = "GOVERNANCE_REQUEST_SHA256:" + request_hash
    from outbound_budget import BudgetGuard, BudgetInspectionComplete

    guard = BudgetGuard(directory, marker, inspect_only=args.inspect_request)
    guard.install()
    root = Path("/opt/quant-fabric")
    home = root / "09_configs/hermes"
    installation = (root / "06_services/hermes/hermes-agent").resolve()
    os.environ["HERMES_HOME"] = str(home)
    os.environ["HERMES_SESSION_SOURCE"] = "tool"
    sys.path.insert(0, str(installation))
    from dotenv import load_dotenv

    load_dotenv(home / ".env", override=False)
    from hermes_cli.config import load_config_readonly
    from run_agent import AIAgent

    config = load_config_readonly()
    model = config["model"]
    if isinstance(model, dict):
        model = model.get("default") or model.get("model")
    if model != "deepseek-flash":
        raise RuntimeError("Unqualified model/price identity changed")
    agent = AIAgent(
        model=model,
        provider="deepseek",
        requested_provider="deepseek",
        api_key=os.environ.get("DEEPSEEK_API_KEY"),
        base_url="https://api.deepseek.com",
        enabled_toolsets=[],
        max_iterations=1,
        max_tokens=8192,
        run_budget_seconds=150,
        platform="cli",
        cwd=str(root),
        reasoning_config={"effort": args.reasoning_effort or config["agent"].get("reasoning_effort")},
        load_soul_identity=True,
        skip_background_review=True,
        quiet_mode=True,
    )
    try:
        if agent.tools:
            raise RuntimeError("Tool-free contract violated; provider not called")
        if agent._api_max_retries > 3:
            raise RuntimeError("Retry ceiling changed; provider not called")
        receipt = {
            "observed_at_utc": datetime.now(timezone.utc).isoformat(),
            "installation": str(installation),
            "model": model,
            "reasoning_config": agent.reasoning_config,
            "session_id": agent.session_id,
            "request_sha256": request_hash,
            "source_identities": {
                str(p): hashlib.sha256(p.read_bytes()).hexdigest()
                for p in [
                    Path(__file__), directory / "outbound_budget.py",
                    home / "config.yaml", installation / "run_agent.py",
                    root / "00_root_seed/current_root_package.json",
                    root / "00_root_seed/distributed_quant_self_operating_root_v9.txt",
                ]
            },
            "tool_count": len(agent.tools),
            "max_iterations": 1,
            "max_output_tokens": 8192,
            "api_retry_limit": agent._api_max_retries,
            "run_budget_seconds": 150,
            "approval_config_unchanged": True,
            "engineering_acceptance": False,
            "machine_grant": False,
            "economic_dispatch": False,
            "pricing_source": "https://api-docs.deepseek.com/zh-cn/quick_start/pricing/",
            "maximum_actual_outbound_requests": 1,
            "conservative_cny_ceiling": 2.07,
            "ceiling_basis": "One actual outbound request including all primary/recovery/summary paths. Model input <=1M tokens*2 CNY + output including reasoning <=8192*8/1M CNY = 2.065536 CNY. Unbound aux, async, fallback and other sockets fail closed.",
        }
        if not args.execute and not args.inspect_request:
            print(json.dumps(receipt, ensure_ascii=False))
            return
        start_name = "inspection-start.json" if args.inspect_request else "native-start.json"
        save(directory / start_name, receipt)
        trace = (directory / "preparation-stack.log").open("a", encoding="utf-8")
        faulthandler.dump_traceback_later(20, repeat=True, file=trace)
        try:
            result = agent.run_conversation(
                request.decode("utf-8") + "\n" + marker,
                task_id="onsite-governance-migration-20261005-r1",
            )
        except Exception as error:
            result = {"status": "failed", "error_type": type(error).__name__}
        except BudgetInspectionComplete:
            result = {"status": "INSPECTED_NO_PROVIDER_SEND"}
        finally:
            faulthandler.cancel_dump_traceback_later()
            trace.close()
        result_name = "inspection-result.json" if args.inspect_request else "native-result.json"
        save(directory / result_name, {
            "completed_at_utc": datetime.now(timezone.utc).isoformat(),
            "session_id": agent.session_id,
            "result": result,
            "actual_outbound_requests": guard.sent,
            "grant_effective": False,
            "acceptance_signed": False,
        })
        if args.execute and not result.get("completed", False):
            raise SystemExit(2)
    finally:
        agent.close()


if __name__ == "__main__":
    main()
