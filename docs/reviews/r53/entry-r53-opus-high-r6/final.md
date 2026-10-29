# Verdict: **GO**

审查对象：`fe52b78e02d7315757b92112298f2ccb2a58b929`；base：`9a8a0d9e997aa746c4d4348830675e5ceb3a0f0e`。档位为 Opus 5.5·high，只读，未使用工具。

依据只有本次提示内的全部源码帧、证据帧、Owner 原文和执行回执。R6 回应文档我当作待检验的说法，没有当作结论；也没有继承 R4 的 GO。

**没有重算的内容**：本次无执行环境，以下哈希均未独立重算，只做了帧内一致性核对：

- subject canonical hash
- checker pin
- `R53_CODE_SHA`、`R53_AUDIT_SHA`
- `R53_DRIVE_MAP_SHA`、`R53_DRIVE_PARTS_SHA`
- framing 哈希

**内部一致性核对结果**：

| 项 | 核对结果 |
|---|---|
| source_tree 计数 | 1258 + 39 新增 − 1 删除 = 1296，与 `TESTED_WORKTREE_BINDING.all_tracked_files` 一致 |
| 新增 39 项构成 | 1 个 workflow、27 个归档、4 个 docs/ops 与 docs/sop、5 个 tests、2 个 tools |
| budget 改动数 | 62 = 39 新增 + 1 删除 + 22 修改，未超过 80 |
| checker pin | `tools/r53_review_receipt_gate.py` 的 after sha256 等于 `externally_frozen_checker_sha256`（`acacf9fd…`） |
| 工作树 | `HEAD_AFTER` 为 fe52b78，`STATUS_AFTER` 为空 |
| 测试结果 | check-03 至 check-18 全部退出码 0；check-14 列出 48 个测试，与源码中的测试方法数一致 |
| pointer 字节数 | 58B，等于 `canon({"receipt_dir":"docs/reviews/r53/entry-r53-opus-high-r6"})` 的长度（含尾部换行） |

**结论**：R5 的唯一阻断 B1 已按方案 A 正确修复，同时保住了 Owner 的 ordinary 档；N25–N34 在当前源码中逐项成立；E5、E6 已补原件。本轮没有找到放行级的具体反例，阻断项为 0。

本 GO 只是源码层面的工程审查 GO。它不等于以下任何一项：

- 门禁启用
- Drive SOP 指针切换
- 迁移、部署或业务验收

---

## 一、B1（方案 A）独立复核

### 实现位置

- `tools/r53_review_receipt_gate.py`：`POINTER_PATH` 和 `risk_for`，约第 72–78 行。
- `snapshot()`：约第 79–84 行。只有当 pointer 在 delta 中且有 after 时，才用 `git show --no-textconv reviewed:POINTER_PATH` 读取 after 字节，再传给 `risk_for`。

### 豁免条件

以下条件必须同时成立，缺一则不豁免：

1. `receipt_dir` 符合 `docs/reviews/r53/[a-z0-9][a-z0-9-]{7,63}`。
2. `pointer_after == canon({'receipt_dir': receipt_dir})`。由于 canon 带尾部 `\n` 并排序键，多键、重复键、空白差异都会失败。
3. tree 行的 `mode=='100644'`，且 `bytes`、`sha256` 与这份 after 字节一致。tree 行来自 no-replace 的 cat-file，并已逐 blob 核过 SHA-1 身份。

满足条件时，只豁免路径 `POINTER_PATH` 自身。其他 `HIGH_EXACT` 或 `HIGH_PREFIX` 路径照常升为 high；`requested=='high'` 也照常为 high。

### Ordinary 档是否真的可达

一个 README 错字 PR 的典型 delta 是 `README.md`、pointer 和 `docs/DOCS_ENTRY_VALIDATION.json`（validator 记录 README 的 pin，必须同步）。三者都不在高风险集合中，因此判为 `ordinary`，对应 `MODELS['ordinary']=('claude-sonnet-5-5','medium')`。这与 Owner 原文“默认Sonnet 5.5·medium”和“额度…低风险工作继续”一致。

`REQUIRED_DEPENDENCIES` 只进入 dependencies，不参与风险判定。

### 完整差额绑定是否保留

