# 模型分档（路线图第 14 项，议题 #1161）

按 [AGENTS.md 宪法 23](../AGENTS.md#宪法)，钱路、审查（含一般代码审查）、架构用最高档，机械活用快档。可用档位按实际入口核对。旧表中的一般审查 `medium` 已不适用。

## 入口与读回

- 2026-12-14 的[实测记录](https://github.com/quant-fabric-labs/quant-fabric/issues/1161#issuecomment-7703114482)显示 Codex CLI 0.177.4 接受 `gpt-6.3-astra` 和 `ultra`，Claude Code 支持 `max`。[审查脚本](../tools/model_review.sh)逐次请求 Codex `gpt-6.3-astra` 配 `ultra` 或 Claude Opus 5.5 配 `max`。两路审查均只读。实际服务档位以当次回执为准。
- [Main 同线程读回](https://github.com/quant-fabric-labs/quant-fabric/issues/1161#issuecomment-7668594617)及 [2026-12-14 入口核验](https://github.com/quant-fabric-labs/quant-fabric/issues/1161#issuecomment-7674790491)记录桌面线程 0.177.1 为 `gpt-6.3-astra`、`xhigh`，独立 CLI 0.175.0 用户配置为 Astra、`high`。实际单轮服务档、扣量、搜索模式、子席继承与并发度仍为 UNKNOWN。
- 在此之前，[审查脚本](../tools/model_review.sh)逐次请求 Claude Opus 5.5 配 `high`，或只将 Codex 推理强度设为 `high`。[现场核证启动器](../tools/macos_claude_launch.py#L898-L903)另请求 Sonnet 5.5 配 `medium`。脚本参数、直接委派和实际模型回执分开核验，缺证写 UNKNOWN。

## 历史记录（仅供对照）

### 2026-12-10 Mac mini 只读实测

- `claude -p` 默认 `claude-haiku-5-5`，未设推理强度。
- Codex CLI 默认 `gpt-6.2-sol`，`model_reasoning_effort = low`。

### 旧档位表

| 活 | Claude 侧 | Codex 侧 |
|---|---|---|
| 设计、对辩、宪法 | `claude-opus-5-5` | `high` |
| 钱路代码、风控、仓位、Hub 实盘路径（写与审） | `claude-opus-5-5` | `high` |
| 一般代码审查 | `claude-opus-5-5`（或 sonnet） | `medium` |
| 迁移、格式、跑测试、清单统计、心跳 | `claude-haiku-5-5` | `low` |

### 旧方案
- 全局默认不动（机械活用默认档）。
- 钱路与设计审查逐次覆盖：`tools/model_review.sh`（见该文件）。
- 每个提交尾注写 `Model:` 与 `Effort:`。
- 两周后按埋错召回率、返工率、额度消耗、到 GO 的用时调档。

## 钱路调用的剩余风险（写明，待接受）
- `--setting-sources user`：Claude CLI 的登录凭据依赖用户级设置源；改为不加载会导致 `Not logged in`（已实测）。代价：用户级钩子（如 SessionStart）可能在启动时执行写操作。
- 接受条件：(1) 用户级设置中不含会写文件或发网络请求的钩子（每次变更后人工核对）；(2) 钱路审查只读 prompt，不下发写指令；(3) 结论以 Git 中的提交为准，不以会话输出为准。
- `--tools "Read,Grep,Glob"` 只限制内建工具，不限制钩子。
- MCP：加 `--strict-mcp-config` 只使用命令行给定的 MCP 配置（无则为空）；自检同时拦截设置文件里的 `mcpServers`。
- 插件与托管设置：脚本每次调用前自检（边界：只检查 hooks、plugins、enabledPlugins、mcpServers 四个键；其它来源如插件目录内容与组织托管设置无法在脚本内核对）。脚本每次调用前自检生效的设置文件（`$CLAUDE_CONFIG_DIR/settings.json`，未设则 `~/.claude/settings.json`） 的 hooks、plugins、enabledPlugins、mcpServers，存在即拒绝运行。托管设置与插件目录的全部内容无法在本脚本内完全核对，这是残余风险。接受条件：托管设置或插件任何一项变更后立即人工复核；另每月核对一次。
