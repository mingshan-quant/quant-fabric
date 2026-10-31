# Verdict: **GO**

**审查对象**

- reviewed commit：`2890c8d71f641d063300de32aa86efdf4f0548f8`
- base：`e351eb7378ac25f8dba322e206abed96971b3ba6`（actual Main，未 rebase，不是 merge 提交）
- risk：high
- 改动：3 个文件
  - `docs/ops/r53-review-pointer.json`
  - `tests/test_r53_sop_authority.py`
  - `tools/r53_sop_authority.py`

**审查方式**

- 模型 Opus 5.5（claude-opus-5-5），只读。未调用任何工具，未连接 SSH、Drive 或 MCP，未写文件。effort 以调用方 process 记录为准，本文不自报。
- 所有输入均按数据对待。所有 SHA256 和 git blob 都**未重算**，只做了帧内交叉核对和逐字节手算。
- R1 NO_GO 保持不可变。不继承 R6、API1、R1 或 PR120 的任何 GO。
- 本 GO 只针对 2890 源码审查本身，不代表发布、采用、Drive、业务、迁移或资金验收。

**结论**

R1 的阻断项 B1 已用与阶段无关的全仓 Python AST 负例修复。E1（全量反向 grep 加 workflow 全文）和 E2（2890 上正常模式与 `-O` 各跑 29 项 `-v`，Python 3.12.14）都已用原件补齐。

本轮全量复核新代码，没有发现放行级反例。下文 7 条均为非阻断项。

---

## 一、R1 处置逐项核对

| R1项 | 处置 | 核对结果 |
|---|---|---|
| **B1** | 新增 `tests/test_r53_sop_authority.py:141-161` | 成立。<br>• 扫描 `git ls-files -z -- '*.py'`，覆盖全仓 `*.py`，因为 pathspec 中的 `*` 可跨越 `/`。<br>• 只排除模块自身和本测试两个精确路径。<br>• 检查范围包括 `Import` 的 split 精确段、`ImportFrom` 的 module 段或 alias 名，以及任意字符串常量。字符串常量这一项覆盖了 `spec_from_file_location`、`__import__` 和 `import_module` 的字面量写法。<br>• 4 个正例和 1 个反例对照都在 `:151-155`。<br>• 与阶段无关，删除理由不再适用。<br>• 2890 实跑结果：`test_tracked_python_consumers_do_not_load_historical_sop_api ... ok`（normal 和 -O 均是）。 |
| **E1** | 三项全量反向 grep（10802B）和 `*.py` grep（2154B）原件，rc=0 | 成立。<br>• 命中范围只有：workflow `:16,17,63,64`、API1 历史 INPUT_SOURCES 和 final.md（数据）、本测试、模块自身。<br>• PR120 的 `producer/runtime_context_v1.py`、`tests/test_r53_local_n1.py`、`mini-local-n1.yml` 都没有命中。<br>• `entry-contract.yml` 全文已列入 dependencies。 |
| **E2** | 2890 上 `-I -B ... -v` 与 `-I -B -O ... -v` | 成立。<br>• 两份 stderr 各 4706B，29 行方法名逐一可见，均为 `Ran 29 ... OK`。<br>• 两份 stderr 只有耗时字段不同（6.898s / 6.807s），字节数相等，自洽。<br>• head 为 2890。API 与测试的 sha（`ed5bd1…` / `79d8f1…`）与 subject 的 after 一致。<br>• before/after 源码行相等，均为 1419。 |
| N1 | 只改 docstring（`tools:4`、`:40-43`、`:152-153`） | 接受，降为文档项。layout 仍不是来源或发布证明。 |
| N2 | `inspect()` 加 docstring 注明仅用于兼容（`tools:150-154`），phase 字面量不改 | 接受，非阻断。残余风险见发现 4。 |
| N3 | 推迟 | 接受推迟。实际后果见发现 3。 |
| N4/N5 | `:217-224` 对两个接口分别 mock 注入 `RecursionError`，`assert_called_once`；还原在 `finally:225` 中 | 成立。Python 3.12.14 的版本原件已提供。 |
| N6 | 29 = 27 未改 + 1 改动 + 1 新增 | 自洽。基线指 e662，不是 e351。口词不影响结论。 |
| N7 | `git ls-tree 1927 -- SOP.md` 原件 60B | 成立。<br>• 内容为 `100644 blob 9ca15266…\tSOP.md\n`，按 6+1+4+1+40+1+6+1 手算等于 60。<br>• blob 等于依赖帧中 SOP.md 的 `9ca15266…`。 |
| N8 | 不变 | 接受。`online_link_readback_verified` 恒为 False。 |
| B1 子项：OFFLINE 字面量归 validator 自身测试 | 处置 JSON 中**没有提及** | 处置有缺口，非阻断，见发现 1。 |

