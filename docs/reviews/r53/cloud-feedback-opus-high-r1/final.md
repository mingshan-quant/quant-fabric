# Verdict: **GO**

**审查对象**

- 审查 commit：`581ff8bb150c3e7b7e615155982462e35d2f8b7b`
- base：`d0f4bd788d4bd62c9f60a0cdc02a62dd9b02641b`（实际已合并的 Main）
- 档位：risk=high，原因是改动涉及 `tools/` 和 `tests/test_r53_` 前缀，对应 Opus 5.5·high。审查只读，未使用工具。

**审查依据**

- 只依据本次提示中的完整 diff、依赖源码帧、证据帧和 Owner 原文。
- 不继承任何先前 GO，包括 Entry R6 GO 和 Hub R7 GO。
- 没有执行环境，所有 SHA 都只核对帧内是否一致，没有独立重算。

**结论**

- 本次五个路径的改动只覆盖三项修复：
  1. 云状态在 02、report、board 三处来自同一来源。
  2. report 保留全部 `current_cards`。
  3. 入口测试的变异副本限定为 31 个固定文件，并且每次用完立即清理。
- 作者记录只更新了一个既有 pin，pointer 只指向本次审查目录。
- 没有找到放行级的具体反例，阻断项为 0。

**本 GO 只是源码层面的工程审查 GO，不代表以下任何一项**

- 五项交付验收
- 24 小时窗口已完成
- 云切片验收
- Hub 采用
- Drive 发布
- LIVE 访问
- 平台分支保护

---

## 一、逐项核对

### 1. cloud_evidence 在三处视图一致

- **02**：`tools/r53_status_projection.py:103` 的 `render_current` 改用 `table(current_rows(s))`。
- **report**：`:171` 的 `render_report` 新增“当前状态”一节，同样调用 `current_rows(s)`。
- **current_rows**：`:141-147` 中，云切片行取自 `sourced_fact(s,"cloud_evidence")`，不再读取 `s["cloud_state"]`。
- **board**：`render_board` 本来就输出 `sourced_fact(s,"cloud_evidence")`。
- **结果**：三处同源。

反例核对：

| 输入 | 输出 |
|---|---|
| `cloud_state=VERIFIED` 且 `cloud_evidence=NOT_VERIFIED` | 02 和 report 都显示 NOT_VERIFIED，board 一致 |
| 只有 `cloud_state=VERIFIED`，没有 evidence | 三处都降为 UNKNOWN/UNKNOWN，不会把旧显示字段当作证据升绿 |

其他确认：

- `current_rows` 用 `+` 构造新列表，不修改输入 `s`；测试断言 `s == before`。
- 修复前的负例原件有 4 个 subTest 失败：`ORIGINAL_BEFORE_CLOUD_STATUS_COUNTEREXAMPLES_stderr`。
- 修复后 check-07（normal）和 check-19（-O）各 12 项通过。

### 2. 未解除的 current_card 在 report 中保留

- 修复前，report 只有“前后对比、研究产能、中枢业务、知识与发布”四节，`current_cards` 中只出现在卡片里的 RED 在 report 中消失。负例原件中 `SYNTHETIC_UNRESOLVED_FAULT not found` 可以证实。
- 修复后，`current_cards` 原样进入 report（`table()` 只把 `|` 替换为 `／`、换行替换为空格，这是既有行为）。
- `source_at` 保持原值，`as_of` 推后一天时显示“陈旧待核；不覆盖未解除故障”。
- 这符合 S14“历史绿不盖未解除红、source_at 不随刷新变化”。

### 3. 入口测试的变异副本有界

位置：`tests/test_r53_entry_docs.py:8-26`

- `FIXTURE_FILES` 正好 31 项：ACTIVE_DOCS 13 项，validator 的 support 10 项，本地链接目标 8 项。
- `mutate` 改用 `with tempfile.TemporaryDirectory()`，`return` 后立即清理。
- 旧实现用 `copytree(ROOT)`，会复制 `.work/dev-venv` 等未跟踪内容，并通过 `addCleanup` 延迟到用例结束才清理。r6 有约 35 个 subTest 累积副本，这就是云端 ENOSPC 的成因。

**31 项完整性逐项核对（本次重点）**

- `validate()` 读取 ACTIVE_DOCS 和 10 项 support，全部在列表中。
- 唯一的额外读取是 `(root/'docs/ENTRY_SOURCE_INDEX.json').exists()`。fixture 中该文件不存在，与真实仓库一致，这是正确行为。
- 我按 12 个现役文档逐条统计本地链接，共 48 条，与作者记录的 `local_link_targets_checked: 48` 一致：

  | 文档 | 链接数 |
  |---|---|
  | SOP | 4 |
  | AGENTS | 5 |
  | CLAUDE | 2 |
  | README | 5 |
  | ROLES | 3 |
  | CURRENT_STATE | 3 |
  | ENGINEERING_CORE | 6 |
  | OPERATING_BOUNDARIES | 5 |
  | HANDOFF | 1 |
  | REBUILD | 6 |
  | VERSION | 5 |
  | HISTORY | 3 |

