# 连续环第一片：安装与验收（Main 执行）

设计见 `docs/CONTINUOUS_LOOP.md` v4。第一片只有扫描、复算、另一家族审查、门禁、记账；施工与发现作业在本片验收后再加。

## 安装

1. **两个审查 App**（组织设置）：`qf-claude-reviewer`、`qf-codex-reviewer`，只装本仓库，权限只有 contents 读、pull requests 写。把 App id 写入仓库变量 `CLAUDE_REVIEWER_APP_ID`、`CODEX_REVIEWER_APP_ID`，私钥写入仓库密钥 `CLAUDE_REVIEWER_KEY`、`CODEX_REVIEWER_KEY`。
2. **模型变量**：`CLAUDE_REVIEW_MODEL`、`CODEX_REVIEW_MODEL` 设为各家最高档模型名。
3. **两台运行器**（Mac mini Claude）：macOS 用户 `qf-claude`、`qf-codex`，各装一个自托管运行器，标签分别为 `mini-claude`、`mini-codex`，`svc.sh install` 开机自启；各自用户下登录 Claude Code / Codex，不放个人 GitHub 登录。读回两台在线。
4. **环状态议题**：开一个议题，打标签 `loop-status`，置顶。
5. **停机规则集**：建规则集 `loop-freeze`（目标 main，禁止更新，只有 Main 可绕过），状态设为关闭。`tools/loop/stop.sh` 找不到它就拒绝运行。
6. **工作流**：把 `tools/loop/loop.yml` 复制到 `.github/workflows/loop.yml`，第三方 action 钉到提交 SHA（`gh api repos/<owner>/<action>/git/ref/tags/<tag>`）。核对 `codex exec --help` 里 `--sandbox`、`--output-last-message`、`--json` 与 `-` 读标准输入仍然可用。

## 验收（每项贴运行链接）

1. **唤醒**：在 #1137 留一条人工评论，或向任一 `claude/` 分支 PR 推送（baseline-gate 完成后触发），无人点按，`mini-codex` 上的审查作业开始运行，并在该 PR 的 head SHA 上提交 APPROVE 或 REQUEST_CHANGES。
2. **门禁**：该 PR 的 head 上出现 `review/other-family` 状态，GO 时为 success，NO-GO 或新推送后为 pending。
3. **反例**：普通协作者批准、同家族审查 App 批准、旧提交上的批准，都不能让状态变 success（`tests/test_loop_workflow.py::Gate` 已覆盖脚本逻辑，现场再各做一次）。
4. **额度**：把一家的模型变量改成无额度的账号或人为制造额度错误，记账作业在环状态议题打 `quota:<家族>` 并写“额度用完”，下一轮扫描不再派该家族。
5. **停机**：`tools/loop/stop.sh` 退出码 0，读回四项全对。
6. **重启自启**：重启 Mac mini 后两台运行器在线。

## 验收通过后

在 main 规则集里把 `review/other-family` 加为必过检查，来源限定 GitHub Actions，只对 main 生效（独立审计 GO 的条件）。在此之前它只是信号，不挡合入。