## 二、帧内一致性（手算）

| 项 | 结果 |
|---|---|
| pointer | 68B→66B。目录名从 32 字符变为 30 字符 ✓。66B 含尾换行 ✓。与 subject 的 `receipt_dir` 一致 ✓ |
| check-00 | changed 3，`66+18630+13254=31950` ✓，ok |
| check-01 | `diff --check` 输出为空（`e3b0…`）✓ |
| check-02 | 218B 手算一致 ✓。属于预期的审前 `REFUSED`（receipt 目录尚不存在），**不是**通过证据 |
| check-03 | 90B 手算一致 ✓。`RELEASE_PRIVATE_INPUTS_REQUIRED` 是预期拒绝，同样不是通过证据 |
| TEST_SOURCE_BINDING | sa-r3 中 1419 文件，tree sha 为 `834618…`，等于 subject 的 `source_tree` ✓。porcelain 为空 ✓ |
| PYTHON_VERSION | 134B 手算一致 ✓ |
| TEST29 stdout | 138B 手算一致 ✓。探针结果 `sanitized=UNKNOWN_UNVERIFIED` ✓ |
| 1064B 回执与代码常量 | state、`fixed_git_commit`、tag、tag object、drive id、`full_raw_readback_equal`、三项业务旗标、cold/pointer sha 和 pointer 字节数，逐项一致 ✓ |
| binding v2 的 11 键 | 与 `tools:79` 中 `expected_binding` 逐键逐值一致 ✓ |
| R6 receipt 五文件 | 与依赖帧中 INPUT_SOURCES、init、meta、process 的 sha 一致 ✓。`final.md` 为 `e8d8…`，与边界 JSON 和 R6 `process.final_sha256` 一致 ✓ |
| R6 subject | `reviewed_commit` 为 fe52 ✓。SOP.md after 为 16368/`dc16ae…`/100644，等于固定 SOP ✓ |
| R6 final 边界 | 首行 `[0,18)` ✓。倒数第二行 `[19005,19097)` 共 92B（27+64+1）✓。末行 `[19097,19108)` 为 11B，无尾换行 ✓。总计 19108 ✓。中段语义没有被 API 消费（`tools:120-123` 只比对首末行，`:104-105` 校验整体 hash） |
| 本地 tag | `61af4a…` → `1927a6…` ✓ |

## 三、新代码全量复核（不继承任何 GO）

- **单次读取**：`inspect:157`、`inspect_historical` 中回执只读一次，`:70-72` 对同一份字节先算 hash 再做严格 UTF-8 解析。测试 `:203-209` 和 `:259` 覆盖。
- **fail-closed**：
  - `:145` 的 except 覆盖了可达的异常类型（`TimeoutExpired`/`CalledProcessError` 属于 `SubprocessError`，`UnicodeDecodeError` 属于 `ValueError`）。
  - 外层 `:160` 兜住 `source_file` 和 `RecursionError`。
  - 可能触发 `AttributeError` 的路径，其对象都已被 hash 钉死或做过类型检查，因此不可达。
- **git 隔离**：`:65-68` 剥离全部 `GIT_*`，设置 `NOSYSTEM`、`GLOBAL=/dev/null`、`--no-replace-objects` 和 5s 超时，不重试。测试 `:167-181` 覆盖。
- **R6→fe52→1927 绑定**：`:109-119` 核对 subject 语义，`:131-134` 核对 cold read 的 `reviewed_source_commit` 和 `fe52:SOP.md == 1927:SOP.md`。测试 `:193-202` 和 `:236-251` 用解析层注入覆盖。
- **`inspect_historical` 不读当前 SOP**：`:178` 传入 None，`:138-139` 返回 HISTORICAL。测试 `:252-265` 断言 `SOP.md` 不在读取列表中；测试 `:125-140` 在改写 SOP 后结果不变。
- **采用旗标**：以下字段在两个接口中都是字面量 False，没有任何写路径：`entry_step0_complete`、`business_or_consumer_adoption`、`online_link_readback_verified`、`current_change_review_verified`。
- **gitfile 外指**：`:57` 读取 `<gitdir>/gitdir`；主仓 gitdir 下没有这个文件，因此抛 `OSError` 并转为 UNKNOWN。测试 `:271-277` 覆盖。真实 linked worktree 的情况由 `:226-235` 覆盖。
- **范围**：diff 未触及 SOP、ROLES、AGENTS、PIPELINE、validator 或 workflow，也不涉及密钥、订单、风控写者、root 包装或命令入口（Owner D 段边界保持）。

