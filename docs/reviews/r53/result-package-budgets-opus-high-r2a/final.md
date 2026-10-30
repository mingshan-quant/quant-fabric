# Verdict: **GO**

**范围**：仅评审 commit `6694ff5c…`（base `32f63d41…`）把完整包预算与轻量结果预算分账的改动。本裁决不涉及部署、Step2 退出、新身份上传或生产 N>1。

**回执元数据**
- 审查模型：`claude-opus-5-5`。effort、认证与 Fast mode 状态以调用方记录为准，本侧无法自证。
- 输入清单 SHA256：`3b22b831…a41d8`
- 审查对象：`6694ff5c5aaecd138dfacd72a21300a6e7f35820`；source_tree 为 `63970617…894b`，与测试绑定前后快照一致。

## 判定依据

1. **语义正确性**
   - `package_retained_usage` 完整执行原有的包、恢复副本和 pending 完整性校验，然后在读取轻量账之前返回（`executor/rejected_retention_v1.py:157-158`）。
   - 包的六处准入比较全部改用 `total_retained_archive_bytes`（grep 输出行 338/462/754/868，以及 intake 292/306）。
   - 轻量结果只受自己的 4096/8192/8 MB 上限和磁盘闸门约束（`executor/research_result_v1.py:122-129`）。
   - 两条路径都在同一 SQLite 的 `BEGIN IMMEDIATE` 下执行，串行化没有变化。
   - 结论：分账符合 Owner Step2 原话“完整包与轻量结果分账”，也符合 SOP S9 中 8000000B 的规定。
2. **调用面兼容性**
   - 全仓 grep 中，`full_retained_` 和 `research_result_full_budget_required` 均为 0 命中，没有残留调用方会因参数被删而触发 TypeError。
   - `Intake.research_result(self, raw)` 签名不变。
   - 生产代码中没有调用默认组合口径 `retention_usage` 的地方，命中只出现在测试和冻结 fixture `f583` 中。
3. **失效模式**
   - 轻量账损坏不再阻塞包准入，也不再阻塞 `read_retired_payload` 的恢复读取。这属于恢复面的改进。
   - 包账的完整性校验没有削弱。
   - 逻辑总量由 64 MB 变为 64+8 MB。我的判断是：这是 Owner 指令下的容量分账，不属于 S36 所说的实质降低资金、权限或证据标准，因此不需要独立审计 GO。
4. **测试证据**
   - 共 22 次运行，即 11 个套件各以 `-O` 和非 `-O` 方式跑一遍，全部 OK，运行前后工作树均为 clean HEAD。
   - 日志内部一致：内容相同的日志哈希相同（12/13、18/19），内容不同的哈希不同（10/11 的耗时分别为 0.042 和 0.043）。
   - 各套件的 test 数在两种方式下一致。
   - 我人工估算了重建记录的长度，与 10473B 量级吻合。
   - 我抽查了 grep 行号与 after 源码，intake 的 24/28/292/319 行和 retention 的 160/163/169 行全部对齐。
5. **R2 分歧**：同意 Main 的处置。R1 的“扩写者 64 MB”与本次“A 仅分账 8 MB”是不同对象；本次 8 MB 正确。R2 原文保留，我不改变其计分。

## 发现（均不阻塞）

**F1｜低｜测试缺口**
- 位置：`tests/test_r41_capacity.py:373-388`
- 改写后，删表场景在 `research_result_v1.py:108` 的查找处就抛出异常，因此 `retained_usage` 中“表存在但列不符”的 `research_result_storage_schema_unknown` 分支已无测试覆盖。默认诊断口径 `retention_usage` 在轻量表缺失时的失败关闭行为同样无测试。
- 反例：将来有人把列集合比较放宽为 `issubset`，对 `ALTER TABLE research_result_transports_v1 ADD COLUMN x` 的写入就不再失败关闭，而现有测试仍会全绿。
- 最小修法：补两条用例。一条在 ALTER 增列后断言 `research_result` 抛出 `storage_schema_unknown`；另一条在删表后断言 `R.retention_usage(c)` 抛出 `storage_schema_unknown`，同时 `R.package_retained_usage(c)` 正常返回。

