# Typed Engine2 私有接线增量

此源码切片不修改 Main 187、277/180、public180 health/process/cost/core，也不调用 API、Windows、Provider、grant 或生产发布。Main 独占现场装配。Root 的 native-assembly-r2 仍是另一个源码写槽。

## 已实现的调用边界

`runtime/qf_typed_engine_r1/process_scope.py` 机械复用原 Engine2 Job 35094B / SHA256 `1eabb6414d3765dd8672d39c7af9a21131d24f5ecc65cc35bc68b4b38de7bbc5`；以私有包名导入，public `qf_process_scope` 258277… 保留。`binding.jobs` 验实际 source、registry 函数及整个 ProcessScope 类 CodeType。它继续使用原 sealed preengine 5cd3…，原 Job aggregate RAM、单根/七 helper/八 active 上限、出生身份、UNKNOWN registry 和退出机制全部保留。

`health.bounded_process` 从 public180 的原 bounded_process 前向改成私有 Job：同一 sealed guard 经 Job 构造和 launch 传递，保留 256KiB/每通道捕获、两秒清理、close/tree UNKNOWN 拒绝与首异常。新增运行及终态 phase 检查，没有把 launch 的五秒 readback TTL 假成运行期租约；运行期使用真正 parent owner/CP/day/native 复核。

FT2026.8 原受限 child：`continuation.run_process` 只接受原 v3 restricted selector 与 actual task/sealed guard。`original_continuation.py` 34070B / e93cf96a… 原字节不变。仅该私有模块的 `qf_process_scope` 导入由 call-scoped importer 指向私有 Job；无 public sys.modules alias、类/函数 monkey patch。其原 STARTED、CP/day、four exports/audit、restricted factory、pipe、source、owner/lease、post-tree/handle checks 和失败占用保留。缺 selector 不再调用 legacy fallback。原 child 内核/已打开 descriptor 写入未知仍是未知；本增量不把 Python audit 当 OS 物理计量证明。

原 native-cost 入口分流：收到的 public cost 42088B / `1f0d19d841fcc7f22732d1ddd5623a69824f288099f7403c91deb3a43d99da4d` 的 prepare_producer 固定 **2026.9 candidate / native cashflow_v2**，并非 FT2026.8 legacy 成本入口。FT2026.8 不因它等待新版本。新 `cost.prepare_producer` 在真正 admitted RunningPhase 前后调用原准备函数；原请求/profile/READY/provider pins 保留。`cost.producer_command` 复用原 builder，绑定一次原命令；`cost.run_producer` 只改原 AST 中一个 health import callsite，将私有 Job runner 注入该函数的局部 namespace，原成本逻辑/process.json/失败语义不变。持久化前后检查 phase；prepared attempt 在 native 调用前标已耗，失败不重复构造根。没有通过增加 hash 白名单迁就原 producer_provider_pin。

`phase.RunningPhase` 实际读取 original ResearchDIO/LocalStorageOwner/STARTED CP、原 day recovery 和 Windows RAM/D native 数据。来源、类方法 CodeType、task/claim/generation/source/params 都核对。旧 day charge UNKNOWN/null、未知 STARTED、余额递减、RAM不足25%、D不足 max(20GiB,2×原peak)、业务日切换和退租拒绝；同 claim 合法单调续租后重新读取。它是既有 admitted operation 的运行检查，**不生成 v1 resources / 全P / 首采用 / grant**，也不增加未登记父写入额度。

## 受影响 Worker 接线

实际新 Worker 源装配时，在已有 ResearchDIO.execution/原 admission/原 resource phase 内调用：

```python
from qf_typed_engine_r1 import continuation
continuation.run_process(worker, original_argv, layout=layout,
    metadata_prepare=metadata_prepare, cwd=cwd, env=env, timeout=timeout,
    before_launch=original_sealed_guard)
```

仅已由原 cost request/profile 接受的候选成本任务：

```python
from qf_typed_engine_r1 import cost
prepared = cost.prepare_producer(worker, task_id, params, before_launch=preparation_guard)
command = cost.producer_command(prepared, original_metadata, original_arguments)
# 若准备耗尽旧 launch TTL，沿原 preengine 取得真实新 readback；不重用过期seal。
cost.run_producer(worker, prepared, command, original_environment,
    before_launch=fresh_original_sealed_guard)
```

此文件不自动插入 Main 187 冻结源码；接线还需实际 Worker 对应方法/依赖和现有原完整资源消费者适用独核。原 typed entry 不可用 diagnostic selector 代替。

## 明确剩余实现边界

SOURCE_GRAPH.json 列出24项直接/传递原 source 复用；均在已恢复冻结来源中，无需 Owner 搬运。运行时 original continuation 的动态 FT/offline/runtime pins 继续由原消费者验证。不得盲 overlay qf_research_d_io/owner/day 或其他维护 consumer；新增类型和父效果合同须与 Main actual187 方法保留式装配。

此切片尚无 actual187 ResearchDIO STARTED、实际完整日账/预留、父 prepare/error/cache/result/outbox/heartbeat/receipt 全部效果资格，不能独立派研究。旧 qf_d_resource_producer 仍 partial/null，本切片没有改其产出为 v1；Root 原 producer/consumer 源工作需补真实有限资源及父写入预算。原 qf_d_ft2026_8_resource_join.require_execution 恒拒仍不能直接删除。旧 foreign/global pending 未据此变0；owned Job 只证明本进程注册的 Job。第一任务的真实输入/原 grant/原 CP/day 来源是 execution-time 条件，源码审阅不要求未来成功 receipt。

另有已证**源结构**缺口：本切片 RunningPhase 绑定的旧 ResearchDIO 4626… `_validate_task` 只接受FT2026.8，并拒 cashflow_evidence_v2/native_execution_contract_v3；原 native-cost.prepare 固定2026.9 profile。故上述 native-cost adapter 在旧IO下无合法同时满足路径，是已实现但尚不具live适用性的候选增量。需要真正前向 typed IO/迁移源合同及其相称独核，不能仅追加新IO hash/class或删除旧拒绝。FT2026.8 restricted Job/legacy现金流路径与此源缺口独立。SOURCE_COMPATIBILITY_CE.json固定这一事实，未把它冒成Windows实跑失败。

## 验证与失败留存

`python -B verification/run.py` 27项离线定点检查通过。实际 physical-source/hash/class compilation 检查；native、Job、IO/CP、public cost 准备/persistence 是明确 inert 边界 doubles。没有 FT/Windows/Provider/研究结果。保留两次 harness 错误：Scope 的 close 布尔与 close 方法同名、cost AST fixture 缺 need；修正只在夹具，未冒充 native counterexample。非作者独核由 Root 后续安排，本作者不自签。