---

## 四、发现（全部非阻断）

**1. R1 B1 的子项"OFFLINE 字面量断言去向"未处置**

- **位置**：`tests/test_r53_sop_authority.py:125-140`，它替换了 base e351 同文件的 `:131-133`。处置文件 `R1_DISPOSITION…json` 的 B1 条目没有提及此项。
- **反例**：
  - 设想一个后续 PR 把 `tools/validate_current_entry.py` 中的 `'authority_phase':'OFFLINE_R53_CANDIDATE_NOT_EFFECTIVE'` 改为 `'GIT_SINGLE_CANONICAL_EFFECTIVE'` 字面量，但不 import 本 API，也没有新的 Drive 回读。
  - 这时 `:141-161` 不会触发，本文件 29 项照样通过。
  - `test_r53_entry_docs.py` 是否会拦截，帧内不可见。
- **不阻断的理由**：
  - 本 diff 不改 validator，任何改动该字面量的 PR 本身就要进入审查。
  - 被删的字面量与阶段耦合，而 Owner Step0 原文明确要求"SOP按真实切换回执标'现役'，校验器同步"，保留它反而与方向冲突。
  - R1 的实际反例（validator 采用本 API 的 phase）已被 AST 负例覆盖。
- **最小修法**：Main 在本轮回执的处置中写明二选一：
  - 引用 validator 自身测试中断言该 phase 的文件:行，并附 CI 原始日志；
  - 或声明该字面量将在 Step0 PR 中与 validator 同批更改，并在那个 PR 中附带新的负例（"无同版切换回证不得标现役"）。

**2. AST 负例只覆盖 `*.py`；非 Python 调用方只有一次性的 grep 证据**

- **位置**：`tests/test_r53_sop_authority.py:156`。
- **反例**：
  - 新增一个 workflow 步骤或 `*.sh`，内容为 `python3 -c "import sys;sys.path.insert(0,'tools');import r53_sop_authority as a;..."`，`:141-161` 不会扫到；
  - 或在 `.py` 中用 `'r53_sop'+'_authority'` 拼接动态加载。
  - 本次全量 grep 只证明 2890 这一个时点。`REVERSE_CLOSURE_CONTENT_CLASSIFICATION` 已如实承认这一边界。
- **最小修法**：在同一测试中追加 `git grep -n -z r53_sop_authority`，覆盖全部跟踪文本，并采用精确白名单：
  - `entry-contract.yml:16,17,63,64`；
  - `docs/reviews/**`；
  - 模块自身与本测试。
  
  白名单以外的命中一律失败。

**3. 被 hash 钉死的字段语义检查不可由测试区分（N3 推迟的实际后果）**

- **位置**：
  - `tools/r53_sop_authority.py:74-77`（业务旗标）
  - `:84-88`（receipt identity）
  - `:101-103`（review 文件名）
  - `:130-132`（cold commit）
  
  这些检查都位于 `:70` 和 `:125-128` 的 hash 钉住之后。
- **反例**：
  - 删除 `:74-77` 整段后，29 项仍然全部通过。
  - 原因是 `:55-62`（`test_historical_business_status_is_strict_false_int_zero_not_started`）改的是回执字节，在 `:70` 就已经失败，根本走不到 `:74`。
  - 因此测试名声称的"strict false/int zero"并没有被证明。
  - 一旦将来合法更换钉住的 hash（例如新回执），这些语义检查就成了唯一防线，却没有任何测试覆盖。
- **最小修法**：照 `:236-251` 的做法，用 `json.loads` 注入，对 receipt 和 cold 的已解析对象逐字段测试；或者输出内部原因码，并逐分支断言。

**4. 兼容接口 `inspect()` 对 2890 实际树仍返回 `ok=True` / `GIT_SINGLE_CANONICAL_EFFECTIVE`**

- **位置**：`tools/r53_sop_authority.py:142`、`:162-163`。2890 的 SOP.md 正是固定 blob `dc16ae…`。
- **反例**：
  - 任何绕过 AST 负例的调用方（见发现 2）都会读到 EFFECTIVE。
  - 而同一棵树中 `SOP.md:3` 写的是"未完成时仅为候选"。
- **缓解**：docstring 已注明"not for entry consumers"；`entry_step0_complete` 和 `online_link_readback_verified` 恒为 False；对象被 hash 钉死。
- **最小修法**：在 Step0 的 header PR 中，把 phase 改名为 `HISTORICAL_FIXED_BLOB_MATCH`，或者让 `inspect()` 只委托给 `inspect_historical`。

