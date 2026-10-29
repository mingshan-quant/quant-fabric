"""Render the migration current view, report and board from one sourced snapshot.

This renderer never polls a host or changes a ledger. Publishing and production
adoption require separate authenticated readback; generated views are evidence
consumers, not evidence of a successful migration.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import re

CURRENT_LIMIT = 3000
START_LIMIT = 2000
CAPACITY_LIMITS = {"results": 4096, "transports": 8192, "bytes": 8_000_000}
GIT = "https://github.com/aba415319ming/quant-fabric/blob/main/"
CURRENT = "https://drive.google.com/file/d/1qsrLm6tpgKmN-vxbxAIKIu2fqib5U1bl/view"
RECORD = "https://drive.google.com/file/d/1SR8lu9WQPY_FmWORr02Z9kGjUD7Afavr/view"


def validate(s):
    if s.get("schema") != "qf.r53.status.v1":
        raise ValueError("status_schema")
    times = {}
    for key in ("as_of", "source_at"):
        value = datetime.fromisoformat(s[key].replace("Z", "+00:00"))
        if value.utcoffset() is None:
            raise ValueError("aware_time_required")
        times[key] = value
    if times["source_at"] > times["as_of"]:
        raise ValueError("source_time_after_projection")
    if not isinstance(s["revision"], str) or not s["revision"]:
        raise ValueError("revision_required")
    if type(s["accepted"]) is not int or not 0 <= s["accepted"] <= 5:
        raise ValueError("acceptance_count")
    if len(s["plain_lines"]) != 6 or any("\n" in x for x in s["plain_lines"]):
        raise ValueError("six_plain_lines_required")
    for section in ("current_cards", "before_after", "research_capacity", "hub_business", "knowledge"):
        if not s[section] or any(len(row) != 3 for row in s[section]):
            raise ValueError("sourced_three_column_rows_required")
    if not s["first_breakpoint"] or not s["next_action"] or not s["sources"]:
        raise ValueError("missing_breakpoint_or_source")
    if set(s["capacity"]) != set(CAPACITY_LIMITS) or any(
            x is not None and (type(x) is not int or x < 0) for x in s["capacity"].values()):
        raise ValueError("capacity_unknown_or_nonnegative_count_required")
    return s


def table(rows):
    def cell(x):
        return str(x).replace("|", "／").replace("\n", " ")
    return "|项目|状态|依据／缺口|\n|---|---|---|\n" + "\n".join(
        "|" + "|".join(cell(x) for x in row) + "|" for row in rows)


def render_current(s):
    validate(s)
    lines = list(s["plain_lines"])
    # Acceptance, numeric capacity and source time have one representation in
    # the input. Narrative text cannot silently override these shared facts.
    lines[0] = f"迁移交付{s['accepted']}/5，业务闭环{s['business_loop']}；{s['window']}。"
    lines[3] = "Hub结果" + _usage(s, "results") + "；新上传和并发先等容量收口。"
    source_jst = datetime.fromisoformat(s["source_at"].replace("Z", "+00:00")).astimezone(timezone(timedelta(hours=9)))
    lines[5] = "源观测日本时间" + source_jst.strftime("%m/%d %H:%M") + "；" + s["cloud_state"] + "。"
    out = "\n".join(lines) + "\n\n"
    out += table(s["current_cards"]) + "\n\n"
    out += "首阻：" + s["first_breakpoint"] + "\n"
    out += "下一步：" + s["next_action"] + "\n"
    out += "收件箱：" + s["inbox"] + "\n\n"
    out += f"[原证与Owner原话]({RECORD}) · [唯一入口]({GIT}AGENTS.md) · [工位]({GIT}PIPELINE.md)\n"
    if len(out.encode("utf-8")) > CURRENT_LIMIT:
        raise ValueError("current_exceeds_3000_bytes")
    if re.search(r"(?<![0-9a-f])[0-9a-f]{64}(?![0-9a-f])", out):
        raise ValueError("long_hash_in_current_view")
    if re.search(r"(?:/Users/|/opt/|[A-Z]:\\|\bPID\s*[:=]?\s*\d)", out):
        raise ValueError("machine_detail_in_current_view")
    return out


def _usage(s, key):
    n, cap = s["capacity"][key], CAPACITY_LIMITS[key]
    return "UNKNOWN" if n is None else f"{n}/{cap}（{100*n/cap:.1f}%）"


def hub_rows(s):
    names = {"轻量结果", "传输", "保留字节"}
    rows = [[name, _usage(s, key), "全局固定上限；原证源时刻不随刷新变动"]
            for name, key in (("轻量结果", "results"), ("传输", "transports"), ("保留字节", "bytes"))]
    return rows + [r for r in s["hub_business"] if r[0] not in names]


def render_start():
    out = ("# 00｜从这里续接\n\n"
           f"AI唯一入口：[AGENTS]({GIT}AGENTS.md)。续接口令：按AGENTS.md续接quant-fabric。\n\n"
           f"当前状态只读：[02]({CURRENT})。先核原账、在途与未知调用，再按现行Owner载荷续接；历史记录不能替代当前原证。\n")
    if len(out.encode("utf-8")) > START_LIMIT:
        raise ValueError("start_exceeds_2000_bytes")
    return out


def render_report(s):
    validate(s)
    out = (f"迁移交付{s['accepted']}/5｜一楼{s['original_acceptance']}｜业务闭环{s['business_loop']}｜"
           f"{s['model']} / {s['raw_effort']}\n\n"
           f"as_of：{s['as_of']}；source_at：{s['source_at']}；window：{s['window']}；revision：{s['revision']}。\n\n")
    for key, name in (("before_after", "前后对比"), ("research_capacity", "研究产能"),
                      ("hub_business", "中枢业务"), ("knowledge", "知识与发布")):
        out += name + "\n\n" + table(hub_rows(s) if key == "hub_business" else s[key]) + "\n\n"
    out += "首断点：" + s["first_breakpoint"] + "\n\n下一步：" + s["next_action"] + "\n\n"
    out += "原证：\n\n" + "\n".join("- " + x for x in s["sources"]) + "\n"
    return out


def render_board(s):
    validate(s)
    result = {key: s[key] for key in ("schema", "as_of", "source_at", "window", "revision",
            "accepted", "business_loop", "current_cards", "before_after", "research_capacity",
            "hub_business", "knowledge", "first_breakpoint", "next_action", "sources")}
    result["hub_business"] = hub_rows(s)
    return result


def main():
    p = argparse.ArgumentParser()
    p.add_argument("snapshot", type=Path)
    p.add_argument("out", type=Path)
    args = p.parse_args()
    s = validate(json.loads(args.snapshot.read_text(encoding="utf-8")))
    # All renderers validate before creating any publication candidate.
    views = {"02.md": render_current(s), "00.md": render_start(),
             "report.md": render_report(s), "board.json": json.dumps(render_board(s), ensure_ascii=False, indent=2) + "\n"}
    args.out.mkdir(parents=True)
    for name, body in views.items():
        with (args.out / name).open("x", encoding="utf-8", newline="\n") as f:
            f.write(body)


if __name__ == "__main__":
    main()
