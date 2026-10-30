# Mini 本地合同 A（无执行入口，未采用）

同一候选按合同 A → 原 Loop/runner 执行 B → 固定 Host 串行审查，中间不采用。A 只适配原计划合同、输入验证、状态锁和写者，冻结一个 DEV_ONLY 单臂并保留原95；没有 run/recover/outbox 执行接口，不启动研究、签传或旧 Windows 层。

完整链同版高审、CI、固定 Host 采用通过后，Main 才能调用显式预登记入口（现在不执行）：

```sh
QF_LOCAL_RESEARCH_ONLY=1 QF_RESEARCH_CONCURRENCY=1 python -B /qf/runtime/producer/runtime_context_v1.py --root /qf/runtime --preregister-local FROZEN_INPUT_VERSION
```

固定 24h 收益符号、long-only、1x、最多持有24h、止损-3%、无 ROI。经济身份排除工程提交、注释、运行次数及 nonce，重入同计划/job，失败和零交易照计。旧OOS不用；本轮短窗与两项分析都不足以正式晋级。

Host 须把 adapter/package init 纳固定 manifest，并冻结 local_trial_base.json：schema_version=1、kind=PRESERVED_ORIGINAL95、original_jobs=95、jobs_sha256 为原95记录 canonical SHA。每次核旧95前像；输出历史95、本域新单臂、global=UNKNOWN_NOT_RESET，first=false，不与 Hub3363 相加。无新合法合同则 WAIT；自动下一冻结输入仍待后继，源码通过不称业务恢复。
