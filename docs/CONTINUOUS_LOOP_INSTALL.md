# 连续环第一片：安装与验收（Main 执行）

> **重塑期停用，仅作历史。** 明山在 2026-12-16 JST 指令中暂停旧目标跟踪与小时补漏。下文的安装、验收和合入步骤是旧方案原文，保留供追溯，不得据此安装运行器、建 App、环境或规则集，也不得启用 `loop.yml`、旧小时任务或旧目标。
>
> 现役规则见[当前手册](../AGENTS.md)，分工、进度与验收见[重塑验收清单](RESHAPE_DONE.md)。新唤醒由清单的 G 项另行验收，G 前不启用。下文与两者不一致时，以两者为准。

设计见 `docs/CONTINUOUS_LOOP.md` v4。第一片只有扫描、复算、另一家族审查、门禁、记账；施工与发现作业在本片验收后再加。

## 安装

1. **三个 App**（组织设置，只装本仓库）：
   - `qf-claude-reviewer`、`qf-codex-reviewer`：contents 读、pull requests 写。
   - `qf-loop-gate`：pull requests 读、commit statuses 写。只有它写 `review/other-family`。
2. **三个环境**（仓库设置 → Environments），部署分支都只允许 `main`，不设人工审批：
   - `review-claude`：变量 `REVIEWER_APP_ID`、密钥 `REVIEWER_KEY`，填 `qf-claude-reviewer` 的。
   - `review-codex`：同上，填 `qf-codex-reviewer` 的。
   - `loop-gate`：变量 `GATE_APP_ID`、密钥 `GATE_KEY`，填 `qf-loop-gate` 的。
   App 私钥不要放成仓库级密钥：仓库级密钥任何分支上的工作流都读得到。
3. **模型变量**（仓库级变量即可，不是密钥）：`CLAUDE_REVIEW_MODEL`、`CODEX_REVIEW_MODEL`，各家最高档模型名。
4. **两台运行器**（Mac mini Claude）：macOS 用户 `qf-claude`、`qf-codex`，各装一个自托管运行器，标签 `mini-claude`、`mini-codex`，`svc.sh install` 开机自启；各自用户下登录 Claude Code / Codex，不放个人 GitHub 登录。两台都放进组织的一个运行器组，该组只允许工作流 `quant-fabric-labs/quant-fabric/.github/workflows/loop.yml@refs/heads/main` 使用。读回两台在线。
5. **核 CLI 参数**：在两台上分别跑 `claude --help`（要有 `--tools ""`、`--effort max`、`--output-format json`、`--no-session-persistence`）和 `codex exec --help`（要有 `--sandbox read-only`、`--skip-git-repo-check`、`--json`、`--output-last-message`、`-` 读标准输入）。不认的参数会让每次审查都失败。
6. **环状态议题**：复用当前唯一 open 的 `loop-status` 议题（现为 #949），不另开；查得数量不是 1 就停装。启动器、`scan.sh` 与记账都只认唯一的那一个。
7. **停机规则集**：建规则集 `loop-freeze`（目标 main，禁止更新，只有 Main 可绕过），状态设为关闭。`tools/loop/stop.sh` 找不到它就拒绝运行。
8. **工作流**：把 `tools/loop/loop.yml` 复制到 `.github/workflows/loop.yml`，把三个第三方 action 钉到提交 SHA（`gh api repos/<owner>/<action>/git/ref/tags/<tag>`）：`actions/create-github-app-token@v1`（经手私钥，最要紧）、`actions/download-artifact@v4`、`actions/upload-artifact@v4`。核对 main 上 `.github/workflows/baseline-gate.yml` 的 `name:` 仍是 `baseline-gate`（`workflow_run` 按名字触发）。

## 验收（每项贴运行链接与时间）

1. **推送唤醒，且只认这一条路**：向一个 `claude/` 分支的开着的 PR 推送一次，中间不留任何人工评论。贴出：推送时间；该提交上 `baseline-gate` 完成时间；随后 `loop` 运行的链接，其事件类型必须是 `workflow_run`（不是 `schedule`、`issue_comment`、`workflow_dispatch`）；该运行里审查作业的开始时间和运行器名（应为 `mini-codex` 上的那台）；审查提交到该 head SHA 的时间。
2. **门禁**：该 PR 的 head 上出现由 `qf-loop-gate` 写的 `review/other-family`，GO 时为 success，NO-GO 或新推送后为 pending。
3. **反例**：普通协作者批准、同家族审查 App 批准、旧提交上的批准，都不能让状态变 success（`tests/test_loop_workflow.py::Gate` 已覆盖脚本逻辑，现场各做一次）。在分支上写一个读 `REVIEWER_KEY` 的工作流并推送，确认读不到。
4. **复算**：贴一份 `recompute.json`：`base_ran`、`head_ran` 都为 true，列出跑了哪些测试，钱路测试在内。
5. **额度**：人为制造一次额度用完（例如用无额度的账号登录一台运行器），记账作业在环状态议题打 `quota:<家族>` 并写“额度用完”，下一轮扫描不再派该家族；再审一个正文里写着 quota 的 PR，确认不误停。
6. **停机**：`tools/loop/stop.sh` 退出码 0，读回四项全对。
7. **重启自启**：重启 Mac mini 后两台运行器在线。

## 合入规则

本片只装唤醒与审查（设计第一步）：`review/other-family` 只作信号，不加进必过检查，合入照现行规则由 Main 做；门禁对没有审查 App 批准的 PR（包括现有身份的审查）写 pending，只是提示。

以后要把它加为必过检查（设计第二步），那是合入授权的改变，等本片验收通过并由明山按路线图改授权后再做；届时来源限定为 `qf-loop-gate` 这个 App（按它的 App id），只对 main 生效。只限定“来自 GitHub Actions”不够，任何分支上的工作流也算 GitHub Actions。

- 同一 head 已有本家族审查就不再调模型；那次审查若被撤销（dismiss），要等下一次推送才会重审。