**5. CI 克隆中 tag 和 fe52 的可达性仍无原件**

- **位置**：
  - `tests/test_r53_sop_authority.py:18`：需要 ROOT 中存在 `refs/tags/r53-entry-20261030`；
  - `tools/r53_sop_authority.py:133`：需要 fe52 对象可达；
  - `.github/workflows/entry-contract.yml:51-53`：`fetch-depth: 0` 只会拉取 origin 上已有的 tag。
- **反例**：如果该 tag 没有推送到 origin，CI 中 fixture 构造会直接报错，CI 变红。这是 fail-closed，不会出现假绿。
- **最小修法**：采用前附 CI 原始日志，并在 CI 中加一步 `git cat-file -t fe52… && git rev-parse refs/tags/r53-entry-20261030`，打印原始输出。
- 平台 CI 未运行属于采用前的限制，不构成本次审查的阻断。

**6. 测试运行位置与审查克隆不同，规范化方式不同**

- TEST29 在 `~/.codex/worktrees/r53-source-core38/…` 中运行，check-00 到 03 在 `sa-r3/repo` 中运行，两处 head 都是 2890。
- API 与测试 sha 和 subject 一致，因此字节绑定成立。
- 但 `source_canonical_rows_sha256`（`60c17a…`）与 tree sha（`834618…`）采用不同的规范化方式，帧内只能核对文件数 1419 相同，无法交叉核对两者是同一组行。
- **最小修法**：两处统一输出同一种 tree 规范化 sha，或者直接在审查克隆中运行测试。

**7. `review['files']` 不要求五个文件齐全**

- **位置**：`tools/r53_sop_authority.py:101-105`。只做成员检查，缺键也能通过。
- 当前 review 回执被 hash 钉死，所以没有实际反例，影响只在形式上。
- **最小修法**：加 `set(review['files'])=={…5个…}`。

---

## 五、不认证范围

- 本 GO 不覆盖以下事项：
  - Drive 切换真实性：1064B 回执是 Main 自报，cold read 在 19:00 时仍为 `DRIVE_POINTER_NOT_YET_SWITCHED`；
  - Step0 入口纠错是否完成；
  - 业务、迁移、24h 观察、五项交付；
  - R306 gate 状态 `UNKNOWN_OR_FAILED` 且快照不一致，仍是运营阻塞；
  - 资金。
- R6 final.md 中段（19108B）没有审阅，按授权作为不透明的历史数据使用。R6 GO 不构成本次 GO。
- check-02/03 是审前拒绝，不能当作 receipt gate 通过；最终回执仍须实际经过 gate。

---

## 本次可能漏检/误报/建议新增检查

**可能漏检**

- 未重算任何 hash 或 blob，帧内的 sha 均按原样采信。
- 未见完整 1419 树；"无外部消费者"依赖 grep 原件和 AST 负例。
- 未见 `validate_current_entry.py` 和 `test_r53_entry_docs.py` 原文（见发现 1）。
- Owner 8297B 原文只看到选段（opening、Step0、A、D），选段以外若有约束本 diff 的内容会漏掉。
- 本载荷是否满足 Owner A 段"≤200KB"未逐字节计算，从帧内各段估算应在限内。
- CI 环境（ubuntu-24.04 的 Python 版本、tag 是否已推送）没有原件。

**可能误报**

- 发现 1：如果 `test_r53_entry_docs.py` 已断言该 phase，撤回。
- 发现 3：如果团队约定"被 hash 钉住的字段检查只是纵深防御，不要求测试"，降为文档项。
- 发现 7：在 hash 钉住期间没有实际影响。

**建议新增检查**

1. 全仓文本 grep 白名单负例，覆盖 yml、sh 和动态拼接（发现 2）。
2. receipt 和 cold 已解析对象的逐字段注入测试，或内部原因码（发现 3）。
3. CI 中打印 `git cat-file -t fe52…` 和 tag 解析的原始输出，并以 `-v` 留存日志（发现 5）。
4. 规定测试与审查在同一克隆运行，或统一 tree 规范化 sha（发现 6）。
5. Step0 PR 中 validator 自身的"无同版回证不得标现役"负例（发现 1）。
6. 把"删掉 `:74-77` 测试仍全绿"列入固定反例集，用于月度召回重测（"测试名声称与实际可达性不符"一类）。

INPUT_SOURCES.json SHA256: fb3c36dd760604862d2def9d68f9ea317e0bc1e427e9a5908d38e1e2502c6aed
Blockers: 0