- 链接目标涉及 `producer/INTERFACE.md`、`executor/USER_RUN.md`、`docs/RELEASES/index.json`、`core/release_template.json`、`tools/build_engineering_delivery.py`、`producer/node.example.json`、`producer/node_installation_v1.json`、归档 AGENTS、归档 index、`docs/sop/R53_MERGE_DIFF.md`，全部在 31 项中。
- CLAUDE 的锚点 `#代码审查claude` 在 ROLES 中存在。
- 逐个核对了旧变异用例的写入目标，全部在 fixture 内：AGENTS、CLAUDE、ROLES、SOP、README、PIPELINE、DRIVE_MAP、entry-contract.yml、VERSION_RELATIONSHIP，以及新建的 `docs/ENTRY_SOURCE_INDEX.json`。
- 列表中任一文件从仓库消失时，`shutil.copyfile` 会直接报 FileNotFoundError，不会被静默跳过。

**磁盘耗尽是否被隐藏**：没有。

- 新用例 `:27-41` 放置一个 2MiB 的稀疏未跟踪文件，并断言副本中没有 `.work`、总字节小于 500000、validate 只调用一次、副本已删除。
- 修正后的旧 helper 负例确实失败在 `:35`：`ORIGINAL_BEFORE_ENTRY_COPY_CORRECTED_OLD_HELPER_stderr`。
- 第一次负例退出码为 0，原因是整文件补丁里已经带有修好的 helper。Main 在 `BEFORE_ENTRY_NEGATIVE_SETUP_CORRECTION.json` 中如实保留了这次失误及更正，没有把它冒充为旧版失败。
- traceback 的行号 26、35、39 与“只替换回 5 行旧 mutate”的结构吻合。

### 4. 作者记录与 pointer

- `docs/DOCS_ENTRY_VALIDATION.json` 前后逐字段对比，只有 `tests/test_r53_entry_docs.py` 的 bytes 和 sha256 改变（13314/636bab… 改为 14893/ad263a…），其余字段完全相同。
- `tests/test_r53_status_projection.py` 和 `tools/r53_status_projection.py` 不在 validator 的 support 中，本来就不需要 pin。
- 第 3 号检查（validate_current_entry，带 check_record）退出码为 0。
- pointer 的 canonical 内容为 `{"receipt_dir":"docs/reviews/r53/cloud-feedback-opus-high-r1"}\n`，我逐字计数得到 63B，与帧一致。目录名 27 个字符，符合正则。
- 本次改动包含 high 前缀路径，pointer 豁免对风险档没有影响，仍为 high。

### 5. R16 已发布快照的兼容性

- snapshot 帧的 sha 为 `805ff2…`，与 R16 全文读回回执一致。
- 新 report 只多出一个插入点，内容为 `current_rows(R16)`，由以下几部分组成：
  - 3 张卡片
  - 模拟槽行：`1；占用者既有native bot；所选run UNVERIFIED`，加上 `simulation_source`
  - 七天余量行：`capacity_7d`，NOT_VERIFIED
  - 云切片行：`cloud_evidence`，NOT_VERIFIED
- 以上与 `CURRENT_R16_REPORT_ADDED_BLOCK.md` 逐行吻合。
- 02：R16 的 `cloud_state` 与 `cloud_evidence.state` 都是 NOT_VERIFIED，云切片行的值不变，所以 02 逐字节不变的结论成立。
- 00 和 board 的代码路径没有改动。
- 后续发布须另行取得全文读回证据，本 GO 不预签。

### 6. 测试是否真实运行

- 审查克隆位于 581ff8，运行前后的 tracked 树都等于 subject 的 `source_tree`（`eecd2383…`），工作区干净。
- 31 条命令全部退出码为 0，覆盖 normal 和 -O 两种模式，包含 budget 检查、`diff --check`、diagram 检查。
- jsonschema 用例沿用原有 skip，未计为通过。
- 本地 Python 为 3.9.6；私有准备阶段另用 3.12 跑过。

---

## 二、Owner 规则与十个固定反例

