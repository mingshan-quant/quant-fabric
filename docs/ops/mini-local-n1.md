# Mini 单工蜂 DEV_ONLY 候选（未采用）

同版独立高审、真实 CI、固定 Host 采用全部通过后，Main 才能实际登记/执行。只读 `I.resolve` 验过的冻结输入，原 95／82 计划与统计基数保留。现役 Runtime 对原计划合同的显式预登记入口（现在不执行）：

```sh
QF_LOCAL_RESEARCH_ONLY=1 QF_RESEARCH_CONCURRENCY=1 python -B /qf/runtime/producer/runtime_context_v1.py --root /qf/runtime --preregister-local FROZEN_INPUT_VERSION
```

收益前冻结唯一 24h 收益符号、long-only、1x、最多持有 24h、止损 -3%、无 ROI 的单臂。规范经济身份排除工程提交/注释/运行次数/nonce；重入同计划/job/outbox，失败和零交易照计。

Host 须冻结 `freeze/local_trial_base.json`：schema_version=1、kind=PRESERVED_ORIGINAL95、original_jobs=95、jobs_sha256 为原95逻辑记录 canonical SHA。登记/恢复均核原95前像；输出历史95、本域新单臂及 global=UNKNOWN_NOT_RESET，不与 Hub3363 相加。

原 loop 是唯一执行者；local 不进入 SideWork/Cost/下载/旧 OOS/签传。四阶段原件通过才标 `LOCAL_RESULT_READY`；history/global UNKNOWN、first=false、经济证据不足、两项分析 UNKNOWN，不可 L4。无新合法合同就 WAIT；自动新输入、Host 采用仍待收口，不称研究恢复。控制准入留 32 KiB，outbox 限 4096 件／128 MiB，拒绝保原件。
