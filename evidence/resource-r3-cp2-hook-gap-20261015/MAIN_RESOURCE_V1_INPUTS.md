# Main 真实 Windows resourcev1 最小前件

这是原固定 source 的真实获取输入/挂接说明，不是新 schema、grant 要求或现场许可。成功出口只能来自 `qf_typed_migration_r2.resources.produce(worker)` 的真实 acquire/project 链；不得直接造类型、样本、complete dictionary 或字段填零。source-only task002 成功不代替此获取。

## 现存对象与字段

1. **真实当前 Worker 与 loader/getter**：原入口直接读 `worker.node_id`、`worker._runtime_instance_id`、`worker._runtime_source_hash`、`worker._research_d_io`、`worker._research_d_state_lock`、`worker.client.post`；队列读取还读 `worker.result_outbox_dir`、`worker.evidence_outbox_dir`。这些必须是现场现存对象，不能用 SimpleNamespace 或 caller 提供的测量字典代替。当前 Worker190 的源码/模块索引/loaded binding 必须由 Main 的原 source-loader 资格证据对应这些固定私有入口；本组装不改 loader 或猜新字段。
2. **现存 IO/owner/CP/head**：`type(io) is live.LiveResearchDIO`；固定 IO2bc/livee824/owner0ca 源与 loaded body/继承/指针检查仍在。原 `io.owner`、`io.binding`、`io.scope`、`io.scope_hash`、`io._task` 和实际 MetadataCheckpoint 必须成立。CP 的 type/base/live imported-class/decode/plain/c 指针及 `read/load/recovery` 的 MethodType/self/function 必须对应原源码。`state,head=io.checkpoint.load()`、`recovery=...recovery()`，且 **head is not None**；无 head 当场 UNKNOWN/拒绝，不造 empty-P，不初始化 D，不倒填 B06。
3. **当日真实净增长**：当前完整 all11 StockCapture（scope、volume、来源与终态一致）是共同前件。在此基础上二选一：当前 business_window 边界匹配的原 `Baseline`，通过 `lower_for(worker,io.binding,sample,now)` 得到有效 lower；或覆盖边界的完整 retained 原生 USN V2 读区间。无需同时要求这两项，不要求未来 B06 grant。USN 缺失/截断/retention/clock/身份/终态 stock 漂移不能算零，不给删除负增长信用。
4. **现存保留 charge/queues 与 canonical**：原 CP `state['reservations']` 加当日 FIELD operations 的 boundary task IDs 构成 retained 集合，原 `day.recovery_observation` 不未知，原 current durable result/evidence 路径完整读取并保留 unknown。经现存 `worker.client.post` 原 node-bound authenticated 路由 `POST /api/task/D-canonical-inventory`，请求字段只用原 `node_id`、`worker_generation`、`runtime_source_hash`、`retained_task_ids`；原响应是 `canonical_D_task_inventory_readback_v1`，由固定 fc973 port join，非未来 v4。本 sidecar 不请求 API、读取认证 secret 或补造回复。
5. **真实 native RAM/D 与 Job/Host**：固定 public `native_memory_and_D` 的实际 RAM/free；固定 Engine2 private Job snapshot、当前 Host PID/birth/image、两轮相关 actor census 和终态一致。`HostProcessChain.host_pid` 的 **property getter** 必须是原 fget CodeType，不用 getter 名称相同或文件哈希单独证明。Worker 的 `_get_memory_full` 是 `(total,avail)` getter，现存修复保持；其 GB heartbeat 值、`_get_disk_free` 也不能代替 byte-level R3 native/source 读数。
6. **实际原观察阶段/读窗口与 consumer 接入**：Main 在原 heartbeat/lease 节奏内选适用阶段并证明原 owner custody 与实际窗口，不制造新权限、调度/重试或 lease。原 source 不提供新 `read_window` 字段；所用的是 `start=time.monotonic()`、现存非阻塞 state lock、`saved=deepcopy(io._task)`，idle 用 `owner.observation_guard()`，已有 running claim 用 `owner.guard(saved)`。成功要求末端 task/CP/state/head/recovery/source 未变及 elapsed <=85s。Python 不能抢占 kernel IO，late return 仍拒绝，85s 不是现场已经够用的证明。

