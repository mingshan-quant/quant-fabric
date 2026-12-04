#!/usr/bin/env python3
"""Frozen-text witnesses; not a production execution test."""
from pathlib import Path
import hashlib
import json
import difflib

ROOT = Path(__file__).resolve().parent
manifest = json.loads((ROOT / "source_manifest.json").read_text())
for row in manifest["sources"]:
    raw = (ROOT / "originals" / row["file"]).read_bytes()
    # apply_patch adds a final newline; original API content can already include it.
    options = [raw, raw[:-1] if raw.endswith(b"\n") else raw]
    def git_blob(x):
        return hashlib.sha1(b"blob " + str(len(x)).encode() + b"\0" + x).hexdigest()
    assert any(git_blob(x) == row["blob_sha"] for x in options), row["file"]
print("PASS: all frozen source snapshots match fetched Git blob SHAs")

old = (ROOT / "originals" / "old_CLAUDE_AUDIT.md").read_text().splitlines(True)
head = (ROOT / "originals" / "head_CLAUDE_AUDIT.md").read_text().splitlines(True)
print("".join(difflib.unified_diff(old, head, fromfile="ae0e2599", tofile=manifest["head"], n=1)))

h = "".join(head)
a = (ROOT / "originals" / "base_AGENTS.md").read_text()
s = (ROOT / "originals" / "base_SOP.md").read_text()
assert "先读GPT定时席上一帖" in h
assert "初判先冻结留原文，本席再读别席" in h
assert "与本节冲突时以本节为准" in h
assert "同一首断连续两轮无进展" in h
assert "按下文\"硬期限\"写超期并给换法" in h
assert "自然标签成熟、推进中在途及有解除条件的有效等待除外" in s
assert "本席open PR的新审查与评论每轮必读，当轮修订" in h
assert "基线对至少两个替代" in h
assert "先由只读目标与原件的隔离上下文" in a
print("PASS: all cited conflict clauses are present")

witnesses = []
trace = ["read_originals", "read_peer_conclusion", "freeze_independent_judgment"]
witnesses.append({
    "case": "C1", "trace": trace,
    "upper_rule_order_satisfied": trace.index("freeze_independent_judgment") < trace.index("read_peer_conclusion"),
    "issue": "literal read-peer-first trace violates the required independent-freeze order"
})
state = {"same_first_break": True, "rounds_no_progress": 2, "valid_wait": True, "hard_deadline": None}
witnesses.append({
    "case": "C2", "state": state,
    "S19_change_route": state["rounds_no_progress"] >= 2 and not state["valid_wait"],
    "section0_literal_change_route": state["same_first_break"] and state["rounds_no_progress"] >= 2,
    "real_hard_deadline_overdue": False,
    "issue": "strict section0 reading conflicts; incorporating S19 would resolve only by adding the missing qualification"
})
state = {"main_delta": False, "own_pr_fix_ready": True, "adequate_alternatives": 1}
witnesses.append({
    "case": "C3", "state": state,
    "existing_duty": "revise own PR this round",
    "section0_closed_action_list": ["review Main delta", "baseline against at least two alternatives"],
    "issue": "own repair requires a broad reading beyond the listed alternatives; fixed quota adds an unnecessary candidate"
})
for item in witnesses:
    print(json.dumps(item, ensure_ascii=False))
print("LIMIT: these are explicit textual-conflict witnesses, not observed model or production behavior.")