- pointer 仍在 `changes` 和 `source_tree` 中，没有被列入六个证据豁免文件。
- `check_source` 用同一 `receipt_dir` 重算 snapshot，要求与 subject 全等。
- 当前 HEAD 树必须等于 `source_tree`，base→HEAD 的完整 diff 必须相等。
- workflow 读取的是 HEAD 中的 pointer。它与被审 pointer 字节相同，否则会报 `LATE_SOURCE_OR_CONFIG_MODIFICATION`。
- pointer 本身只决定 CI 去哪个目录取回执。任何回执都必须绑定当前 base（经 API 核对为 main tip）、全树和原生 GO，所以 pointer 值造不出误放行。

### 测试实际断言（不是只看测试名）

| 测试 | 断言内容 |
|---|---|
| `test_canonical_pointer_with_readme_is_ordinary_but_still_fully_bound` | 判 ordinary；changes 恰为 `{README.md, pointer}`；after sha 等于 canon；Sonnet 提取、提交、verify 通过；随后改 pointer 再提交，报 `LATE_SOURCE` |
| `test_canonical_pointer_does_not_lower_business_change` | 改 `producer/x.py` 时判 high |
| `test_wrong_subject_directory_pointer_never_gets_exemption` | 目录不一致时判 high，且 Sonnet 提取被拒 |
| `test_noncanonical_extra_fields_and_executable_pointer_remain_high` | 尾部空格、额外键、重复键、755 权限均判 high |
| `test_deleted_existing_pointer_is_not_exempt` | 删除 pointer 时判 high |

**结论**：B1 证实已修复，没有找到绕过反例。

---

## 二、R5 的 N25–N34 及 E5–E7 逐项复核

| 项 | 判定 | 当前源码证据 |
|---|---|---|
| N25 | 已修 | `SOP.md` S36 写“R53令立即吸收”；validator 的 r6 needle 与 `test_r6_preserved…` 有删除负例 |
| N26 | 已修 | S28 写“删除密钥并归档非秘密配置…秘密不归档”；有 r6 needle |
| N27 | 已修 | `rendered_input` 用 `(?m)^<<<` 拒绝任意行首 `<<<`；帧头带 `mode=`；有 6 种伪造正文负例和 symlink 120000 帧负例 |
| N28 | 已修 | 映射独立为 `docs/sop/R53_DRIVE_SUBCLAUSE_MAP.json`（25157B），字节 SHA 已钉死；MERGE_DIFF 降到 8301B；193 片段、P/R 标签和 framing 由 `drive_subclause_issues` 锁定 |
| N29 | 已修 | `docs/VERSION_RELATIONSHIP.md` 写“规则单正本候选…切换全文回读前仍以Drive为规则源”；validator 有 `r6_version_navigation_phase` 和负例 |
| N30/N31 | 已修 | 见下方明细 |
| N32 | 已修 | 见下方明细 |
| N33 | 已修 | S10 写“停领取同此限定”；有 r6 needle（措辞歧义见 N37） |
| N34 | 已修 | `HIGH_EXACT` 新增 `docs/OPERATING_BOUNDARIES.md`、`docs/CURRENT_STATE.md`、`docs/REBUILD.md`、`tests/test_pipeline_diagram.py`；`test_guard_documents_and_regression_tests_force_high` 覆盖 |
| E5 | 已补 | 见下方明细 |
| E6 | 已补 | 见下方明细 |
| E7 | 部分 | 只有本地 Python 3.9.6 日志；平台 CI 未运行，jsonschema 用例跳过（check-11 可见）。按采用前限制处理，不作为本轮阻断 |

**N30/N31 明细**

- S20 有 7 个 needle，S21 有 5 个，S22 有 8 个，S30 有 3 个。
- 替代片段中保留下来的细句也都钉住了：S2“再处理首断点、更新原账与01/02并登记候选”、S19“同因两小时无新证”、S17“不复制每次前像”。
- 测试按 `'S'+n+'. '` 前缀逐句删除每个 needle。S2 不会误匹配 S20–S29，因为第三个字符一个是 `.`，一个是 `0`。

**N32 明细**

- 长 hash 过滤已改为 `[0-9a-fA-F]{32,}`，判定前先剔除 `https://` URL。
- 负例覆盖 50 位大写、32 位大小写混合；28 位短 id 和证据 URL 内的 hash 可以通过。
- 我用 `STATUS_SNAPSHOT_V2.json` 手推 `render_current`，与 `STATUS_02_V2.md` 逐行一致：
  - 3363/4096 = 82.1%，触发 80% 告警；门槛文字为“七天余量未验；门槛未通过；全局计数≥80%告警”。
  - JST 源 02:40、生成 03:31。
  - 源龄约 51 分钟，判为“源时刻独立保留”。
  - 停留时长 18:31:10 − 18:13:44 = 17 分钟。
  - 模拟槽、七天余量、云切片三行都来自快照字段。

