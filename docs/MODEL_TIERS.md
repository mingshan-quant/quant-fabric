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

## 钱路调用的剩余风险（写明，待接受）
- `--setting-sources user`：Claude CLI 的登录凭据依赖用户级设置源；改为不加载会导致 `Not logged in`（已实测）。代价：用户级钩子（如 SessionStart）可能在启动时执行写操作。
- 接受条件：(1) 用户级设置中不含会写文件或发网络请求的钩子（每次变更后人工核对）；(2) 钱路审查只读 prompt，不下发写指令；(3) 结论以 Git 中的提交为准，不以会话输出为准。
- `--tools "Read,Grep,Glob"` 只限制内建工具，不限制钩子。
- MCP：加 `--strict-mcp-config` 只使用命令行给定的 MCP 配置（无则为空）；自检同时拦截设置文件里的 `mcpServers`。
- 插件与托管设置：脚本每次调用前自检（边界：只检查 hooks、plugins、enabledPlugins、mcpServers 四个键；其它来源如插件目录内容与组织托管设置无法在脚本内核对）。脚本每次调用前自检生效的设置文件（`$CLAUDE_CONFIG_DIR/settings.json`，未设则 `~/.claude/settings.json`） 的 hooks、plugins、enabledPlugins、mcpServers，存在即拒绝运行。托管设置与插件目录的全部内容无法在本脚本内完全核对，这是残余风险。接受条件：托管设置或插件任何一项变更后立即人工复核；另每月核对一次。