- 本 diff 不涉及身份、密钥、订单、风控写者、恢复、L4/打包、研究或资金。
- 本地研究的签名、上传、真钱开关保持关闭。
- L1 `--skip-extra` 未触及，保持 UNKNOWN。
- **#8 锁与输出隔离**：变异副本由共享的整仓复制改为每次独立的临时目录且立即清理，方向正确。
- **#5 缓存冒充新执行**：不适用。修复前负例的原件已保留。
- **#10 聊天外补充导致分叉**：云切片的三项发现以原件 `HISTORICAL_ORIGINAL_THREE_FINDINGS.json` 进入，日志截断如实保留，没有被改标为新的云端验收。
- **S14 和 S17**：02 仍不超过 3000B，长 hash 和机器路径过滤没有改动；超限时拒绝而不截断。

---

## 三、发现（均为非阻断）

**N1　fixture 完整性缺少自检，未来新增依赖可能被静默遗漏**

- 位置：`tests/test_r53_entry_docs.py:8-26`
- 现状：31 项目前是完整的（48/48 已核）。旧做法是整仓复制，完整性由构造保证；新做法没有补偿性断言。
- 反例：以后有人在 `docs/HISTORY.md` 中新增一个指向新跟踪文件的链接。真实仓库 validate 通过，但 fixture 中每次变异都会多一条 `local_link_target`。25 个用例仍全部通过，因为都是 `assertIn` 特定 issue；`assertNotIn('r53_active_display_spelling:PIPELINE.md')` 这类反向断言也会照样通过。
- 最小修法：新增一个基线用例，断言以下三点：
  - `copy_fixture` 后 `E.validate(fx, check_record=False)['issues'] == []`
  - `local_link_targets_checked` 等于对 ROOT 运行的结果
  - validate 返回的 `files` 路径集合是 `FIXTURE_FILES` 的子集

**N2　旧 helper 负例的临时源码字节未冻结**

- 问题：修正负例所用的“新测试加旧 mutate”临时文件没有留下字节和 SHA，只能靠 traceback 行号间接印证。
- 最小修法：以后此类临时回退要保存临时文件的原字节和 SHA，作为证据帧。

**N3　旧字段 cloud_state 被静默忽略，矛盾时没有提示**

- 位置：`tools/r53_status_projection.py:25-63`（validate 中不检查 `cloud_state`）
- 反例：上游仍写 `cloud_state=VERIFIED` 但 evidence 是 NOT_VERIFIED 时，视图正确显示 NOT_VERIFIED，但上游的陈旧写者不会被发现。
- 判断：这是设计选择（接受但忽略），结果是降级而不是升绿，所以不阻断。
- 最小修法：在 board 中附一个只读字段 `legacy_cloud_state_ignored`，或在文档中写明该字段已退役。

**N4　模拟槽行在 report 中出现两次**

- 位置：`tools/r53_status_projection.py:171`
- 说明：“当前状态”和“中枢业务”两节都包含模拟槽行。只是显示冗余，不影响语义。

**N5　新渲染器下 R16 report 的完整字节未作为原件冻结**

- 现状：只有新增块和摘要。我已从源码加 snapshot 推出结构一致。
- 要求：后续实际发布时，须保留新 report 的完整原字节和全文读回。

---

## 四、分歧

- **接受**旧 `cloud_state` 只作兼容输入、不作证据的处理（同 N3，属于设计选择）。
- **接受** Main 如实保留第一次负例退出码为 0 并另行更正的做法，不视为冒报。
- 没有其他分歧。

---

## 五、保持 UNKNOWN 或须另行取证

- 平台 CI（entry-contract 在 ubuntu-24.04 系统 python，repository-budget 在 3.11.15）尚未运行。
- r53-review-receipt 门禁依赖外部变量，属于工程门禁，不是平台保护。
- 云端原切片的日志有截断，不能作为新的云端验收。
- 以下项目本 diff 不涉及，均保持 UNKNOWN：
  - Hub 采用
  - Root 上传、stage、adopt
  - Drive 新一版发布与回读
  - 容量七天余量
  - research-01
  - 24 小时窗口
  - 五项交付

---

## 本次可能漏检/误报/建议新增检查

**可能漏检**

- 没有重算任何 SHA，包括 subject、记录 pin、R16 各件、新增块。
- R16 新 report 的 859B 是按代码结构推导的，没有逐字节复算。

**可能误报**

- N3 和 N4 偏向风格或设计问题，Owner 可以撤回。

**建议新增检查**

1. 落实 N1 的 fixture 基线零 issue 和 48 链接一致断言。
2. 给 report、board、02 增加一个三视图“同一 snapshot 下云切片、七天余量、模拟槽三行值逐一相等”的通用参数化测试。
3. 采用前，在平台 CI 上用 3.11 和 3.12 跑全部测试，并保留原始日志。

INPUT_SOURCES.json SHA256: fbf6a424f22cf8436849ea37b3d27c22ba29803ca924ec5a4fa1f9aa2dc9c449
Blockers: 0