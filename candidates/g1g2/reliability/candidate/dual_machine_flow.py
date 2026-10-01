#!/usr/bin/env python3
"""Read-only: 双机是否真实互相相成运行？聚焦 task 闭环而非心跳。"""
import datetime
import glob
import json
import os
import secrets
import stat
import sys

OUT = "/tmp/dual_machine_flow.txt"


def _remove_if_present(path):
    try:
        os.unlink(path)
    except FileNotFoundError:
        pass


def main():
    pending = None
    stage = "invalidate_output"
    coverage_error = ()
    try:
        output_mode = None
        try:
            previous = os.stat(OUT, follow_symlinks=False)
            if stat.S_ISREG(previous.st_mode):
                output_mode = stat.S_IMODE(previous.st_mode)
        except FileNotFoundError:
            pass
        # Invalidate before dependency imports, reads, rendering, or delivery.
        _remove_if_present(OUT)

        stage = "helper_import"
        from r70_complete_tail import TailCoverageError, display_preview, tail
        coverage_error = TailCoverageError

        L = []

        def p(*a):
            L.append(" ".join(str(x) for x in a))

        def records(name, count):
            nonlocal stage
            stage = "tail:" + name
            lines = tail(os.path.join(base, name), count)
            for line in lines:
                stage = "parse_render:" + name
                yield json.loads(line)

        base = "/opt/quant-fabric/14_ledgers"
        p("=== 双机真实运行流 ===")
        p("time_utc:", datetime.datetime.utcnow().isoformat() + "Z")

        # 1. heartbeats tail (实时)
        p("\n### heartbeats.jsonl 尾部(实时源)")
        for o in records("heartbeats.jsonl", 3):
            p("- ts:", o.get("timestamp") or o.get("received_at"), "| ver:", o.get("worker_version"),
              "| pid:", o.get("runtime_pid"), "| started:", display_preview(o.get("process_started_at") or "", 19),
              "| task:", o.get("current_task") or "", "| claim:", o.get("current_claim_id") or "")

        # 2. tasks.jsonl tail (任务闭环: claimed/running/completed/failed)
        p("\n### tasks.jsonl 尾部(最近20条)")
        for o in records("tasks.jsonl", 20):
            p(f"- {display_preview(o.get('timestamp',''), 19)} | {display_preview(o.get('task_id',''), 50)} | {o.get('task_type','')} | {o.get('status') or o.get('event','')}")

        # 3. 最近 evidence 由谁产出 (executor/node)
        stage = "evidence"
        p("\n### evidence_index 尾部 executor 分布")
        files = sorted(glob.glob("/opt/quant-fabric/03_evidence/inbox/*.json"), key=os.path.getmtime, reverse=True)
        for f in files[:12]:
            try:
                with open(f, encoding="utf-8", errors="replace") as handle:
                    o = json.load(handle)
                node = o.get("node_id") or o.get("executor") or "?"
                tt = o.get("task_type") or o.get("task_id") or "?"
                p(f"- {display_preview(os.path.basename(f), 60)} | node={node} | type={display_preview(str(tt), 40)}")
            except Exception:
                p(f"- {display_preview(os.path.basename(f), 60)} | PARSE_ERR")

        # 4. results.jsonl tail
        p("\n### results.jsonl 尾部")
        for o in records("results.jsonl", 3):
            p("- ts:", display_preview(o.get('timestamp') or '', 19), "| node:", o.get('node_id'),
              "| task:", display_preview(str(o.get('task_id')), 40), "| ok:", o.get('status_ok'))

        stage = "owner_gate_import"
        sys.path.insert(0, "/opt/quant-fabric/10_scripts")
        from owner_attention_gate import should_deliver

        stage = "write_output"
        temporary = os.path.join(os.path.dirname(OUT),
                                 "." + os.path.basename(OUT) + "." + secrets.token_hex(16))
        # Exclusive creation retains the original new-file umask semantics.
        with open(temporary, "x", encoding="utf-8") as handle:
            pending = temporary
            handle.write("\n".join(L))
            handle.flush()
            if output_mode is not None:
                os.fchmod(handle.fileno(), output_mode)
        stage = "publish_output"
        os.replace(pending, OUT)
        pending = None

        stage = "owner_gate"
        message = "WROTE {} lines {}".format(OUT, len(L))
        if should_deliver("dual-machine-flow", message, "dual_machine_flow"):
            stage = "stdout_message"
            print(message)
        return 0
    except BaseException as error:
        # Also remove a just-published report if the gate or print path fails.
        cleanup_errors = []
        for label, path in (("out", OUT), ("temp", pending)):
            if path is not None:
                try:
                    _remove_if_present(path)
                except OSError as cleanup_error:
                    cleanup_errors.append("{}:{}:errno={}".format(
                        label, type(cleanup_error).__name__, cleanup_error.errno))
        out_state = "UNSAFE" if any(e.startswith("out:") for e in cleanup_errors) else "ABSENT"
        reason = (str(error) if isinstance(error, coverage_error)
                  else "{} errno={}".format(type(error).__name__, getattr(error, "errno", None)))
        print("DUAL_MACHINE_FLOW_FAILED stage={} reason={} out_state={} cleanup={}".format(
            stage, reason, out_state, ",".join(cleanup_errors) or "OK"), file=sys.stderr)
        return 130 if isinstance(error, KeyboardInterrupt) else 1


if __name__ == "__main__":
    sys.exit(main())
