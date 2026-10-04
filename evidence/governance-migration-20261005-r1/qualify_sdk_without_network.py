"""Installed Hermes/HTTPX qualification with an explicit fake provider boundary.

No real key, network, kernel/Registry write or grant. One isolated process per case.
"""
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import sys
from datetime import datetime, timezone


def load(name, path, expected):
    path = Path(path)
    if hashlib.sha256(path.read_bytes()).hexdigest() != expected:
        raise RuntimeError("source_pin:" + name)
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--sdk", required=True)
    p.add_argument("--guard", required=True)
    p.add_argument("--installation", required=True)
    p.add_argument("--directory", required=True)
    p.add_argument("--case", choices=["stop", "length"], required=True)
    a = p.parse_args()
    directory = Path(a.directory).resolve()
    directory.mkdir(exist_ok=False)
    sdk = load("qualified_sdk", a.sdk,
               "d350a4d813cb391da7432c5d141d61ca7094467dfc69ea9fe71c57648a8450ee")
    budget = load("qualified_guard", a.guard,
                  "952ae70615e4021923846d95048a981fa2ef81308c69bab121e4f1b37e3d6903")
    installation = Path(a.installation).resolve()
    agent_source = installation / "run_agent.py"
    agent_sha = hashlib.sha256(agent_source.read_bytes()).hexdigest()
    if agent_sha != "244da863d3c21591a3b5326dc14c2962d4e31131dda52df628502cd9fcbfea33":
        raise RuntimeError("installed_agent_pin")
    os.environ["HERMES_HOME"] = str(directory)
    os.environ["HERMES_SESSION_SOURCE"] = "tool"
    os.environ["DEEPSEEK_API_KEY"] = "SYNTHETIC_NOT_A_CREDENTIAL"
    sys.path.insert(0, str(installation))
    import httpx
    transport_requests = []

    def fake_transport(transport, request):
        body = json.loads(request.read())
        transport_requests.append({"body_sha256": hashlib.sha256(request.read()).hexdigest(),
                                   "stream": body.get("stream", False),
                                   "synthetic_provider_response": True})
        choice = {"index": 0, "message": {"role": "assistant", "content": "SYNTHETIC_BOUNDARY_ONLY"},
                  "finish_reason": a.case}
        if body.get("stream"):
            chunks = []
            for delta, reason in [({"role": "assistant", "content": "SYNTHETIC_BOUNDARY_ONLY"}, None),
                                  ({}, a.case)]:
                chunks.append("data: " + json.dumps({"id": "SYNTHETIC", "object": "chat.completion.chunk",
                              "created": 0, "model": "deepseek-flash",
                              "choices": [{"index": 0, "delta": delta, "finish_reason": reason}]}) + "\n\n")
            chunks.append("data: [DONE]\n\n")
            return httpx.Response(200, request=request, headers={"content-type": "text/event-stream"},
                                  stream=httpx.ByteStream("".join(chunks).encode()))
        return httpx.Response(200, request=request, json={"id": "SYNTHETIC", "object": "chat.completion",
                              "created": 0, "model": "deepseek-flash", "choices": [choice],
                              "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2}})

    # Exact installed HTTPTransport type, with the network boundary replaced.
    httpx.HTTPTransport.handle_request = fake_transport
    data = b"Return only SYNTHETIC_BOUNDARY_ONLY. This is an isolated runtime interface test, not governance."
    marker = "GOVERNANCE_REQUEST_SHA256:" + hashlib.sha256(data).hexdigest()
    guard = budget.BudgetGuard(directory, marker, maximum=1)
    guard.install()
    observations = sdk.observe_provider(httpx, directory)
    import run_agent
    if Path(run_agent.__file__).resolve() != agent_source.resolve():
        raise RuntimeError("loaded_agent_path_mismatch")
    AIAgent = run_agent.AIAgent
    caps = {"model": "deepseek-flash", "output_tokens": 8192, "seconds": 30}
    event, code = sdk.run_sdk(AIAgent, caps, "high", data, marker, "SYNTHETIC_NO_PRODUCTION_TASK",
                              directory, directory, {"SYNTHETIC": True}, {"SYNTHETIC": True}, observations, guard)
    summary = {"observed_at_utc": datetime.now(timezone.utc).isoformat(), "case": a.case,
               "installed_hermes_sha256": agent_sha, "httpx_version": httpx.__version__,
               "provider_network_calls": 0, "synthetic_transport_requests": transport_requests,
               "guard_reservations": guard.sent, "observations": observations,
               "normalized_native_event": event, "normalized_exit_code": code,
               "financial_authority": False, "canonical_or_economic_effect": False,
               "actual_cost_status": "NOT_A_REAL_PROVIDER_CALL"}
    sdk.save(directory / "qualification-summary.json", summary)
    print(json.dumps(summary))
    return 0 if len(transport_requests) == 1 and observations == [a.case] and (code == 0 if a.case == "stop" else code == 2) else 2


if __name__ == "__main__":
    raise SystemExit(main())
