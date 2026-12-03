# R57 容量修复交审：冻结 v3，尚未现场采用

## 结论及范围

修复范围是“CPU 剩余容量被当成全部并发上限”这一可复现实装缺陷。它不是 16:44 第二槽零运行的已证根因。现场 OWNER_EVENT / 原 resource sample / READY→RUNNING 转移原件没有取得，本报告只把 Main 原评论当远端文字证据。

最终代码：`capacity_review_v3/`；完整可复制补丁：`capacity_patch.diff`。仅改 `core/producer/throughput.py`、`producer/freqai_historical_run.py`，新增 `tests/test_history_capacity_cohort.py`。`producer/native_history_host.py` 已撤回原样；不新增 Host 资源采样状态机、服务、队列或固定日量。

源切片最初为 main `58f0998ba4594731c9d840a39555badee8ec766a`。root 确认后续 `739d5800...` 与 `423643d6...` 不改本切片；这些新基线由 root 整合，子席未写共享 checkout、未推送、未发 GitHub 帖、未改生产。

## 原函数的确定缺陷

原 `throughput.decide` 把当前 VM 空闲 CPU / RAM 可新增子数直接写为 `safe_concurrency`。`freqai_historical_run.can_share` 却将它解释为全体上限，条件 `len(peers) < safe_concurrency`。因此 active=1、真实还能新增1时返回 safe=1，原 can_share 拒绝第二槽。

冻结的原函数合成实验在 `funnel_capacity_probe.py/json`：VM18核，父2核、当前用1核，子4核，VM CPU70%；`18*(1-.70)-(2-1)=4.4`核足够新增4核。VM available40GiB，父未用2GiB，剩余38GiB，子8GiB，max2。原函数返回1、can_share=False。只证明算法差额，不证明 Main16:44当时确有这个输入。

## v3 最小闭包

1. `throughput.guard` 在原路径读取当前 sample，`cohort_commitments` 从原 research journal 读取所有 RUNNING；即使崩溃在 RUNNING 后、REQUEST 发布前，也仍计承诺。无另一个任务表。
2. 首条 RUNNING 的原 `resource_admission` 冻结 `history_cohort_budget`：同 Linux VM boot、父完整CPU/RAM、子完整CPU/RAM、VM总CPU/RAM、source manifest、动态可承诺槽数、创建观察时间和内容 hash。原 `run_registered_batch` 早已在 `.core-research.lock` 内二次 guard、claim_slot、append RUNNING；复用这条原锁，不增锁。
3. 后继只消费同一 envelope 里尚未占用的槽，所有 active peer 必须指向同一 envelope。报告分别给 active、additional、total；`safe_concurrency=active+additional`，保持原 caller 的“全部上限”语义。
4. 父完整CPU＋全部已领及拟新增子完整CPU不得超过同 VM 核数。当前 VM CPU 余量还必须容纳新增完整子配额。压力只收紧新领，不终止旧任务。
5. **RAM 保守界**：父完整RAM＋全部 active 子完整RAM＋新增完整RAM ≤ 当前 VM available。首领及继承同口径。没有当前可核同窗子 working-set 时，不拿旧用量抵扣承诺。
6. boot、source、父/子预算身份改变拒新领；最大槽数降低即收紧，恢复可用原 envelope 的剩余额度，但不能在一个未终结 cohort 中凭新空闲扩旧 envelope。全部 peer 终态后再采新预算。旧 RUNNING 没有 envelope 不倒认已经预留，保持原任务/恢复，不允许它借旧值开新槽。

这是**本调度器逻辑承诺**，不是内核独占 RAM 或 CPU 的保证。其它进程变化仍由当轮 headroom / pressure 约束；不能声称预测了未来瞬时负载。Mac 宿主、Linux VM 与子容器不是同一个资源域：本补丁预算只接受有 boot ID 的 Linux VM 视图；不把 Mac 总核/总内存混入。

## 已知 RAM 保守区间

设 VM当前可用 A，父完整额度P、当前working-set为Wp，active子各完整额度M、working-set为Wi，拟新增k子：

- v3 门槛：`A >= P + (active+k)*M`。
- 如果可证明 contemporaneous working-set，精确未用承诺门槛应是 `A >= (P-Wp) + sum(M-Wi) + k*M`。
- 两门槛差 `Wp+sum(Wi)` 是本版可能重复计入的已用RAM，不能宣传成“不双扣”或吞吐最优。

例：P4GiB、Wp2GiB，active1、M8GiB且旧子实际用8GiB，A18GiB。精确未用预算只需10GiB即可新增1，本版完整承诺门槛20GiB，暂缓。A40GiB时同例正向放第二槽。Main19:00应记录这个区间是否真正限制生产；不能将保守条永久固化成产能目标。

## 试错与独审原件

- v1：异步子 usage＋当前VM free 做抵扣，**撤回**。独审实跑：18核父6/子6、子20秒前满载现空闲，错误再放2使研究承诺24>18；RAM外部14GiB、当前available18GiB，旧子满用6GiB旧样本也会误放。原失败字节保留 `capacity_review_v1/`，独审 `capacity_independent_review/probe.py`、`memory_probe.py`。
- v2：改原RUNNING envelope＋RAM FULL 界；独审又发现首领分支仍沿原父未用量。P6GiB/use3GiB、A15GiB、M6GiB时首领给2槽，完整承诺18>15，与已声明的统一 FULL 口径不一致。这里父当前已用3GiB若同窗可核，原信用未必造成实际物理超配；v3按本轮获准的保守范围统一了口径。
- v3：首领同样扣完整父RAM；新增原反例回归，冻结字节见 `capacity_review_v3/SHA256.json`。此前快照保留，未将旧 review 冒作新头。

## 验证和边界

本席执行：16项原 throughput 测试＋9项新增合成集成，25/25通过。命令：

```bash
PYTHONPATH=r57/capacity_patch:r57/capacity_patch/core/producer python -m unittest discover -s r57/capacity_patch/tests -q
```

新测试真实执行原 `F.run_registered_batch`、原 `.core-research.lock`、原 `append_trial`/journal、原 `T.guard`、原 `N.cohort_commitments`、原 `N.claim_slot`、原 `S.save_state`。资源数字、不可联网的 Host 执行、冻结 plan/REQUEST 校验是明确 fixture，**不是 Docker 现场验收**，也不是监控同秒手填配对；新方案根本不需旧子遥测。每次 guard 正常生成新时间 sample，再由原 RUNNING 继承预算。

覆盖：第二槽正向新领及两条RUNNING同 envelope；RAM外部挤占拒新领、旧 continuation不改及余量恢复；最大数降档恢复；boot及子RAM额度变更；未发布REQUEST仍占承诺；旧RUNNING不虚构预算；全终态重新观测；CPU/RAM旧用量无信用；首领完整RAM反例。

独立审查的最终结论由归因子席直接给 root，不能用本席自测替代。尚无生产 adoption、真实24h吞吐改进、实际进程CPU/RAM跟踪或16:44因果复现。

## Main 下一现场核证

在原任务自然终态、同源固定字节按原采用链生效后，取原READY recipe/registration、首领RUNNING admission、第二条RUNNING admission、原slot pointer、当前guard sample及原Host容器身份，核同一 envelope 且第二槽自然领取。再看断点仍是“无新题/无合格冻结数据”还是资源拒领。报告新增独立细筛决策、签包/实盘回执与原费用反馈，不用 CPU忙碌或重跑数充当产能。
