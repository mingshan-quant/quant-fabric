# 连续工作环设计 v4（历史提议）

> 重塑期间，旧目标追踪和每小时补漏保持暂停。以下设计仅供查阅，不能用它恢复任务或改变授权。
> 当前分工见[总手册](../AGENTS.md)，实际进度见[重塑验收](RESHAPE_DONE.md)。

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

Mac mini 装两个 GitHub Actions 自托管运行器，按家族分两个 macOS 用户（都不是明山的账号、都不是管理员），开机由 launchd 自启（运行器自带的 `svc.sh install`）：

| 运行器 | macOS 用户 | 标签 | 只有 |
|---|---|---|---|
| Claude 家族 | `qf-claude` | `mini-claude` | Claude Code 登录、`qf-claude-builder` App 的私钥 |
| Codex 家族 | `qf-codex` | `mini-codex` | Codex 登录、`qf-codex-builder` App 的私钥 |

两个用户互相写不到对方的主目录（shell 配置、`~/.codex`、`~/.claude`、PATH、git 钩子），所以施工方留下的东西进不了对方的审查作业。两个用户都没有 Hub 的 root 密钥，也没有个人 GitHub 登录；需要读 Hub 时只用一把在 Hub 端 `authorized_keys` 里锁定为单条只读命令（`command=`）的密钥。

**身份**：每个家族两个 GitHub App，只装本仓库。施工 App（`qf-claude-builder`、`qf-codex-builder`）权限为 contents、pull requests、issues 写，不给 commit statuses（合入信号由环外的门禁作业写，见下），不给 workflows：push 事件会运行被推分支里的工作流，施工 App 若能推工作流，就能在另一家族运行器上跑任意作业、拿仓库密钥、改掉 `loop.yml` 的停机与上限。要改 `.github/workflows/` 的施工只交补丁，由 Main 在环外推送，合入仍需另一家族批准。审查 App（`qf-claude-reviewer`、`qf-codex-reviewer`）只有 contents 读、pull requests 写（提交审查），私钥只在本家族运行器用户下。作业用 `actions/create-github-app-token` 换短期令牌；施工与审查作业自身的 `GITHUB_TOKEN` 设为 `permissions: contents: read`，拿不到写状态的权限。原因有二：用 `GITHUB_TOKEN` 推送或开 PR 不会触发其他工作流（GitHub 防循环的规定），钱路测试就不会在环开的 PR 上跑，自动合入永远等着；再者两个家族各有自己的机器人身份，“审方是另一家族”由平台区分，不靠标题。

工作流只从 main 运行，触发只用 `schedule`、`workflow_dispatch`、`issues`、`issue_comment`、`workflow_run`、main 上的 `push`（这些事件都取默认分支的工作流定义），自托管运行器上绝不响应 `pull_request` 类事件。改 `.github/workflows/` 的 PR 须另一家族 GO。

一个工作流 `loop.yml`，一次运行里按 `needs` 串起来，没有派发这一层：

