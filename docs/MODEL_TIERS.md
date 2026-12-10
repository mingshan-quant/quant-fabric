# 模型分档（路线图第 14 项，议题 #1161）

实测（2026-12-10，Mac mini，只读）：
- `claude -p` 默认 `claude-haiku-5-5`，未设推理强度。
- Codex CLI 默认 `gpt-6.2-sol`，`model_reasoning_effort = low`。

## 档位表

| 活 | Claude 侧 | Codex 侧 |
|---|---|---|
| 设计、对辩、宪法 | `claude-opus-5-5` | `high` |
| 钱路代码、风控、仓位、Hub 实盘路径（写与审） | `claude-opus-5-5` | `high` |
| 一般代码审查 | `claude-opus-5-5`（或 sonnet） | `medium` |
| 迁移、格式、跑测试、清单统计、心跳 | `claude-haiku-5-5` | `low` |

## 怎么落地
- 全局默认不动（机械活用默认档）。
- 钱路与设计审查逐次覆盖：`tools/model_review.sh`（见该文件）。
- 每个提交尾注写 `Model:` 与 `Effort:`。
- 两周后按埋错召回率、返工率、额度消耗、到 GO 的用时调档。