**E5 明细**

`OWNER_INITIAL_R51.txt` 交付5原文是“满14完整日且恢复资料独立保管后删除”。S28 正文以它为来源，且范围更严（适用差异见 N36）。

**E6 明细**

- 实际 init 的 25 个键都在 `INIT_KEYS` 内。
- result 元数据的 25 个键都在 `RESULT_KEYS` 内。
- usage 的 12 个键与 `USAGE_KEYS` 相同。
- 嵌套值未入帧，但白名单是 fail-closed，只有可用性风险，没有放行风险。

---

## 三、先前各轮项目复核（对照当前源码）

**R3-B1**：以下三处都在，validator 的 `money_boundary`、193 片段 needle 和 framing checks 都有删除负例（check-06，24 项 OK）：

- S26：对账异常停新开且未知订单不换ID盲重下。
- S11：兼容回退，保数据、账、去重和 outbox，不倒账或成交。
- S7：终态且订单对平才算结果。

**E4**：board、view_contract、status_v1 及 schema 已列入 dependencies。`test_r53_pipeline_consumers`（3 项）和 `test_r40_windows_board`（19 项）实际运行。命名表行 `|研究…`、`|Main|` 不会命中 `"| \`"`、`"| P"`、`"| M"`。

**B1–B5（R2）**：

- 风险表覆盖 `tools/`、`producer/`、`core/`、`adapters/`、`runtime/`、`deploy/`、`governance/`、`.github/`、`docs/sop/`、`docs/ops/`、`tests/test_r53_` 等。
- git 调用统一使用 no-replace 和隔离配置，并逐 blob 核 SHA-1。
- argv 为精确固定列表，单元素 ≤128B，`PROCESS_KEYS` 白名单。
- 历史测试标为 `HISTORICAL R44 … not current acceptance`、`LegacyR44*`、`test_legacy_*`，由 AST 断言。
- 不加载影子 checker。

**N8–N24**：

- 回执必须由 HEAD 跟踪且与工作树相同。
- sandbox profile 的 hash 在 extract 和 verify-release 时用实际文件核对，正文不进 Git。
- 只允许 merge commit 或 fast-forward。
- 满额判“已满”，超额判“超限”，两者都禁止上传和并发。
- native init/result 有已知键投影和 PII/秘密正则。
- 拒绝 assume-unchanged 和 skip-worktree 标记。
- entry-contract 运行 gate、workflow 静态测试和 board 测试；validator 要求这些步骤存在。

**N1–N22（专项）**：在当前 S2、S3、S6、S7、S10、S11、S14、S15、S16、S17、S19、S28、S29、S36 中逐句仍然成立，P/R 为 181/12。R4 整包 GO 漏检专项反例，Main 已记为漏检，未用 GO 覆盖专项结论。我同意这个处理。

---

## 四、Owner 关注点核对

- **永久资金边界**
  - S16、S20、S21、S23、S24 与 base 语义一致。
  - S25 保留常设的 500USDT、20%、40%、10%、杠杆 3 倍，另加“本轮另维持1倍且单笔名义不超50USDT”。
  - S26 增加对账停新开、不换 ID 盲重下。
  - 没有任何放宽。
- **受保护组件与云端权限**
  - S3 保护 214、Host、Guard、现役 FT、原数据、私钥、账和 outbox。
  - S27 写明经核 environment_id 与仓库绑定、配置原文入 tools/cloud、最多两项切片，不给私钥、生产写权、Google 授权或工程定时，只读不扩权，不新建或复活任务。
- **自然触发与恢复**
  - S6：两次自然触发、一次受控在途恢复、不人工造批、串行基线后 2 再 4 金丝雀。
  - S12：先收容原恢复者。
  - S30：时限不重置。
- **14 日保留与 Jev**
  - S28：禁用或隔离、恢复实测、满 14 完整日且无引用、恢复资料独立保管。
  - Jev 仅按 R53 §6 的例外处理：删除密钥并归档非秘密配置，秘密不归档。