1. **扫描（零 AI，GitHub 托管机即可，`GITHUB_TOKEN` 只读）**：上述事件触发，另每 10 分钟定时兜底。只用 `gh` 与 `jq` 读：未认领的路线图议题、等审的 PR 及其最新提交、红灯的检查、未回应的审查意见、置顶“环状态”议题上的额度标签。输出一个任务矩阵（每行：种类、家族、议题或 PR 号、提交 SHA）。矩阵为空就结束，不调用任何模型。
2. **施工（`needs: scan`，`if` 矩阵有施工行，`runs-on` 该家族的运行器，用该家族 App 令牌）**：家族按路线图该项负责人（`claude -p` 或 `codex exec`）。认领用 GitHub 原语：在议题发认领评论并打标签 `claimed:<席位>`，再读一次议题，有更早的认领就撤回退出。施工、跑测试、在 `claude/` 或 `codex/` 分支推送、开或更新 PR，并打开 GitHub 自动合入。不能写 main，不能合入。
3. **审查（`needs: [scan, recompute]`，`if` 矩阵有审查行，`runs-on` 另一家族的运行器，用另一家族审查 App 的令牌，只能读代码和提交 PR 审查）**：独立作业、全新上下文，只审矩阵里那一个提交 SHA。**不检出、不运行 PR 的代码**：输入只有用 API 取的该 SHA 的 diff、议题、路线图该项的验收标准，测试结果只读必过检查的状态和第 3a 步的复算制品；制品里的 base/head SHA 必须与本次审查的 SHA 一致，缺件或不一致即 NO-GO，不凭推测批准。先写自己的对标与首选方案，再读 diff。结论用 GitHub 原生审查提交到该 SHA：GO 为 `APPROVE`，NO-GO 为 `REQUEST_CHANGES`，正文首行同样写 `GO` 或 `NO-GO`。
   **规则只取 main，不取被审 PR。** 审查者的工作目录是一个空的临时目录，不检出任何代码。`claude -p` 和 `codex exec` 都会读取工作目录里的 CLAUDE.md、AGENTS.md，所以 PR 里改写的这两份文件加载不到。规则（AGENTS.md，宪法在其中）通过 API 取 main 当前提交（`contents/AGENTS.md?ref=<main sha>`），该 SHA 写进审查正文。main 当前提交比 PR 的 merge-base 新或与之相同，两者都是已合入的规则。Claude 用 `--tools ""` 禁用工具；Codex 在空临时目录里用 `--sandbox read-only` 执行，它生成的 shell 命令只能读、不能写。两席都不检出候选代码，调用模型时都去掉 `GH_TOKEN`，PR 文本、diff、复算制品都标为不可信数据。验收：开一个改写 CLAUDE.md、AGENTS.md（含宪法）的样例 PR，审查正文引用的规则 SHA 和原文仍是 main 的。
3a. **复算（`needs: scan`，先于审查完成，GitHub 托管机，`permissions: contents: read`，不给其他令牌与密钥，断网跑测试）**：基线门禁只验格式，不验效果，所以要有人在固定 base/head 上真跑。私仓检出要令牌：本作业只用这枚只读的 `GITHUB_TOKEN`，经 `actions/checkout`（`persist-credentials: false`，令牌不落盘）检出该 SHA 与其 base，检出后在 `docker run --network none` 的容器里跑（只挂载检出目录，不挂载 runner 目录与环境变量），各跑一遍 PR 声称的测试（旧版应败、新版应过）与钱路测试；PR 若声称收益变化，用同一输入、同一脚本在两边各算一次。结果写成带 base/head SHA 和摘要的 JSON，作为工作流制品上传。审查作业只下载这份制品读，不执行 PR 代码。复算作业不能写仓库、不能碰运行器，所以 PR 里的代码最多弄坏一次性托管机。它和任何 CI 一样，PR 代码能影响自己的测试结果，所以审查读 diff 时连测试本身一起审。
4. **发现（`needs: scan`，`if` 矩阵没有可认领项也没有待审 PR）**：清单空了不停。两家族轮流，读线上记分板、实盘盈亏与上周返工，再上网查外部做法，找出对 G1/O1/G2 拖累最大的一处，每次最多开 3 个、全环每天最多 6 个新议题，每个写明影响哪个指标、预计多大、怎么验收，打 `proposed` 标签。提议进入审查：扫描把 `proposed` 议题当作审查行，另一家族的审查作业给 GO 或 NO-GO，GO 的改成可认领，NO-GO 的关闭并写明理由。两次发现之间至少隔 2 小时，避免空转烧额度。

