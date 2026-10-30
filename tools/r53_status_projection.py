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
REPORT_LIMIT = 50_000
BOARD_LIMIT = 50_000
CAPACITY_LIMITS = {"results": 4096, "transports": 8192, "bytes": 8_000_000}
GIT = "https://github.com/aba415319ming/quant-fabric/blob/main/"
CURRENT = "https://drive.google.com/file/d/1qsrLm6tpgKmN-vxbxAIKIu2fqib5U1bl/view"
RECORD = "https://drive.google.com/file/d/1SR8lu9WQPY_FmWORr02Z9kGjUD7Afavr/view"


def validate(s):
    if s.get("schema") != "qf.r53.status.v2":
        raise ValueError("status_schema")
    times = {}
    for key in ("as_of", "source_at"):
        value = datetime.fromisoformat(s[key].replace("Z", "+00:00"))
        if value.utcoffset() is None:
            raise ValueError("aware_time_required")
        times[key] = value
    if times["source_at"] > times["as_of"]:
        raise ValueError("source_time_after_projection")
    started = datetime.fromisoformat(s["breakpoint_started_at"].replace("Z", "+00:00"))
    if started.utcoffset() is None or started > times["as_of"]:
        raise ValueError("breakpoint_time_after_projection")
    if not isinstance(s["revision"], str) or not re.fullmatch(r"[A-Za-z0-9_.:-]{1,48}", s["revision"]):
        raise ValueError("revision_required")
    if type(s["accepted"]) is not int or not 0 <= s["accepted"] <= 5:
        raise ValueError("acceptance_count")
    if ("plain_lines" in s or set(s["narrative"]) != {"decision", "research", "export"}
            or any(type(x) is not str or "\n" in x for x in s["narrative"].values())):
        raise ValueError("three_narrative_lines_required")
    for section in ("current_cards", "before_after", "research_capacity", "hub_business", "knowledge"):
        if not s[section] or any(len(row) != 3 for row in s[section]):
            raise ValueError("sourced_three_column_rows_required")
    if not s["first_breakpoint"] or not s["next_action"] or not s["sources"]:
        raise ValueError("missing_breakpoint_or_source")
    if set(s["capacity"]) != set(CAPACITY_LIMITS) or any(
            x is not None and (type(x) is not int or x < 0) for x in s["capacity"].values()):
        raise ValueError("capacity_unknown_or_nonnegative_count_required")
    if (type(s["simulation_slots"]) is not int or s["simulation_slots"] != 1
            or (s["simulation_occupant"] is not None and type(s["simulation_occupant"]) is not str)):
        raise ValueError("single_simulation_slot_required")
    for key in ("capacity_7d", "cloud_evidence"):
        value = sourced_fact(s, key)
        if (set(value) != {"state", "source"} or value["state"] not in ("VERIFIED", "NOT_VERIFIED", "UNKNOWN")
                or not isinstance(value["source"], str) or not value["source"]
                or (value["state"] == "VERIFIED" and value["source"] == "UNKNOWN")):
            raise ValueError("sourced_gate_fact_required")
    return s


def sourced_fact(s, key):
    value = s.get(key, {"state": "UNKNOWN", "source": "UNKNOWN"})
    if not isinstance(value, dict):
        raise ValueError("sourced_gate_fact_required")
    return value


def capacity_gate(s):
    counts = s["capacity"]
    if any(counts[k] is not None and counts[k] > cap for k, cap in CAPACITY_LIMITS.items()):
        return "全局容量超限；禁止新上传和生产并发"
    if any(counts[k] == cap for k, cap in CAPACITY_LIMITS.items()):
        return "全局容量已满；禁止新上传和生产并发"
    state = sourced_fact(s, "capacity_7d")["state"]
    label = {"VERIFIED": "已验", "NOT_VERIFIED": "未验", "UNKNOWN": "UNKNOWN"}[state]
    ready = state == "VERIFIED" and all(x is not None for x in counts.values())
    alert = "；全局计数≥80%告警" if any(
        counts[k] is not None and counts[k] >= .8 * cap for k, cap in CAPACITY_LIMITS.items()) else ""
    return "七天余量" + label + ("；门槛已验" if ready else "；门槛未通过") + alert


def table(rows):
    def cell(x):
        return str(x).replace("|", "／").replace("\n", " ")
    return "|项目|状态|依据／缺口|\n|---|---|---|\n" + "\n".join(
        "|" + "|".join(cell(x) for x in row) + "|" for row in rows)


