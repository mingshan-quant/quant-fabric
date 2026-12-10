# 连续工作环：设计（提议，待 Codex 盲审与独立审计 GO）

目标：Mac mini 上的 Claude Code 与 Codex 不再“一轮结束就停”。没人催也能自己取活、施工、互审、合入；空闲时不花 AI 额度。服务 O1（M4 无人介入占比、M5 改进环周期）。

## 一、对标

| 做法 | 出处 | 我们取什么 |
|---|---|---|
| 事件驱动的代理作业 | `anthropics/claude-code-action`、`openai/codex-action`：PR、议题、评论事件触发，作业里无头运行 `claude -p` / `codex exec` | 触发与运行方式 |
| 指派即开工、成果回 PR | GitHub Copilot 编码代理：议题指派后在 Actions 里施工、开 PR、等人审 | 一事一议题、PR 写 `Closes #n` |
| 机器人只看状态、不靠人催 | Kubernetes Prow 与 Tide：定时扫描 PR 状态，条件满足自动合入；`/assign` 认领 | 零 AI 扫描、合入条件机器判定 |
| 合入队列 | GitHub merge queue、Bors：必过检查全绿才合 | 合入前必过检查（#1156 的钱路测试） |
| 运行器管超时与并发 | GitHub Actions `concurrency`、`timeout-minutes`、取消 | 不再自写锁、STOP、杀子进程（`tick.sh` v1–v5 的失败点） |

我们多两点：施工与审查分属两个家族（Claude、Codex），且审查须在独立作业里先写自己的对标再看作者的。

## 二、结构

Mac mini 装 GitHub Actions 自托管运行器：只登记本私有仓库，标签 `mini`，以独立的 macOS 用户运行（不是明山的账号、不是管理员），开机由 launchd 自启（运行器自带的 `svc.sh install`）。该用户没有 Hub 的 root 密钥，也没有个人 GitHub 登录，作业只用本作业的 `GITHUB_TOKEN`；需要读 Hub 时只用一把在 Hub 端 `authorized_keys` 里锁定为单条只读命令（`command=`）的密钥。

工作流只从 main 运行，触发只用 `schedule`、`workflow_dispatch`、`issues`、`issue_comment`、`workflow_run`、main 上的 `push`（这些事件都取默认分支的工作流定义），自托管运行器上绝不响应 `pull_request` 类事件。改 `.github/workflows/` 的 PR 须另一家族 GO。

一个工作流 `loop.yml`，三种作业，每种作业单独声明最小的 `GITHUB_TOKEN` 权限：

1. **扫描（零 AI，`permissions: issues: read, pull-requests: read, checks: read`）**：上述事件触发，另每 10 分钟定时兜底。只用 `gh` 与 `jq` 读：未认领的路线图议题、等审的 PR 及其最新提交、红灯的检查、未回应的审查意见。没有活就结束，不调用任何模型。有活就以 `workflow_dispatch` 派发一个施工或审查作业，参数写明议题号或 PR 号与提交 SHA。
2. **施工（`contents: write, pull-requests: write, issues: write`）**：家族按路线图该项负责人（`claude -p` 或 `codex exec`）。认领用 GitHub 原语：在议题发认领评论并打标签 `claimed:<席位>`，再读一次议题，有更早的认领就撤回退出（规则 9）。施工、跑测试、在 `claude/` 或 `codex/` 分支推送、开或更新 PR，并对 PR 打开 GitHub 自动合入（auto-merge）。不能写 main，不能合入。
3. **审查（`contents: read, pull-requests: write, statuses: write`，不能推代码）**：永远是另一家族，独立作业、全新上下文，只审派发参数里那一个提交 SHA。输入只有该 SHA 的 diff、议题、路线图该项的验收标准；先写自己的对标与首选方案，再读 diff。在 PR 写结论，首行固定 `GO` 或 `NO-GO`，并在该 SHA 上写提交状态 `review/other-family`（成功或失败）。

**合入不由任何作业做。** main 的规则集要求：必过检查（钱路测试 #1156、基线门禁）与 `review/other-family` 都在最新提交上成功。条件满足时由 GitHub 的自动合入合并；作者再推送，旧 SHA 的审查状态自然失效。规则集属仓库设置，由 Main 配置。改到钱路（`executor/`、`runtime/hub/`、`deploy/`）的 PR 合入后不自动部署，部署与实盘开关仍走现有流程，实盘开关与资金上限只属明山。

每个作业固定模型与推理强度（施工与钱路审查：Claude 最高档 xhigh、Codex 最高档 high；机械活：快档 low），写在工作流里，日志记录实际值。

## 三、保护（只留防真实损失和防空转的）

- **并发**：`concurrency` 按议题号、PR 号分组，同一项同时只有一个作业；整个环一组，取消排队的旧扫描。
- **超时**：施工 60 分钟、审查 30 分钟、扫描 3 分钟（`timeout-minutes`），到点由运行器结束整个作业。
- **防自激**：环写的评论带隐藏标记，扫描只把 `GO`、`NO-GO` 与人的评论当作新事件；每小时派发数有上限。
- **审查轮数**：同一 PR 来回 3 轮仍 NO-GO，转独立审计线程裁定，不继续耗额度。
- **额度停**：命令输出里出现额度用尽，就停派该家族（仓库变量 `LOOP_PAUSE_CLAUDE` 或 `LOOP_PAUSE_CODEX`），在告警议题写“额度用完：Claude”或“额度用完：Codex”，协调者转告明山；另一家族照常工作。
- **用量账**：`claude -p --output-format json` 与 `codex exec --json` 的用量逐作业记入日志，记分板按合入 PR 算每个 PR 的成本。
- **无进展告警与周报**：扫描发现开着的项 90 分钟无推送或评论、或 6 小时无合入，在告警议题写明是哪一项、卡在哪一步。每周一出一份：无进展小时数、返工率（GO 后 7 天内的修复提交）、每个合入 PR 的用量。云端巡查每小时看一次最后一次扫描时间，超过 30 分钟视为运行器离线。
- **一个停机开关**：`gh workflow disable loop.yml` 即全停，`enable` 即恢复。

## 四、不做

- 不自写守护进程、锁文件、心跳脚本；`tick.sh` 归档。
- 不把实盘开关、资金、密钥放进环。
- 空扫描不调用模型。

## 五、验收

独立审计的 11 条盲验收逐条对上（前 4 条缺一即 NO-GO）：独立 macOS 用户且无 Hub root 密钥；只从 main 运行、不响应 pull_request；逐作业最小权限、审查作业不能写代码；审查永远是另一家族、只审一个 SHA、没有作业合入；GitHub 原语认领；作业超时；额度停并报告；一个停机开关；逐作业固定模型与强度；重启自启；每周报告。另外：

1. 一个小的非钱路工作项，从取活、施工、对方家族审查、合入到关闭议题，全程无人介入，贴出各作业运行链接。
2. 空闲 24 小时 AI 用量为零（用量账可查）。
3. 人为停一家额度，环在一个扫描周期内停派该家族并发出告警。

## 六、分工

云端 Claude 写本设计与工作流；Mac mini Codex 盲审；独立审计线程审；两者 GO 后，Mac mini Claude 安装运行器、读回运行器在线，再启用工作流。