- **通信与 QQ**：S10 写明通信须沿已登记 producer 的可信 HTTPS；QQ 只限受限工件传输不可用时的一次性导出和停领取，且不向真人派工程、不绕过平台拒绝。
- **实质降级须先过独立审计**：S36 写“获GO前不得发布或采用该降级”。
- **模型四层与 ROLES 目标**：S4“模型四层、原证和能力日期按ROLES记录，未核UNKNOWN”；D4.p2 指向 ROLES 独立审计小节中的“不写代码、不派工、不碰资金”。
- **Owner 两节 Claude 原文与 10 条反例**：逐句目测与 OWNER_R53 第 7、8 条一致，只有标题层级等格式差异；哈希常量未重算。
- **阶段纪律**：validator 硬写 `OFFLINE_R53_CANDIDATE_NOT_EFFECTIVE`，adoption 与 readback 均为 false。AGENTS 和 VERSION_RELATIONSHIP 都写明“切换回读前 Drive 为规则源”。
- **PR 执行安全**
  - 触发方式为 `pull_request_target`，权限只有 `contents: read`，`persist-credentials: false`，submodules 和 lfs 关闭。
  - 只执行外部 `CONTROL_REF` 中经 `sha256sum --check --strict` 核过的 checker，以 `-I -B -S` 在 `RUNNER_TEMP` 运行，不执行 PR 代码。
  - workflow 整体由 `TARGET_SHA256` 和运行体白名单钉住。
- **其他**
  - 不存在 hash 循环，仅含回执的提交不改变 subject。
  - 二进制改动 fail-closed。
  - 声明 artifact 却缺字节时拒绝。
  - Git 不接收 prompt、thinking、凭证或原流。
  - 不声称平台签名（`effective_effort_platform_attested=False`）。
- **渲染器**
  - `source_at` 晚于 `as_of` 时拒绝；超过 2 小时标“陈旧待核”。
  - 显示单槽和占用者；三维容量任一 ≥80% 都告警。
  - 02 上限 3000B、00 上限 2000B、report/board 上限 50000B，超限只拒绝不截断。
  - 先校验再建目录，不留半成品。

---

## 五、非阻断发现（建议后续同批修）

**N35 历史归档和历史夹具可以在 ordinary 档被改动**

- 位置：`tools/r53_review_receipt_gate.py` 约第 11–17 行（`HIGH_EXACT`/`HIGH_PREFIX`）。
- 反例：一个 PR 只改 `docs/archive/entry-pre-r53-9a8a0d9e/SOP.md`，或 `tests/test_entry_contract.py`（它是 test_r44 的基类夹具），申报 ordinary 后可用 Sonnet 回执。这样会改写“历史只保原字节”的归档。目前只有归档的 `ENTRY_SOURCE_INDEX.json` 被 `R53_OLD_INDEX_SHA` 钉住。
- 最小修法：`HIGH_PREFIX` 加入 `docs/archive/` 和 `tests/test_entry_contract`；或在 validator 中钉住归档清单的 SHA。

**N36 S28 对 Git 的 14 日要求严于 Owner 初始交付5**

- 位置：`SOP.md` S28。
- 问题：Owner 原文写的是“Windows退出且恢复材料独立保管后打恢复tag，移出runtime/worker、adapters/windows”，没有给 Git 设 14 日。S28 统一要求 Git 与运行物都满 14 完整日。
- 判断：这是收紧，不构成降级。但会推迟 Owner 已授权的 Git 移出时点。
- 最小修法：在 MERGE_DIFF 登记这项收紧及其来源；如需回到 Owner 原口径，引用 OWNER_INITIAL 原文另行审查。

**N37 S10“停领取同此限定”存在歧义**

- 位置：`SOP.md` S10。
- 反例：受限工件传输可用但无法下达停止指令时，按字面停领取不能走 QQ。停止领取是安全动作，这样反而增加阻力。R51 A 只限定 QQ 用途，没有把停领取挂在“传输不可用”条件上。
- 最小修法：改为“停领取同受已核项目会话、固定小附件及唯一命令限定”。

**N38 帧分隔符检查只识别 `\n` 换行**

- 位置：`rendered_input`，约第 103 行。
- 反例：正文中以 `\r<<<END SOURCE>>>` 或 U+2028 分行，在某些渲染下会被视为新行。这只误导审查者，不影响绑定。
- 最小修法：同时拒绝 `[\r\u2028\u2029]<<<`。

**N39 `docs/ops/r53-review-receipt.md` 路径计数过时**

- 问题：文中写“至多4实现/文档路径＋1实际指针＋6small证据=11路径”，实际本 PR 已有 62 项改动。
- 最小修法：删去这句或改为引用 budget。

**N40 字节余量仍然极小**

- `SOP.md` 为 16368/16384B（余 16B），`PIPELINE.md` 为 2995/3000B（余 5B）。下一轮任何纠正都放不下。
- 最小修法：先规划 SOP 的白话压缩，或在不放宽上限的前提下调整措辞；或者给 validator 加余量预警。