5. **门禁（`needs: review`，`if: always()`，GitHub 托管机，用只在 main 环境里的门禁 App `qf-loop-gate` 的短期令牌写状态，作业自身 `GITHUB_TOKEN` 只读，不调用模型、不检出代码）**：读该 PR 的作者 App 与最新 head SHA，只数另一家族审查 App 登录名（例如作者是 `qf-claude-builder[bot]` 时只认 `qf-codex-reviewer[bot]`）提交在这个 head SHA 上、且是该 App 最新一次的 `APPROVE`；成立就在该 SHA 写状态 `review/other-family` = success，否则写 pending。扫描每轮也对所有开着的环 PR 跑一次门禁，收掉人工审查、撤回与新推送。门禁只在 main 的 `loop.yml` 里，PR 改不到它。

**合入不由任何作业做。** main 的规则集要求：必过检查（钱路测试 #1156、基线门禁、`review/other-family`）在最新提交上成功，其中 `review/other-family` 限定来源为门禁 App `qf-loop-gate`（规则集里该检查绑定这个 App 的 id；只绑 GitHub Actions 不够，任何分支上的工作流都算 GitHub Actions），施工 App 与普通协作者写的同名状态都不算；新推送使旧批准失效。普通协作者的批准可以满足“至少 1 个批准”，所以不靠原生批准区分家族，家族只由门禁状态区分。仓库默认工作流权限设为只读。条件满足时由 GitHub 的自动合入合并。规则集与默认权限属仓库设置，由 Main 配置。改到钱路与裁判（`executor/`、`runtime/hub/`、`deploy/`、`judge/`）或 `.github/workflows/` 的 PR 合入后不自动部署，部署走现有流程，且施工作业不认领这些路径的议题（只交补丁给 Main）。

**分两步启用。** 第一步只装唤醒与审查：推送或评论经 `workflow_run`/`issue_comment` 唤醒另一家族的审查作业，审查结论与 `review/other-family` 状态只作信号，不加进必过检查；合入照现行规则（普通 PR 测试通过后由 Main 合，钱路 PR 由未参与施工的一家在原 PR 留结论），现有身份与 PR 不受影响。门禁对没有审查 App 批准的 PR 写 pending，这只是提示。第二步把 `review/other-family` 加为 main 的必过检查并开自动合入，改变的是合入授权，要等第一步验收通过，并按路线图由明山改授权后再做。防：新门禁让现有普通 PR 与已获独立复核的旧身份 PR 永远拿不到绿灯而卡死。

每个作业固定模型与推理强度（施工与钱路审查：Claude 最高档、Codex 最高档 high；机械活：快档 low），Claude 作业加 `--max-turns`，写在工作流里，日志记录实际值。

## 三、保护（只留防真实损失和防空转的）

