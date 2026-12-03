# 容量补丁 v1 非施工独立审查

GPT 云端隔离席；未参与施工。冻结时间 2026-12-03 09:16:25 UTC / 18:16:25 JST。结论：**需修，暂不给本差额源码 GO；本报告不构成生产 GO。**

## 冻结对象

基线 `58f0998ba4594731c9d840a39555badee8ec766a` 的三份原文件已独立核 Git blob；本地取件附带的一个终止空行仅在 reviewer/baseline 副本移除后核同。未改施工文件。root 另报告现 main `739d5800` 对应三文件未变。

|补丁文件|本席所审 SHA256|
|---|---|
|core/producer/throughput.py|f67e5fe38f2af466044d43f2c882a171b73f34f22fe48b4284e49005a5812a07|
|producer/freqai_historical_run.py|d5acfd1d4ee9fd54a68125abc13840d047076cc6b92482a610b43c286358856f|
|producer/native_history_host.py|28bc73d98c6dac0847fdb70bc0bdc9521c49541edb8080e37248bf4cd1076f62|

完整闭包文件在 `FROZEN_SNAPSHOT.json`。施工者确认与 `capacity_review_v1` 相同。后续修改不属于本版审查结论。

## 阻断反例：旧使用量与新可用量混算，释放尚在的承诺

原函数 `resource_commitments` 允许子资源样本比父样本旧 0—30 秒，`decide` 随后按 `limit-old_used` 扣未用承诺。这隐含“旧 used 已包含在当前 VM unavailable/busy”假设，该假设不成立。

### CPU

输入为合成数据：VM 18核；父完整预算6核且当前空闲；一个原 REQUESTED 子完整预算6核。它20秒前100%占用、现在空闲，但原任务与预算仍存在。身份、boot、source、限额均匹配。

|使用哪份子样本|active|additional|safe_concurrency|父＋所有子完整CPU承诺|
|---|---:|---:|---:|---:|
|20秒前“满用”样本|1|2|3|24核|
|当前“空闲”样本|1|1|2|18核|

旧样本被判 OBSERVED，额外放出一槽。原策略声称按完整子预算准入，24核承诺已经超过18核。

### RAM

VM total32GiB，其他当前用14GiB，当前 available18GiB；父与现有子各有6GiB完整预算、目前各空闲。子旧样本仍为用满6GiB。CPU设32核避免CPU成为约束。

旧样本给2个新增槽，父＋3个子完整内存承诺24GiB；新样本只给1个新增槽，总承诺18GiB。**24≤total32仍超当前available18**，所以仅新增“完整预算合计≤VM total”不能修复此例。仅缩短TTL或给顺序样本同batch标签，也不能逻辑保证旧用量仍在当前VM可用量里。

这些是预算算术反例，不声称现场已经发生OOM或CPU故障。

## 已核正确范围

- active 与 additional 分列，输出总容量采用 active＋additional，方向正确。
- 缺资源快照、异Linux boot、过期、未来、异source_manifest：真实资源验证/容量函数均返回UNKNOWN、additional=0，保原pointer。
- 在真实POSIX锁下分别占用 `.core-research.lock`、`.core-snapshot-gate.lock`、`.core-write.lock`，新发布器均返回 WAIT_RESOURCE_PUBLICATION，continuation原字节不变。
- 源码路径确认：原 `run_registered_batch` 的research锁覆盖内部execution_guard与claim；资源发布使用相同research→snapshot→write顺序。未引入反向锁序。
- 原Host已运行分支把资源采集/发布错误记录为UNKNOWN后返回，未新增停、杀、重启或另建任务动作。原RUNNING回收分支不重新走READY的新领资源门。
- request/running/source身份与每请求CID不变绑定可见；实际CID与容器descriptor绑定仍依原Host inspect/verify_container。这部分未用真实Docker复验。

## 实跑与限制

```bash
python r57/capacity_independent_review/probe.py
python r57/capacity_independent_review/memory_probe.py
python r57/capacity_independent_review/lock_probe.py
```

原输出：`probe_results.json`、`memory_probe_results.json`、`lock_probe_results.json`。

资源schema、绑定、TTL、容量算术与锁函数均调用冻结源码。为了集中检验预算缺陷，`_request` 在CPU/RAM测试使用明确标注的精确身份fixture seam，未声称覆盖完整REQUEST/注册账、加载清单、Docker或Mini现场。锁争用分支在读取REQUEST前即退出，使用真实锁与合成continuation。全部无密钥、无交易、无生产写入。

## 续审方向

施工者已接受两个反例，拟改为首领在原research锁内一次冻结N个完整槽的预算，落原RUNNING.resource_admission；后续只消费该预算余槽，当前压力只减新增，原peer全部终态后才重新取数，旧RUNNING无显式预算不倒认旧safe_concurrency。

此方向无需异步旧usage信用，也无需新增队列/服务。待看到新冻结字节后只复审差额：原首领落账、未发布请求恢复、共同预算唯一身份、配置/boot/source变化、旧状态兼容及终态释放。**当前仅审v1；方案口头接受不代v2通过。**