**N41 GH_READ_TOKEN 在 checker 运行时仍在环境中**

- 位置：`.github/workflows/r53-review-receipt.yml` 的 env 块。
- 问题：token 只用于 base tip 的 API 核对，但整个 step（包括冻结 checker 和 git 子进程）都能看到它。目前没有执行 PR 代码，所以只是纵深加固。
- 最小修法：把 API 核对拆成单独 step，只给该 step 注入 token。修改后须同步更新 `TARGET_SHA256` 和 `APPROVED_RUN_BODY`，并重新审查。

**N42 `native-init.json` 中的机器路径会进入 Git**

- 问题：init 元数据的 `cwd`、`original_cwd` 和 plugins 路径含本机用户名与目录。它们不是秘密，也不违反“Git 不收 prompt、thinking、凭证、原流”。
- 最小修法：记录为已知事项；如需最小化，可只对这两个字段写入 hash，但须同步修改 sandbox argv 的核对方式。

---

## 六、与 Main 的分歧

- **接受** Main 对旧 N3 的立场：实测超限应渲染为硬告警并阻断准入，不拒绝渲染，这样不隐藏未解除的故障。
- **接受** 单模型 usage 按 fail-closed 处理。
- **接受** B1 方案 A。它不降低安全性，因为 pointer 仍在全树和完整差额中，且只决定回执目录位置。
- 本轮没有新的分歧。

---

## 七、未采用的部分与限制（保持 UNKNOWN 或另行取证）

- **运行与迁移**：research-01 注册、旧身份冻结、Hub 容量与七天余量、模拟槽实际业务状态、完整反馈游标与 ACK、Hermes 升级、迁移五项、新 environment_id、Jev 退役，均为 UNKNOWN。Dot 两个旧定时按“Owner报告已删”记录。
- **门禁 NOT_ACTIVE**
  - 启用需要三步：经审的 bootstrap 合入；外部设置 `R53_REVIEW_GATE_CONTROL_COMMIT`/`R53_REVIEW_GATE_SHA256`；实际读回。
  - 没有分支保护，只是工程门禁，管理员可以绕过；不是平台签名或防伪。
  - xhigh 专项输出无法作为门禁回执提取（门禁固定为 high 或 medium），只能作为 Main 保留的原件。
- **Drive 与知识库**：SOP 指针未切换，00 未发布；02 须由本 commit 的渲染器生成后另行全文回读。
- **测试环境**：平台 CI 未运行；本地为 Python 3.9.6，CI 是 3.11.15 或 ubuntu-24.04 系统 python；jsonschema 用例跳过。
- **合同冲突（另案）**：`producer/INTERFACE.md` 和 `executor/USER_RUN.md` 仍是 Windows/CodeBuddy 时期叙述，并允许 TEST 包把 lookahead 写成 UNKNOWN，与 S3、S8、S32 冲突。

---

## 本次可能漏检/误报/建议新增检查

**可能漏检**

- 未重算任何哈希。Owner 原文一致性和 193 片段的 Drive 还原靠目测与帧内一致性，只抽查了部分条目的完整还原。
- 真实 CLI 嵌套元数据值（agents、capabilities、skills 等元素的类型）没有入帧。如果是对象，extract 会 fail-closed。这是可用性风险，不是放行风险，未实证。
- 没有逐条对照 Owner R51 交付细则与 SOP 的全部细句，例如 DSR/PBO 试验基数不清零只在 S8/S9 中间接覆盖。

**可能误报**

- N36、N37 属于措辞和适用范围问题，Owner 如认为合理可以撤回。
- N41、N42 只是加固建议，当前没有放行路径。

**建议新增检查**

1. `docs/archive/` 和历史夹具升为 high，或钉住归档清单 SHA（N35）。
2. 帧检查覆盖 `\r`、U+2028、U+2029 后接 `<<<` 的情况（N38）。
3. 对 SOP、PIPELINE、MERGE_DIFF 的字节余量低于 1% 时预警（N40）。
4. 首次真实提取后，把 init/result 的嵌套类型清单入档，与白名单对照（E6 延续）。
5. 平台 CI 上用 3.11/3.12 实跑全部测试并保留原始日志后再采用（E7）。

INPUT_SOURCES.json SHA256: 7f26ebce75ca55fa238c2feed9891696c9d478c2935605f2d2bcc8a672cc1110
Blockers: 0