def render_current(s):
    validate(s)
    n = s["narrative"]
    lines = [f"迁移交付{s['accepted']}/5，业务闭环{s['business_loop']}；{s['window']}。",
             n["decision"], n["research"], "Hub结果" + _usage(s, "results") + "；" + capacity_gate(s) + "。", n["export"]]
    source_jst = datetime.fromisoformat(s["source_at"].replace("Z", "+00:00")).astimezone(timezone(timedelta(hours=9)))
    as_of_jst = datetime.fromisoformat(s["as_of"].replace("Z", "+00:00")).astimezone(timezone(timedelta(hours=9)))
    lines.append("日本时间：源" + source_jst.strftime("%m/%d %H:%M") + "，生成" + as_of_jst.strftime("%m/%d %H:%M") + "；版" + s["revision"] + "；" + freshness(s) + "。")
    out = "\n".join(lines) + "\n\n"
    out += table(current_rows(s)) + "\n\n"
    out += "首阻：" + breakpoint_text(s) + "\n"
    out += "下一步：" + s["next_action"] + "\n"
    out += "收件箱：" + s["inbox"] + "\n\n"
    out += f"[原证与Owner原话]({RECORD}) · [唯一入口]({GIT}AGENTS.md) · [工位]({GIT}PIPELINE.md)\n"
    if len(out.encode("utf-8")) > CURRENT_LIMIT:
        raise ValueError("current_exceeds_3000_bytes")
    prose = re.sub(r"https://[^\s)]+", "", out)
    if re.search(r"[0-9a-fA-F]{32,}", prose):
        raise ValueError("long_hash_in_current_view")
    if re.search(r"(?<![\w/])/(?:Users|opt|var|root|home|private|etc|tmp|proc|sys|Library|Volumes|mnt|srv|data)(?:/|\b)|[A-Za-z]:[\\/]|\bPID\s*[:=]?\s*\d|\b(?:received|working|runtime|executor|producer|core)/[^\s|]+|\b(?:\d{1,3}\.){3}\d{1,3}\b|\b[\w.-]+@[\w.-]+:\d{1,5}\b", prose):
        raise ValueError("machine_detail_in_current_view")
    return out


def _usage(s, key):
    n, cap = s["capacity"][key], CAPACITY_LIMITS[key]
    if n is None:
        return "UNKNOWN"
    return f"{n}/{cap}（{100*n/cap:.1f}%）" + (" 超限告警" if n > cap else " 告警≥80%" if n >= .8*cap else "")


def freshness(s):
    stamp = lambda x: datetime.fromisoformat(x.replace("Z", "+00:00"))
    age = (stamp(s["as_of"]) - stamp(s["source_at"])).total_seconds()
    return "陈旧待核；不覆盖未解除故障" if age > 7200 else "源时刻独立保留"


def breakpoint_text(s):
    stamp = lambda x: datetime.fromisoformat(x.replace("Z", "+00:00"))
    minutes = int((stamp(s["as_of"]) - stamp(s["breakpoint_started_at"])).total_seconds() // 60)
    return s["first_breakpoint"] + f"；停留{minutes}分钟"


def slot_row(s):
    return ["模拟槽", "1；占用者" + (s["simulation_occupant"] or "UNKNOWN"), s["simulation_source"]]


def current_rows(s):
    rows = s["current_cards"] + [slot_row(s)]
    # The legacy cloud_state display field cannot override sourced evidence.
    for name, key in (("七天余量", "capacity_7d"), ("云切片", "cloud_evidence")):
        fact = sourced_fact(s, key)
        rows.append([name, fact["state"], fact["source"]])
    return rows


def hub_rows(s):
    names = {"轻量结果", "传输", "保留字节", "模拟槽"}
    rows = [[name, _usage(s, key), "全局固定上限；原证源时刻不随刷新变动"]
            for name, key in (("轻量结果", "results"), ("传输", "transports"), ("保留字节", "bytes"))]
    return rows + [slot_row(s)] + [r for r in s["hub_business"] if r[0] not in names]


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
           f"as_of：{s['as_of']}；source_at：{s['source_at']}；window：{s['window']}；revision：{s['revision']}；{freshness(s)}。\n\n")
    out += "当前状态\n\n" + table(current_rows(s)) + "\n\n"
    for key, name in (("before_after", "前后对比"), ("research_capacity", "研究产能"),
                      ("hub_business", "中枢业务"), ("knowledge", "知识与发布")):
        out += name + "\n\n" + table(hub_rows(s) if key == "hub_business" else s[key]) + "\n\n"
    out += "首断点：" + breakpoint_text(s) + "\n\n下一步：" + s["next_action"] + "\n\n"
    out += "原证：\n\n" + "\n".join("- " + x for x in s["sources"]) + "\n"
    out += "容量门槛：" + capacity_gate(s) + "\n"
    if len(out.encode("utf-8")) > REPORT_LIMIT:
        raise ValueError("report_exceeds_50000_bytes")
    return out


def render_board(s):
    validate(s)
    result = {key: s[key] for key in ("schema", "as_of", "source_at", "window", "revision",
            "accepted", "business_loop", "current_cards", "before_after", "research_capacity",
            "hub_business", "knowledge", "first_breakpoint", "next_action", "sources")}
    result["hub_business"] = hub_rows(s)
    result["freshness"] = freshness(s)
    result["first_breakpoint"] = breakpoint_text(s)
    result["breakpoint_started_at"] = s["breakpoint_started_at"]
    result["capacity_7d"] = sourced_fact(s, "capacity_7d")
    result["cloud_evidence"] = sourced_fact(s, "cloud_evidence")
    result["capacity_gate"] = capacity_gate(s)
    if len(json.dumps(result, ensure_ascii=False).encode("utf-8")) > BOARD_LIMIT:
        raise ValueError("board_exceeds_50000_bytes")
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
    if len(views["board.json"].encode("utf-8")) > BOARD_LIMIT:
        raise ValueError("board_exceeds_50000_bytes")
    args.out.mkdir(parents=True)
    for name, body in views.items():
        with (args.out / name).open("x", encoding="utf-8", newline="\n") as f:
            f.write(body)


if __name__ == "__main__":
    main()
