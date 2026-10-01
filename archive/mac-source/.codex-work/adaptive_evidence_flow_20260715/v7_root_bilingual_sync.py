#!/usr/bin/env python3
"""Generate and verify the non-canonical V7 bilingual review mirror."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(os.environ.get("QF_ROOT", "/opt/quant-fabric"))
ROOT_SEED = ROOT / "00_root_seed"
CANONICAL = ROOT_SEED / "distributed_quant_self_operating_root_v7.txt"
CANONICAL_RUNTIME_PATH = str(CANONICAL)
POINTER = ROOT_SEED / "current_root_package.json"
POINTER_TEXT = ROOT_SEED / "current_root_package.txt"
MIRROR = ROOT_SEED / "distributed_quant_self_operating_root_v7.bilingual.zh-CN.txt"
STATE = ROOT / "04_reports" / "v7_root_bilingual_sync_latest.json"
EXPECTED_SOURCE_SHA256 = "af5e176d9ee2dad5b3890c13b30c6ef1ab063683310a7fd6672438c3e532ab5b"
PROTECTED = (
    "research_only",
    "WAIT_WITH_REASON",
    "FORBIDDEN",
    "verified_positive",
    "forward_candidate",
    "live_small",
)


SECTION_ZH: dict[str, tuple[str, str]] = {
    "ROOT_AUTHORITY": ("根包权威与唯一事实源", "唯一权威指针是 current_root_package.json，唯一 active canonical root 是英文机器契约。中英对照文件只供明山审议，不得成为第二个事实源。镜像逐节嵌入英文原文，并保留所有受保护字面量。"),
    "MISSION": ("使命", "每单位计算小时只追求更多相互独立、扣除费用后仍有价值的证据。手段必须可证伪、可复现、使用独立验证窗并明确成本风险；没有高信息候选时，正确动作是 WAIT_WITH_REASON。"),
    "HARD_BOUNDARY": ("硬边界", "所有研究保持 research_only；部署、forward dry-run、live_small 和真实交易均不能由本根包自动授权。资金、密钥和交易授权边界不变，秘密不得打印、复制或被研究器官修改。"),
    "FACT_PRECEDENCE": ("事实优先级", "P0 运行事实高于 P1 吸收与裁决账本，P1 高于 P2 工程证明，以上均高于根包文字与历史材料。dashboard 和 report 只是视图，不能创造事实。"),
    "MARKET_UNIVERSE": ("市场宇宙", "正式范围仅包含 Binance USDT-M Futures 永续的 BNB、BTC、ETH 三个 USDT 合约。每个资产必须通过官方 exchangeInfo 身份门；其他资产只能进入 COLD_AUDIT。"),
    "DECISION_UNIT": ("决策单元", "决策按资产、经济机制父系、证据缺口、受影响切片和验证窗口组成。经济机制身份与代码/配置 artifact 身份分开；代码、配置或参数变化不能凭空制造新经济父系。"),
    "RESEARCH_IDENTITY_CONTRACT": ("研究身份契约", "机制、artifact、实验、验证窗口和证据实例各有确定性身份。旧 baseline_lineage_id 只作兼容输入；历史 append-only 行不重写，通过 task_id 或派生索引关联。缺字段必须显式标为 PARTIAL_IDENTITY_WITH_REASON。"),
    "EDGE_CLASSES": ("收益来源分类", "系统分别表达市场择时 beta、资产特有 alpha、相对价值、资金费率 carry、分散化和跨资产 regime。共同市场趋势不能重复记成多个资产 alpha；跨资产 regime 在取得独立扣费后证据前只作上下文或选择器。"),
    "ASSET_ROLE_LEASE": ("资产角色租约", "BNB 初始 HOT、BTC/ETH 初始 WARM 只是连续性起点，不是永久特权。角色由 v7_market_opportunity_engine 依据证据质量、信息增益、成本、失败记忆和 worker 状态按租约裁决。"),
    "V7_ACTIVATION_CAPABILITY": ("V7 已激活能力", "正式激活的是官方资产身份、角色租约、有界证据缺口扫描、受审机制语法、确定性 artifact 模板、canonical 任务源、低成本数据门和 informative pair 数据桥。跨资产图、正交收益归因和组合风险仍处于 shadow 或 WAIT_WITH_REASON，禁止伪造相关性和在 Hub 执行重回测。"),
    "HYPOTHESIS_CONTRACT": ("假说契约", "每个假说必须说明资产、机制、父系、唯一创新、可观测差异、样本门、成功/拒绝门、算力预算、去重和有效期；终态失败记忆与市场输入 readiness 只能进入受审、确定性的机制编译器，模型不得直接生成运行时代码。"),
    "CANONICAL_FLOW": ("唯一生产链", "正式链路从官方市场快照和 research opportunity 开始，经机制 blueprint、确定性 recipe、可加载 artifact、假说契约、发射前门禁、角色裁决、worker 路由、结果、证据、索引、结构化结果、EQ、factory state 和 scheduler 到下一机会、晋级、拒绝、冷归档或等待。每跳只有一个 owner。"),
    "WORK_DIVISION": ("三机与人员归口", "阿里云中枢 cloud-hub-01 / Hermes 保持轻中枢。local-01 / 一号机和 local-02 / 二号机不被永久固定为轻或重，而是按 capability、数据位置、负载、信息价值和成本动态分配；当前偏好只是偏好，不要求串行经过两台 worker。"),
    "TASK_POLICY": ("任务政策", "observer_candidate_bridge 是 canonical creator，旧 idle injector 已退役。任务先看信息价值，再看成本，同优先级才 FIFO；执行 pairs 仍只能是 HOT，只有哈希固定契约与 worker capability 同时通过时，data_pairs 才可包含当前三资产 informative 数据。"),
    "EVIDENCE_AND_PROMOTION": ("证据与晋级", "至少记录毛利、扣费净值、压力净值、PF、样本、胜率、回撤、费用、滑点、资金费率和集中度。thin positive 与历史诊断不能晋级；VERIFIED_POSITIVE 和 FORWARD_CANDIDATE 必须逐级通过独立 OOS、滚动验证、成本风险与组合门。"),
    "OVERFIT_IMMUNITY": ("过拟合免疫", "记录假说注册时间、知识截止、选择历史、holdout、复用次数和试验次数。验证顺序固定，已看过的 holdout 只能作历史诊断，多次试验必须进行选择偏差调整；FreqAI 和 Hyperopt 只是受控验证工具。"),
    "RISK": ("风险", "成本模型包含 maker/taker 费率、滑点、资金费率、点差和流动性冲击。没有真实入场、杠杆与交易所规则时不得伪造清算距离；L8 前的组合视图仍是 research_only，不能分配资金或下单。"),
    "HOT_WARM_COLD": ("冷热归口", "HOT 必须租约化、受保护、去重、有期限且高信息；WARM 只做身份、数据、artifact 和轻量证伪；COLD 只保留最小索引、哈希和重开条件。旧 BTC/ETH/SOL/spot 记录不会因资产重新进入宇宙而自动复活。"),
    "CONTROL_PLANE": ("控制面", "hub_cognitive_observer 每 30 分钟执行唯一 canonical cycle，日报北京时间 06:00 收口；daemon 只做轻量状态。Hub 常态持续利用率目标不超过约 65%，高价值工作可有界突发，但重数据与重回测始终留在 worker。"),
    "LEDGER_AND_STORAGE": ("账本与存储", "tasks、results、evidence_index、failure_patterns 和 self_audit_actions 保持 append-only。reader 必须有界或可流式、坏行进入 quarantine sidecar；压缩必须有 manifest、quiet window、源哈希、恢复演练和 rollback，Hub 始终保持轻。"),
    "MODEL_POLICY": ("模型策略", "状态、哈希、数学、阈值、去重、角色裁决和 gate 优先使用确定性代码。DeepSeek 只按官方实时价格与价值账路由；官方未发布的峰谷倍率不得硬编码，COLD 重复默认 no_agent 或拒绝。"),
    "HERMES_PATCH_GOVERNANCE": ("Hermes patch 治理", "官方 NousResearch/hermes-agent tag 和 commit 是 baseline，本地 patch 必须在 allowlist 内并有 diff、源码哈希、运行哈希、smoke 与 rollback。PID 存在不等于健康，gateway 还必须状态 running 且 QQ connected。"),
    "LEVELS": ("交易证据与工程自治等级", "L1-L9 只表示交易证据成熟度，F1-F9 单独表示工程自治。F 轴再高也不能打开交易门；L7 需要至少一个 VERIFIED_POSITIVE 独立父系，L8/L9 仍分别受 forward 与 live_small 审批硬门约束。"),
    "REPORT": ("报告", "北京时间 06:00 主视图只展示根包、L/F 等级、硬门、服务、worker、角色租约、今日/昨日/近 7 日研究流、证据、风险、延迟、算力价值和 next_action。缺失 residual alpha 必须写 WAIT_WITH_REASON 而不是零；历史和 COLD 进入 drilldown。"),
    "CHANGE_CONTRACT": ("变更契约", "正式变更必须具备 preimage、diff、manifest、SHA、编译、schema、shadow、canary、运行哈希、rollback 和 self_audit。root 文件与 pointer 分开提交；失败 canary 恢复签名 preimage pointer，绝不硬编码降级到某个旧版本。"),
    "CURRENT_NON_NORMATIVE_STATE": ("当前非规范状态", "当前数值必须读取最新 canonical ledgers，不能从根包固化。V1.1.23.34 只增加 informative data-pair 准备，实际执行 pair 仍为 BNB HOT；cross-asset residual 只是 research-only 假说，在独立扣费后证据出现前不构成 alpha 结论。"),
    "OFFICIAL_SOURCES": ("官方资料", "Hermes Agent、Freqtrade、Binance USDT-M、DeepSeek 和 OpenAI Codex 的官方链接只定义工具能力，不构成交易证据。"),
    "SUCCESS": ("成功与失败定义", "V7 的成功是用更少 owner、更少重复、更快拒绝和更强复现性，在每单位计算小时获得更多独立扣费后证据。没有高价值下一步时，正确结论仍是 WAIT_WITH_REASON。"),
}


def sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def sha256_file(path: Path) -> str:
    return sha256_bytes(path.read_bytes())


def atomic_write(path: Path, value: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(value)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass


def parse_root(text: str) -> tuple[list[str], list[tuple[str, list[str]]]]:
    preface: list[str] = []
    sections: list[tuple[str, list[str]]] = []
    current: list[str] | None = None
    for raw in text.splitlines():
        line = raw.rstrip()
        if line.startswith("[") and line.endswith("]"):
            name = line[1:-1]
            current = []
            sections.append((name, current))
        elif current is None:
            if line:
                preface.append(line)
        elif line:
            current.append(line)
    return preface, sections


def render(source_text: str, source_sha: str) -> tuple[str, dict[str, Any]]:
    if source_sha != EXPECTED_SOURCE_SHA256:
        raise ValueError(
            f"canonical root drift: expected {EXPECTED_SOURCE_SHA256}, got {source_sha}"
        )
    preface, sections = parse_root(source_text)
    section_names = [name for name, _ in sections]
    if section_names != list(SECTION_ZH):
        raise ValueError(
            "section translation contract drift: "
            f"source={section_names}, translation={list(SECTION_ZH)}"
        )
    lines = [
        "分布式量化协作组｜自组织运营根包 V7.0｜正式落盘运行版｜中英对照审议镜像",
        "MIRROR_STATUS=NON_CANONICAL_HUMAN_REVIEW_MIRROR",
        f"CANONICAL_SOURCE={CANONICAL}",
        f"CANONICAL_SOURCE_SHA256={source_sha}",
        "AUTHORITY=中文解释不创造、不删除、不弱化规则；冲突时仅英文 canonical root 与 P0/P1/P2 事实有效",
        "",
        "[前言 / PREFACE]",
        "中文说明：版本、状态与迁移标识必须与英文机器根包一致。",
        "Canonical machine rules (verbatim):",
        *preface,
    ]
    rule_count = len(preface)
    for name, rules in sections:
        zh_title, zh_text = SECTION_ZH[name]
        lines.extend([
            "",
            f"[{zh_title} / {name}]",
            f"中文正式解释：{zh_text}",
            "Canonical section marker (verbatim):",
            f"[{name}]",
            "Canonical machine rules (verbatim):",
            *rules,
        ])
        rule_count += len(rules)
    lines.append("")
    rendered = "\n".join(lines)
    missing_verbatim = [line for line in source_text.splitlines() if line and line not in rendered]
    if missing_verbatim:
        raise ValueError(f"mirror omitted canonical lines: {missing_verbatim[:5]}")
    for literal in PROTECTED:
        if literal not in source_text or literal not in rendered:
            raise ValueError(f"protected literal missing: {literal}")
    metadata = {
        "event": "v7_root_bilingual_sync",
        "status": "PASS",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "canonical_path": CANONICAL_RUNTIME_PATH,
        "canonical_sha256": source_sha,
        "canonical_pointer": str(POINTER),
        "mirror_path": str(MIRROR),
        "mirror_sha256": sha256_bytes(rendered.encode("utf-8")),
        "mirror_authority": "NON_CANONICAL_HUMAN_REVIEW_MIRROR",
        "section_count": len(sections),
        "rule_count": rule_count,
        "protected_literals": list(PROTECTED),
        "semantic_difference": False,
        "drift_policy": "fail closed until canonical source hash and translation contract are reviewed together",
    }
    return rendered, metadata


def validate_pointer(source_sha: str) -> dict[str, Any]:
    pointer = json.loads(POINTER.read_text(encoding="utf-8"))
    checks = {
        "pointer_is_v7": str(pointer.get("version") or "").startswith("V7"),
        "pointer_path_matches": pointer.get("path") == CANONICAL_RUNTIME_PATH,
        "pointer_sha_matches": pointer.get("sha256") == source_sha,
    }
    if not all(checks.values()):
        raise ValueError(f"canonical pointer mismatch: {checks}")
    return checks


def render_compatibility_pointer(pointer: dict[str, Any], source_sha: str) -> bytes:
    """Render the non-canonical text view from the canonical JSON pointer."""
    lines = [
        "POINTER_STATUS=GENERATED_NON_CANONICAL_COMPATIBILITY_VIEW",
        f"canonical_pointer={POINTER}",
        f"current_root_package_version={pointer.get('current_root_package_version') or pointer.get('version') or 'UNKNOWN'}",
        f"review_revision={pointer.get('review_revision') or 'UNKNOWN'}",
        f"path={pointer.get('path') or CANONICAL_RUNTIME_PATH}",
        f"sha256={source_sha}",
        f"human_review_mirror={pointer.get('human_review_mirror') or MIRROR}",
        "authority=read current_root_package.json; this file never activates a root",
        "",
    ]
    return "\n".join(lines).encode("utf-8")


def sync(write: bool) -> dict[str, Any]:
    source_bytes = CANONICAL.read_bytes()
    source_text = source_bytes.decode("utf-8")
    source_sha = sha256_bytes(source_bytes)
    pointer_checks = validate_pointer(source_sha)
    pointer = json.loads(POINTER.read_text(encoding="utf-8"))
    pointer_text_bytes = render_compatibility_pointer(pointer, source_sha)
    rendered, metadata = render(source_text, source_sha)
    mirror_bytes = rendered.encode("utf-8")
    metadata["pointer_checks"] = pointer_checks
    metadata["compatibility_pointer_path"] = str(POINTER_TEXT)
    metadata["compatibility_pointer_sha256"] = sha256_bytes(pointer_text_bytes)
    if write:
        atomic_write(MIRROR, mirror_bytes)
        atomic_write(POINTER_TEXT, pointer_text_bytes)
        atomic_write(
            STATE,
            (json.dumps(metadata, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8"),
        )
    else:
        metadata["existing_mirror_present"] = MIRROR.is_file()
        metadata["existing_mirror_matches"] = bool(
            MIRROR.is_file() and MIRROR.read_bytes() == mirror_bytes
        )
        metadata["existing_compatibility_pointer_present"] = POINTER_TEXT.is_file()
        metadata["existing_compatibility_pointer_matches"] = bool(
            POINTER_TEXT.is_file() and POINTER_TEXT.read_bytes() == pointer_text_bytes
        )
        metadata["status"] = (
            "PASS"
            if metadata["existing_mirror_matches"]
            and metadata["existing_compatibility_pointer_matches"]
            else "FAIL"
        )
    return metadata


def main() -> int:
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--write", action="store_true")
    mode.add_argument("--check", action="store_true")
    args = parser.parse_args()
    result = sync(write=args.write)
    print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    return 0 if result.get("status") == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
