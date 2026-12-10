# 五项计数的离线证据切片

原件版本 `941d2e73d90a7b74db9049cf398d3f5c67be027a`。这套代码只读冻结文件，输出到 stdout。没有节点原账和原生覆盖凭据随本切片交付。五项现役全系统值均为 UNKNOWN。测试数据为合成数据；分组实测不证明采纳、收益或运行时部署。

|问题|原入口和准确边界|得到实数还需什么|
|---|---|---|
|采用后回滚率|宪法第 18 条、SOP S11/S21 把采用绑定消费者实际读回。建议、合入、上传成功没有此语义。|Main 从实际加载/回退回执导出产品、版本、采用 episode ID、时间，回退指向具体 episode；选固定队列窗口和可推翻的观察期。按观察期已经完整的采用为分母；浓缩给出未成熟数，零分母显示空值。|
|证据到决定时长|Mini 的 `core/producer/consume_feedback.py:584,674,701` 与 `core/producer/feedback_state.py:241` 可直接算 **已供 CURRENT_GET 的 ROUND_CLOSED 反馈键**。本程序读取已冻结的原生每键文件，也可从旧格式经既有只读 load 取对应映射。|其他提案或实验由每个决策消费者导出第一份完整证据实际可供决定的时刻和首次正式决定原引用。一个 case/version 表示一轮决定，重开使用新 case。完成样本给 p50、最近秩 p90，未决保条数与最长年龄。|
|按时淘汰率|PIPELINE §2 有冻结终点、终止、排空规则。SOP S32 的72小时指后继实跑，不能套为统一淘汰期。|实验写者导出事前到期的 RULE、失效条件实际 TRIGGERED、消费者的 ELIMINATED。以到期日入窗且届时已触发为分母，到点算按时，迟到和过期未办仍占分母；到期后才触发单列。|
|已产未采库存|Mini `core/producer/result_delivery.py:183,240,345` 和 Hub `executor/research_result_v1.py:191,316` 有交付和接收回执，含 RESEARCH_RESULT_ONLY 和 NOT_GRANTED。|Main 让相应产物写者和实际加载/采用消费者按同 scope、产品、版本核对。累计曾采用、从未采用、已明确关闭未采与仍待采用分报。采用后又回滚归回滚项。完整期初身份状态加窗内增量等价全史，不需回算老实验。|
|按机制族总试|Mini 粗筛 `tools/run_research_block.py:405,871,1007,1054` 的 blocks.jsonl 每终态一行；只复用一个冻结状态。alpha 原件 `tools/alpha_factory.py:1239` 有 family、id、attempt_id、status、redundancy；网格 `tools/research_batch.py:402` 将 question_id 写入 families[].rows，kind 在坐标上。|对普通重试覆盖的回执，保块终态数；恢复 SHA 相符的历史回执，可补完整坐标；可选新行有摘要时读按族状态次数。粗、细、模拟、反馈重试以及其他进程纳入总试需各自完整清单与原身份映射，不能外推粗筛。|

## 原生直接读法

在目录内执行以下命令。只读取导出的无钥快照，源路径由 Main 在原机制中提供，代码不连接 Mini 或 Hub。

```sh
python family_attempts.py /path/to/frozen-coarse --sha256 "$JOURNAL_SHA" --start "$START_UTC" --end "$END_UTC"
python feedback_latency.py /path/to/feedback-index.json --sha256 "$INDEX_SHA"
python operating_counts.py /path/to/operations-manifest.json --sha256 "$MANIFEST_SHA"
QF_COUNTER_SOURCE_ROOT=/path/to/quant-fabric python -m unittest -v test_counts
```

原生粗筛需 `blocks.jsonl` 及 `receipts/`；可选 `receipts_by_sha/<sha>.json` 指向被替换但已有原哈希保全的旧件。输入 SHA 是原快照拍摄时记录的值。按 `(start,end]` 的终态时间分窗。逐行校验 block_id、科学 spec 与新版 attempt 的前缀哈希/偏移；旧格式保日志行次数。DONE、WAIT、ERROR、INTERRUPTED、同块重试各列。块按 generator/grammar 系列，坐标按原生 family、xs:kind；原名未证等价的族分开。没有证据说明已运行多少坐标的 ERROR/WAIT 只算块尝试。两阶段确认内部算力不能算第二个科学假设。跨样本的独立试验数不从重复、变体或坐标数推断。

冻结回馈索引示意（文件及 SHA 替换成实际原件）：

```json
{"schema":"qf_native_feedback_latency_v1","start_exclusive":"2026-12-01T00:00:00Z","as_of":"2026-12-02T00:00:00Z","captured_at":"2026-12-02T00:00:00Z","records":[{"file":"state/feedback_records_v1/key-<original-filename-hash>.json","sha256":"<original-file-sha256>"}]}
```

