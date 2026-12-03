# 容量补丁 v3 非施工独立审查结论

GPT 云端隔离席｜2026-12-03 18:32 JST  
本席未参与容量代码施工；先冻结字节，再独立测试。**结论：对下列精确源码差额给“部分修复范围 GO”；不构成 Mini 安装、生产放行或现场后效 GO。**

## 冻结对象与范围

基线：`58f0998ba4594731c9d840a39555badee8ec766a`。基线原件已按 Git blob 核同；root 另报告其后的 main 对应文件未变。

本席最终快照：`v3/FROZEN_SNAPSHOT.json`，冻结于 **2026-12-03T09:30:42.295001Z**。

|生产文件|审查绑定的 SHA256|
|---|---|
|core/producer/throughput.py|feb5d49391533d1eb66458abcfd68d3e5ace7a3cd0a8484ec9d55de4b493dcdc|
|producer/freqai_historical_run.py|1a7c1c4ebf998afc4e88d30f8e4e4a9f8b75b60bdcf668ae4dcc512cf87d8a01|

原 Host 修改已撤回，`native_history_host.py` 按冻结基线；不需要 v1 的跨容器资源发布新路径。施工者新增测试 `test_history_capacity_cohort.py` 单独冻结，SHA256 `89d6beffa34a99b77753286b7ccb3b7391d3a50fd52376128e9a0c25c9d33bfa`。

本结论绑定上述字节；若后续 PR 字节不同，仅需核受影响差额，不能把此报告当作其他版本的通过。

## 为什么 v1 不通过、v3 可以在明确范围内采用

v1 将20秒前的子任务“已用资源”与当前VM空闲量相减，可能把尚未撤销的完整子任务预算释放。独立实跑复现：18核VM被计算成24核完整承诺；RAM亦可在available18GiB时计算出24GiB完整承诺。原件和脚本留 `review_v1.md`、`probe.py`、`memory_probe.py`。

v3 不再读取旧子资源用量来生成额度。首领在原research锁覆盖的领任务路径计算一份整轮完整槽位预算，原 RUNNING.resource_admission 持久保存；后续任务必须继承同一预算，最多消费未用槽位。未发布 REQUEST 的 RUNNING 也进入承诺计数。原任务全部终态后才允许新轮重新取数。

CPU 将总预算与当前可新增槽位分开，不再把“只能再加1个”误写成“总共只能有1个”。内存采用当前 VM available 下完整父预算＋活跃子预算＋新增子预算的保守界，拒绝旧用量信用；当前压力只能减少新增，不能增额或停掉旧任务。

**已知代价：** 这份RAM口径会重复计入已包含在VM已用量中的父/子内存，可能保守少放槽位；它没有证明RAM精确不双扣、最优吞吐或G2现场改善。首领同窗父用量原本可能可合法抵扣，v3为了统一本轮声明的保守口径也按完整父预算计算；不能把旧首领“完整预算大于available”单独宣称为实际内存超配。

## 本席独立验证

独立脚本 `v3/probe.py`：**19/19通过**。覆盖：

- 首领冻结2槽，原子任务活跃时新结果为 active1＋additional1＝total2，CPU原误拒正例通过。
- 当前外部RAM占用使available不足时 additional0，原active保留。
- 请求降档、配置maximum降低时不再新增，保留实际活跃数；不以新上限终止旧任务。
- boot、父CPU/RAM、子限额、source变化，以及旧RUNNING缺预算、混合预算均拒绝新增。
- 实际journal扫描计入尚未发布REQUEST的RUNNING；读者不改原账字节。
- 所有原RUNNING进入终态后释放旧预算，新轮可重新冻结额度。
- 首领与后续领任务统一符合本轮保守RAM口径。

独立追加脚本 `v3/extra_probe.py`：**3/3通过**。UNKNOWN boot、非Linux来源均拒新并保active；原 `_running` 抛 InspectRunning 时转UNKNOWN，不产生新claim或逸出为不受控异常。

本席在独立冻结目录再次执行既有回归和施工者新集成测试：

|测试集|本席结果|范围|
|---|---:|---|
|test_r41_throughput.py|16/16|原吞吐策略与接口回归|
|test_history_capacity_cohort.py|9/9|真实batch runner、原claim锁、RUNNING append、cohort reader、guard、claim_slot及continuation链|

完整命令、stdout/stderr及退出码保存在 `v3/frozen_test_runs.json`。新集成测试的资源观测、Host执行和不可变计划验证明确使用fixture；不是Docker或Mini现场证明。

## 读链、锁与恢复判断

已读原 `run_registered_batch`、`_run_registered_batch`、`other_running`、`_running`、`can_share`、`claim_slot`、`prepare`、原Host监控及 `runtime_context_v1.execution_guard`：

- 内部execution_guard、预算进入RUNNING、claim_slot仍位于原 `.core-research.lock` 的串行段；没有新增并行写者或队列。
- 原完整budget存入既有resource_admission；首领之后的REQUEST准备继续使用该原RUNNING准入，未另造第二份承诺。
- continuation缺REQUEST不会使原RUNNING消失；实际新领还须通过原can_share和原请求绑定，不能因预算余槽绕过未知请求。
- 旧RUNNING没有budget时不倒认旧safe_concurrency是已预留额度；保持原恢复与终态路径，新领等待。
- v3未新增容器采集/发布流程，无新增CID再分配或Docker写入。CID/descriptor、旧请求、EXITED回执和恢复仍由原Host链约束。
- 与资金、交易资格、首次最小实盘门、Hub执行/风控开关无关，本次没有修改这些范围。

## 未证明的部分与下一验点

本报告是**冻结代码审查和合成验证，非Mini现场**。没有测实际Docker调度、ARM64安装闭包、实际源清单迁移、原研究children跨版本持续运行、资源峰值或真实细筛产出。因此不给生产GO，不把25个回归测试和22项独立检查冒充G1/G2改善。

Main沿原采用路径核真实加载版本、原在途恢复件与新业务输出；现场同窗须分别读 active/maximum/additional、资源预算与实际使用、下游真实领取和完成。若RAM保守界使第二槽仍因内存等待，报部分有效并按实际同窗用量补证，不改称全面解决、不倒改原等待或失败记录。

复跑：

```bash
python r57/capacity_independent_review/v3/probe.py
python r57/capacity_independent_review/v3/extra_probe.py
python -B -m unittest discover -s r57/capacity_independent_review/v3/frozen/tests -p test_r41_throughput.py -v
python -B -m unittest discover -s r57/capacity_independent_review/v3/frozen/tests -p test_history_capacity_cohort.py -v
```