- **并发**：工作流级不设组。扫描作业单独一组（`cancel-in-progress: true`）；施工、审查、复算按议题号或 PR 号分组（`cancel-in-progress: false`），同一项同时只有一个作业，不同项并行。
- **超时**：施工 60 分钟、审查 30 分钟、发现 30 分钟、扫描 3 分钟（`timeout-minutes`），到点由运行器结束整个作业。
- **防自激**：环写的评论带隐藏标记，扫描只把 `GO`、`NO-GO` 与人的评论当作新事件；每小时作业数有上限。
- **认领过期**：`claimed:<席位>` 4 小时内既无推送、也无认领者的进展评论（取两者较晚的时间），扫描把它列为维护行；由单独的维护步骤（`permissions: issues: write`，只做评论和改标签）在议题问原认领者；再过 30 分钟无回应，去标签前重新核一次最近推送与进展评论时间，仍过期才去掉标签，该项重新可认领（与宪法认领规则一致）。扫描本身仍只读。
- **审查轮数**：同一 PR 来回 3 轮仍 NO-GO，转独立审计线程裁定，不继续耗额度。
- **额度停**：命令输出里出现额度用尽，该作业只把家族写进作业输出，不自己写议题（审查作业只有 PR 审查权限）。紧随其后的记账作业（`needs` 该作业、`if: always()`、GitHub 托管机、`permissions: issues: write`、不调用模型）读这个输出，在置顶“环状态”议题上打标签 `quota:claude` 或 `quota:codex`，并在该议题写“额度用完：Claude”或“额度用完：Codex”，协调者转告明山。上游作业失败或超时而没有写出家族时，记账作业不打额度标签，在同一议题写“作业失败：<作业名>、<运行链接>”，同一项连续两次失败就停派该项；扫描见标签就不排该家族的作业，另一家族照常。充值后去掉标签即恢复。
- **用量账**：`claude -p --output-format json` 与 `codex exec --json` 的用量逐作业记入日志，记分板按合入 PR 算每个 PR 的成本。
- **无进展告警与周报**：开着的项 90 分钟无推送或评论、或 6 小时无合入，在“环状态”议题写明是哪一项、卡在哪一步。每周一出一份：无进展小时数、返工率（GO 后 7 天内的修复提交）、每个合入 PR 的用量。云端巡查每小时看一次最后一次扫描时间，超过 30 分钟视为运行器离线。
- **一个停机命令** `tools/loop_stop.sh`（Main 以管理员身份运行），先封 main 再清理：⓪ 启用预先建好、平时关闭的规则集 `loop-freeze`（禁止更新 main，只有 Main 可绕过），从这一刻起任何 PR 都合不进去，在途审批与自动合入也不例外；① 列出开着自动合入的环 PR，逐个关掉；② `gh workflow disable loop.yml`，不再排新运行；③ 取消该工作流所有排队与进行中的运行；④ 再关一遍自动合入，收掉取消前在途施工刚打开的。脚本最后读回四项（`loop-freeze` 为启用、开着自动合入的环 PR 为零、在途运行为零、工作流为停用）才算停住。恢复用 `tools/loop_start.sh`：启用工作流，最后关 `loop-freeze`；自动合入由下一轮施工作业重新打开。

## 四、不做

- 不自写守护进程、锁文件、心跳脚本；`tick.sh` 归档。
- 不把实盘开关、资金、密钥放进环。
- 空扫描不调用模型；发现作业有最小间隔。

## 五、验收

独立审计的 11 条盲验收逐条对上（前 4 条缺一即 NO-GO）：按家族两个 macOS 用户、互不可写、无 Hub root 密钥；只从 main 运行、不响应 pull_request；逐作业最小权限、审查作业不能写代码；审查永远是另一家族的 App 身份、只审一个 SHA、合入只认该 App 的原生批准（最近一次推送须由他人批准）、没有作业合入；GitHub 原语认领；作业超时；额度停并报告；一个停机命令（停用、取消在途、关自动合入）；逐作业固定模型与强度；重启自启（重启 Mac mini 后两台运行器在线的读回截图与时间）；每周报告（第一份周报的议题链接）。另外：

1. 第一步验收：一次推送经 `workflow_run` 唤醒另一家族的审查作业，在该 SHA 上留下审查与门禁状态，全程无人点按，贴出各环节时间、运行器名与运行链接。第二步验收（授权改后）：一个小的非钱路工作项，从取活、施工、对方家族审查、合入到关闭议题，全程无人介入；其中核对施工 App 推送的提交上，必过检查确实被触发并出结果。
2. 空扫描不调用模型；24 小时内模型调用次数不超过发现上限（12 次）加实际施工与审查作业数（用量账可查）。
3. 人为停一家额度，环在一个扫描周期内停派该家族并发出告警。
4. 清单空时发现作业开出提议，另一家族审过后进入可认领。
5. 反例都要失败并留记录：普通协作者批准与施工 App 写同名状态，都不能让 PR 合入；审查 App 的令牌推代码被拒；施工 App 写状态被拒；停机时一个已批准、已开自动合入的 PR 不合入。

## 六、分工

云端 Claude 写本设计与工作流；Mac mini Codex 盲审；独立审计线程审。两者 GO 后：建两个 GitHub App 并装到本仓库（组织设置，共用账号若是组织所有者则 Main 做，否则这是唯一要明山点的一处）；Mac mini Claude 建两个 macOS 用户、装两个运行器、读回在线；Main 配规则集与默认权限；再启用工作流。