## 原代码证据

- `closure/runtime/qf_typed_migration_r2/resources.py:100` 为原 CP/metadata/绑定资格；`:121` 为 acquire；`:143` 的现存 head 检查在 native scans 前；`:144` 起读取 retained/当日 charge，native 与 canonical 最后读取；`:168` whole-read 85s；`:181` produce。具体精确函数/行号与全文均在实体化源码，不依赖本描述猜字段。
- `closure/runtime/qf_typed_migration_r2/day_usage.py:81` 起为真实 capture；`:98` 为原 Baseline 当前边界分支，`:99` 调用 `lower_for`；完整 USN 分支在 `:145` 调用 `touched_upper`。`ENTRY_AND_LIMITS.md` 的 06:00 说明及原 `business_window` 来源保留；不重定义业务日。
- 原 sub-bounds：all11 75s / 4096 directories / 131072 objects；USN 6s / 8MiB / 65536 events / 256 pages；queues 2s / 512 entries / 8MiB；census 128 actors / 8s；整体 85s。保留 1GiB stock 和 64MiB replay margin，不新增可控抢占保证。

## 现场 consumer 的具体位置与当前缺口

固定 Worker190 package `d3debc17...` 中 `LocalWorker.heartbeat` 在 `local_worker_client.py:2767` 组装 `/api/node/heartbeat` payload；源码内未出现 `deterministic_resources`，也未调用私有 R3+CP2 `produce`。因此不能声称 producer 已经在现场 heartbeat 挂接，更不能拿现存 GB getter 返回合成 v3。精确 package/member 身份、完整源码及相关函数在 `CONSUMER_HOOK_EVIDENCE.json` / `evidence/Worker190-fixed-package/`。

现存 `qf_d_project_owned_writer.py:160` 导入的是 **public** `qf_d_resource_producer.produce`，输出 `native_partial_resources`，并处于 controlled metadata writer 路径；不是本私有 R3+CP2 真实获取入口，不可在本只读资源轮次误选这个写路径。

固定下游 consumer 为 `closure/upstream/research_deterministic_grant_forward_v3.py:636` 的 `fresh_resource`：只从原 `14_ledgers/latest_node_state.json` 的 `workers[node].deterministic_resources` 消费 node-authenticated canonical heartbeat projection；校验原 `canonical_authoritative`、`credential_scope='node_bound'`、generation/timestamp/runtime_source_hash、完整13字段v3、实际 outstanding set 与保留增长/peak 算式。**挂接缺口**是原 Worker/heartbeat/source-loader + 原 API ledger projection + 原 issuer forward consumer 的同一候选对应，并非新增资源字段。Main 安排适用独核后将 resource0.3 纳入原 Cloud 一个 RUN 候选；本包不改 Worker/API/Root/Signer、不声称现有部署 consumer 已采纳 bd03。

原 `07:45` / issuer `0745a2cc...` 不天然依赖 RuleR2 被拒动作；本组合固定 issuer 原件与 `bd03c1f1...` forward，只改 `fresh_resource` 原函数字节 span。graph 不添加 RuleR2、grant 或未来动作边。现存权限决定不更改，旧 HELD/windows/grant/charge 不释放。

## 可继承结论

最小未实测面就是上述现存对象、真实 Windows 读数/边界、实际读窗口与原 consumer 挂接证据；已固定的 31+8 源码和36依赖无需重复请求或测试。实际无法读取的项保持原 finite first-failure stage/predicate 与 UNKNOWN，不用未来 grant 替代失败原因。capture 原作者修复保持单路，不重派。