**F2｜低｜错误形态**
- 位置：`executor/research_result_v1.py:108` 先于 `:122`
- 轻量表缺失时向外抛出的是原始 `sqlite3.OperationalError`，而不是 ContractError。这一行为是改动前就有的，但现在被测试（第 378 行）固化了。结果仍是失败关闭、零写入；`api_v1` 的映射源码未提供，对外表现为 UNKNOWN。
- 最小修法：在 `receive` 的事务体中捕获 `sqlite3.Error`，改抛 `ContractError('research_result_storage_unknown')`，并同步更新第 378 行的断言。

**F3｜低｜部署前读者口径**
- 位置：`executor/rejected_retention_v1.py:159-164`
- 默认诊断键 `total_retained_bytes` 现在最高可达约 72 MB。仓库内没有任何读者拿它与 64 MB 比较。但仓库外的读者（Hermes、仪表盘、02 投影）为 UNKNOWN，这一点已申明。
- 反例：某个外部投影用 `total_retained_bytes / MAX_STORED_ARCHIVE_BYTES` 计算 80% 告警，会出现误报，或显示超过 100%。
- 最小修法：采用前核对所有消费者，确认它们分别用 `total_retained_archive_bytes` 对 64 MB、`total_research_result_bytes` 对 8 MB 计算。

**F4｜低｜证据工具**
- 位置：`rebuild_test_receipt.py:4,5,10,12`
- 校验全部依赖 `assert`。在 `python -O` 下这些断言会被剥离，文件照样写出，并且无条件打印 `exact_original_record_fields: True`。
- 最小修法：改为显式的 `if …: raise SystemExit(...)`，并且只在比对通过后才输出 True。

**F5｜信息｜grep 绑定**
- grep 在另一个 worktree 中执行，且未指定 rev，因此搜索的是工作树而非 commit。该 worktree 没有提供 clean 状态回执。抽查行号全部一致，没有发现偏差。
- 建议以后改用 `git grep … 6694ff5 --`。

## 范围提醒（不是本次缺陷，也不得冒报）

以下 Step2 退出项均不在本次改动中，不得以本 GO 代替：
- 跨越 4096 行的读写、重试和恢复（例如 `retire_one_unreferenced` 中的 `LIMIT 4097` 上界）；
- 轻量结果 80% 告警与背压（S9）；
- 索引、WAL、备份的物理计量；
- 七天余量。

另外，若 Main 已部署的 turnover inventory 中钉住了被改源文件的 hash，`enable_turnover`/准入会以失败关闭方式背压，需要按 S11 重新审查 inventory 后再采用。按 S11，PR 合入前仍需确定性 CI 原始日志，本次证据只是本地运行记录。

## 本次可能漏检/误报/建议新增检查

- **可能漏检**：
  - 我无法在本侧重算日志、重建记录和 grep 输出的 SHA256，只核了内部一致性和行号对齐，哈希比对需依赖冻结检查器 `fceea0be…`。
  - `tools/root_ops/research_executor/future_reader_entry_v1.py:26` 引用了 `research_result_v1.py` 的路径，其全文未提供；若它钉住了源 hash，部署时会失败关闭。
  - `api_v1.py` 对 `sqlite3.OperationalError` 的映射未见源码。
  - 内联后的 `setUp` 与原 `test_not_selected_retention.NotSelected.setUp` 是否逐字等价无法核对；另外 `self.production_mapping` 未被使用。
- **可能误报**：F2 是改动前就有的行为，若 `api_v1` 已统一处理 sqlite 错误，则降为信息级。
- **建议新增检查**：
  1. F1 的两条 schema 用例；
  2. 一条组合场景：包达到 64 MB、轻量达到 8 MB 的上限，并发交替写入，断言两边互不借用，且计数和字节精确；
  3. CI 中加入 grep 门禁：生产代码禁止拿 `total_retained_bytes` 与任何 `MAX_*` 常量比较；
  4. 证据工具禁止使用 `assert` 做校验。

INPUT_SOURCES.json SHA256: 3b22b831997ba1e6a7967ad4bd68f9cba15151ad38ce3c1216659065356a41d8
Blockers: 0