直读文件中的 `result_key`、`receptions.first_event_sha256/received_at/identity/event/source_ref`，重建键及文件名，再按 `successor_followups.parent` 的 event/run/trade/package/sequence 绑定。SUCCESSOR_RESERVED 用 consumed_at，NO_ACTION_DIAGNOSTIC 用 disposed_at。相同键同字节重复输入只读一次；同键多个修订冲突返回 UNKNOWN，由持有者给同一切面。旧的 CURRENT_GET 源代码本身标全局覆盖 UNKNOWN_NO_FULL_STREAM_PAGINATION_V1。即使整个可见目录已收齐，输出也只报告供给的原生键。签名游标 `consume_feedback.py:1427–1440` 先写 disposed_at 后写 received_at，不能把它们的差当处理延迟。签名路径须有更早、语义正确的可用时刻。

## 四指标归一输入

`test_counts.py` 的 `Operations.run_fixture` 是可执行的完整样例。Manifest 字段为 schema=qf_offline_operating_counts_v1、scope、start_exclusive、as_of、followup_hours、streams。范围须在比较前冻结，观察期是该次审议的选择，不是新的运行规则。按 UTC 截止，事件引用按同 scope、case、version 与先后时钟检查；同一事件 ID 的完全相同重发只消费一次，冲突或断源只令受影响指标 UNKNOWN。

|流|原生义务与引用|
|---|---|
|PRODUCED、ADOPTED、ROLLED_BACK、CLOSED|写者原件和实际消费者回执。ADOPTED.ref 指 PRODUCED.id，ROLLED_BACK.ref 指 ADOPTED.id，CLOSED.ref 指 PRODUCED.id。每个生效安装一条 episode，每个产物版本一条 produced。|
|EVIDENCE、DECIDED|证据可用回执与决定事件，DECIDED.ref 指同轮 EVIDENCE.id。|
|RULE、TRIGGERED、ELIMINATED|事前规则带 due_at，触发 ref 指规则 ID，淘汰 ref 指触发 ID。每轮冻结规则一个 case，多个触发读最早一份。|

每条投影须含 `kind,id,case,version,scope,at` 及上表适用字段。另给相对路径 `original_file`、`source_sha256`、锚定原 JSON 对象的 JSON Pointer `source_locator`，以及逐一取回各规范标量的 `field_pointers`（id/case/version/at、适用的 ref/due_at）。`match` 是该台账的原生状态或类型谓词，须命中原文并归入这个流事先列出的 accepted_matches。需要提取或派生原生复合身份时由掌握其编码的原消费者审查映射，本切片不猜。

各流是独立 JSONL，manifest 指定 file/sha256、through、accepted_matches。完整历史用 from_origin=true。库存也可用 opening_state=complete_product_version_state、opening_at=start_exclusive：一份覆盖所有既有产品版本的机器期初状态，保每个初始版本的身份、历史是否曾采用及是否已关闭，和快照后该范围的全部增量，按上述身份抽成投影。只给一个库存数或仅给近期增量仍不足。该模式只用于库存。

覆盖证书由 Main 和各源持有者沿既有机器快照出具。coverage_file/coverage_sha256 指向范围内的源清单证书。必含 scope、kind、through、coverage_basis、accepted_matches、stream_sha256、exported_rows、native_inventory_locator、inventory_file、native_inventory_sha256。源持有者用原提交区间、起始/末游标、分片/版本清单、重试和漏件对账来证明完整，并提供对应原始清单字节；等价期初态记录检查点的身份集合及所有覆盖范围。程序查文件哈希、行数、原字段、范围标签和水位。某个来源是否列出了全部应有分片、或把正确的原生状态选作“实际采用”，仍须由非施工者向该原生目录和消费者复核。标准化结果一律标 CONDITIONAL_ON_EXPORT_COVERAGE，手写布尔值不能证明现场。可用原生子集先报，不以尚缺全链路数阻塞。

三个 CLI 不带输入运行都给 UNKNOWN。当前真实下一验点是 Main 导出一个带源时刻和哈希的无钥粗筛前缀、Mini 同时刻的 feedback 键清单，以及同一组件一次实际采用/回退、一次事前到期/实际处置的原回执。缺哪一条就标明该流，绝不从 PR 状态或报告日期补记。

新增写者分支可提供 `coordinate_appearances`。读者优先用终态原回执；同一行两者可读时逐族逐状态核对，只计一次。仅有摘要时只补可证出现次数、亏损、未评分、冗余，不补身份。首轮确认的 `first_stage_coordinate_appearances` 单列重算成本；它不进入正式试验发现数或独立 N。若一项失败连可恢复坐标也没有，块仍记失败，坐标计数和跨系统总量继续未知。
