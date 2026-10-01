#!/usr/bin/env python3
"""Replace the Hermes delivery observer's hard-coded memory with registry input."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path


PROMPT = """你是阿里云中枢 cloud-hub-01 / Hermes 的 Codex 交付观察器。只读事实，不修改代码、配置、任务或交易门。

唯一交付身份事实源：
- /opt/quant-fabric/14_ledgers/canonical_delivery_registry_state.json
- /opt/quant-fabric/14_ledgers/canonical_delivery_registry.jsonl

执行：
1. 读取 registry state；若缺失、initialized=false 或 generated_at 超过 2 小时，报告 DELIVERY_REGISTRY_STALE，禁止自行猜测已验收集合。
2. 只把 canonical_accepted 中的 exact delivery_identity 视为 canonical accepted。
3. legacy_duplicate_suppression_pending_revalidation 仅用于抑制历史重复上报；必须保持 canonical_revalidation_required=true，不得改写成新 canonical acceptance。
4. 仅当 new_unreviewed_count>0 时报告新 Codex 交付，并逐项给出 delivery_id、manifest_path、manifest_sha256、active_root_sha256、delivery_identity。
5. 同时只读最新 hard gates、strategy_family_candidate_state 与 evidence/factory 摘要；仅在 verified_positive、forward_candidate、live_small 变化，或出现新的 discovery pass 时上报。
6. 没有上述变化时保持静默。

禁止：硬编码 delivery ID；按文件名模糊匹配验收；因缺 pre-image 自动判定已验收或未验收；重跑任务；打开 forward/live/实盘；用聊天文字替代文件事实。"""


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--jobs", required=True)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    path = Path(args.jobs)
    before = path.read_bytes()
    payload = json.loads(before)
    jobs = payload.get("jobs") if isinstance(payload, dict) else None
    if not isinstance(jobs, list):
        raise SystemExit("jobs array missing")
    matches = [row for row in jobs if row.get("name") == "codex-window-and-delivery-observer"]
    if len(matches) != 1:
        raise SystemExit(f"expected one delivery observer, found {len(matches)}")
    matches[0]["prompt"] = PROMPT
    after = (json.dumps(payload, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    if args.apply:
        temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
        temporary.write_bytes(after)
        os.replace(temporary, path)
    print(json.dumps({
        "jobs_path": str(path),
        "observer_id": matches[0].get("id"),
        "before_sha256": sha(before),
        "after_sha256": sha(after),
        "changed": before != after,
        "applied": args.apply,
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
