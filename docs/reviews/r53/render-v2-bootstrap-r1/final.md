# Verdict: **GO**

## 结论与范围

- **审查对象**：reviewed_commit `180872d53608403525f660a53574848b1d64ab19`，base `9dc8de33b7e277fdf49ec00366102054e0084387`。共 6 个改动路径和 6 个声明依赖。本次由 acacf/v1 控制，新 gate 只作为被审数据，不自证。
- **结论**：本次未发现阻断项，Blockers = 0。下列 F1–F5 均为非阻断，不是本 GO 的附加条件。
- **GO 的边界**：本 GO 只是源码审查结论。它不代表以下任何一项：
  - 实际 PR CI 已通过
  - CONTROL_REF/CHECKER_SHA 已切换
  - 五项交付验收
  - 已完成 24h 窗口
  - LIVE/真钱许可
  - 平台分支保护
- **已核实的主要点**：
  - **v1 旧语义未变**：`rendered_input_v1` 与旧 `rendered_input` 逐行等价。`snapshot` 的 v1 输出不含 `render_format`，`subject_format` 拒绝 v1+render_format 混合。旧 48 项测试原样通过（check-00/01）。
  - **v2 绑定**：schema 与 render_format 同进 canonical hash，未知或交叉组合均拒绝（`tools/r53_review_receipt_gate.py:96-99`）。
  - **v2 输出内容**：完整 AFTER、完整依赖和每个改动路径的完整 unified diff 都在。BEFORE 已核 sha 和字节数，NUL/非 UTF-8 一律拒绝，不用摘要替代（`:164-187`）。
  - **diff 命令的防护**：已加 `--no-ext-diff --no-textconv --no-color --text --full-index --no-renames`、显式 myers/unified=3/前缀，`core.fsmonitor=false`，并清除 `GIT_EXTERNAL_DIFF`/`GIT_DIFF_OPTS`。
  - **只剥离函数标签**：正则 `^@@ … @@` 只能匹配 hunk 头，因为内容行都带 ` `/`+`/`-`/`\` 前缀，不会误删内容。
  - **帧边界不可伪造**：diff 输出行首不可能出现 `<<<`，BEFORE/AFTER 正文也逐件检查了 `^<<<`，所以 `<<<END GIT_DIFF>>>` 不可伪造。
  - **legacy 只放行 v1**：只有 v1 接受固定 acacf 标签，v2 只接受当前 pin；`self_pin` 仍强制当前文件 hash（`:359-360`）。native、身份、argv、effort、source_unchanged、全树、六件证据和 dirty 检查对 legacy 不豁免，有测试覆盖。
  - **200000B 上限**：v2 在 extract 和 verify-release 都有；新 extract 对所有格式都有。历史 v1 私有验证不追溯加限，与文档一致（`:190-192`、`:377`）。
  - **辅助文件一致**：
    - DOCS_ENTRY_VALIDATION 中只有 entry-contract 的 bytes/sha 变化，与 after 一致（da72f5ea…，2659B）。
    - pointer 为 58B 的 canonical 字节，目录名 `render-v2-bootstrap-r1` 符合正则。
    - 风险为 high，对应 Opus/high。

## 非阻断发现

**F1｜legacy 提取标签没有时间界限（P2）**
- 位置：`tools/r53_review_receipt_gate.py:14, 359-360`；`:190-192`
- 反例：切换到新控制后，Main 仍可用 git 历史中的 acacf extractor，对一个新的 v1 subject 用超过 1MB 的 prompt 提取，回执标为 acacf。
  - 新 gate 的 CI verify 会通过。
  - verify-release 对 v1 不检查大小，也会通过。
  - 结果是 Owner A 的 ≤200KB 约束，以及今后任何只加在 extract 里的加固，都能被这条路绕开。
- 不阻断的理由：stdin_sha256 本来就由 Main 的 capture 自报，此链在设计上就依赖 Main 诚实，并未新增可被第三方利用的放行面。
- 最小修法：legacy 只在 `merge-base --is-ancestor m['reviewed_commit'] <固定截止commit>` 成立时接受；或者 verify-release 对 v1 + 当前 pin 的回执也检查 200000B。

**F2｜literal pathspec 会匹配目录前缀（P3）**
- 位置：`tools/r53_review_receipt_gate.py:152, 158`
- 反例：base 中有文件 `x`，reviewed 中删除 `x` 并新增 `x/y`。此时 `full_unified_diff(path='x')` 的输出会同时包含 `x/y` 的新增 patch，`x/y` 的帧里又出现一次。
  - 内容没有遗漏，也不会误导审查者。
  - 但会违背文档中"每个 changed 路径的完整 diff"的一一对应，并且把各帧拼接后反向 apply 会失败。
- 最小修法：校验输出中每个 `diff --git` 头恰好对应 `a/<path> b/<path>`；或改用 `git diff-tree` 后逐条过滤。另加一个文件→目录的回归测试。

**F3｜文档声称"Git 版本留在原测试证据"，但提供的证据里没有（P2）**
- 位置：`docs/ops/r53-review-receipt.md:15`；证据 TEST_RECEIPT.json
- 反例：TEST_RECEIPT 只有 venv python 的 argv 和日志，没有 `git --version`，也没有 Python 版本。
  - 首次使用 v2 后，如果 Mini 升级了 Git，verify-release 会因 exact render 不一致而拒绝，排查时缺少原始版本证据。
  - 失败方向是 fail-closed，而且本次 bootstrap 不用 v2，所以不阻断。
- 最小修法：在测试回执里加 `git --version`、`python3 --version` 的原始输出与 sha，在首次 v2 使用前补齐。

**F4｜entry-contract 其余步骤本地未跑（P3，属发布前 CI 常规）**
- 位置：`.github/workflows/entry-contract.yml:52-69`
- 反例：TEST_RECEIPT 未包含以下步骤：test_r53_entry_docs、status_projection、pipeline_diagram（含 `--check`）、pipeline_consumers、r40、test_entry_contract、test_r44。
  - 若 test_r53_entry_docs 校验 workflow 路径表或 DOCS_ENTRY_VALIDATION 的格式，本地无证据。
  - 已有的 check-06 validator 输出与提交文件逐项一致，风险较低。
- 最小修法：合入前以该 PR 实际 GitHub entry-contract 运行的原始日志为准，不得以本地 8 项代替。另外，CI 只以非 -O 方式跑 receipt_gate 测试，可补一行 `-O -S`。

**F5｜bootstrap 载荷 ≤200000B 无法核验（P3，过程留证）**
- 位置：`docs/ops/r53-review-receipt.md` 中"旧v1完整render在200000B内审候选"
- 反例：acacf 的 extract 没有大小上限，PROCESS_KEYS 也没有 stdin 字节数字段，Git 证据无法证明本次 stdin ≤200000B。
  - 按各帧字节数粗估约 19.6 万 B，接近上限。
  - 本次输入各帧都有 END 标记，未见截断，所以不影响审查完整性。
- 最小修法：Main 在 01 或过程原件中记录本次 stdin 的实际字节数。若超过 200000B，本回执不满足 Owner A，需要拆分重审。

## 专项核查（无适用即写 N/A 并说明依据）

- **身份**：auth 安全字段为 firstParty、claude.ai、pro，与 auth_check 一致。init 要求 apiKeySource 为 none，Fast 为 off，modelUsage 必须是 firstParty 且模型精确匹配，这些逻辑都未改。effort 只是 CLI 请求的档位，不是平台证明。
- **秘密与私有原件**：v2 只读 tracked blob，暴露面与 v1 相同。原始 prompt、stream、auth 快照和 sandbox profile 仍不进 Git。没有新增密钥或凭据。
- **订单/风控/真钱/签名/上传**：本 diff 不涉及，N/A；本地研究的禁用状态不受影响。
- **状态、恢复、陈旧复用**：legacy 回执仍须满足 expected_base 等于当前 main、全树 digest 一致、base..HEAD 全差额一致，旧 GO 无法套用到新源码。
- **锁与输出隔离**：extract 用 `mkdir exist_ok=False` 和 `O_EXCL` 写入，未改。测试全部在临时仓库中进行，反向 apply 只在隔离的临时 Git 里执行。
- **历史已试基数、无假发现、lookahead/recursive、策略包、L4**：本 diff 不涉及，N/A。L1 skip-extra 保持 UNKNOWN。
- **原源与部署的说法**：文档标注为"候选，未采用"，DOCS_ENTRY_VALIDATION 为 `OFFLINE_R53_CANDIDATE_NOT_EFFECTIVE`，没有把部署或采用说成已完成。CI 合成 fixture 不代表研究结果或 Hub 验收。

## 测试证据核对

- **测试数量**：check-00/01 各 48 项，与 Gate 类方法数一致；check-02/03 各 13 项，与 Transport 类一致。
- **-O 模式有效**：gate 用 `need` 显式抛错，不依赖 assert，所以 -O 下的结果有意义。
- **源码绑定**：TEST_SOURCE_BINDING 显示前后都是 1378 个文件，sha 为 415e6651…，与 subject 的 source_tree 一致，porcelain 为空。文件中自述 `during_checks_atomic_capture_claimed=false`，没有冒称原子捕获。
- **预算检查**：check-07 显示 6 个文件、65740B，与逐件字节数之和一致。

## 分歧保留

F1 若由 Main 举证"capture 本来依赖诚实，legacy 不增加攻击面"，我同意不阻断。但应保留"今后 extract-only 的加固可被绕开"这一点作为待办，不要撤销。

## 本次可能漏检/误报/建议新增检查

- **可能漏检**：
  - 未运行代码，无法实测 GitHub runner 的 Git 版本下 `--output-indicator-*`、`--no-relative` 等参数是否被支持。不过 CI 的 verify 不做 render，影响只限 Mini 本机。
  - 未见 test_r53_entry_docs 和 test_r53_review_workflow 的源码。
  - 仓库本地 `.git/config` 的 `include.path` 以及环境变量 `GIT_DIR`、`GIT_CONFIG_PARAMETERS` 的继承属于既有面，未展开验证。
- **可能误报**：F2 在实际仓库中可能从未出现文件与目录互换；F5 的字节估算有误差。
- **建议新增检查**：
  1. legacy 回执的 reviewed_commit 截止祖先检查及其负例。
  2. 文件→目录、目录→文件以及 typechange 的 v2 diff 帧一一对应测试。
  3. 测试回执强制包含 `git --version` 和 `python3 --version` 原文。
  4. process 记录 stdin 字节数（新字段需另行审查）。
  5. CI 增加 receipt_gate 测试的 `-O` 运行。
  6. 每次审查记录实际 prompt 字节数，与 Owner A 的 200KB 上限对账。

INPUT_SOURCES.json SHA256: 41231bc0c4858f2368d717a75233f14dc97956fd45abf6e430378eef6f76ed4d
Blockers: 0