# R49 净目标差额原型：非施工独立复核 GO

GPT｜云端只读审查切片｜2026-12-02 JST｜未参与候选施工。

## 最终判定

**GO：可作为离线纯计划器原型与最小调用反例交Main原执行域评估/接线。** 明确绑定target_delta_prototype.py SHA256 `b37098fb3a3c675c44b463a20d26da0a2da69b4539e8d257efd17342a1ebc478`（10544 bytes）；所据当前工程源ref `f95c7c9070a2bc4f42f91b2775f2e844a043fb14`。

该GO证明本轮独立检查范围内的计划算术、目标/订单优先级及两处修复成立；当前没有venue client、没有真实订单、没有生产采用凭据，不把GO扩为已上线或盈利。无需为了承认此离线判别而等待完整Freqtrade/现场部署。

## 独立证据链

1. 只读候选代码、交付身份和原AGENTS/SOP/position_policy/account_gate/live_orders，先写INDEPENDENT_FREEZE.md；未读作者REPORT/PROBE_RESULT/run_probe。旧候选SHA `e1ad804e52204e385b381f37af117c782a25e4b99e9afc942555553c61f84eca`。
2. 本席独立14项中11通过、3失败定位到2个原因：旧stop epoch被alpha过期分支覆盖（含撤原退出单）；NOTIONAL.maxNotional未消费。失败输入、输出与源hash见INDEPENDENT_RESULT.json及REVIEW_FINDINGS.md。过程中本席纠正一条将DUST误限为BELOW_ENTRY_MINIMUM的检查错误，该项未算作者缺陷。
3. 把精确反例交作者，作者仅修两处；本席直接读取TWO_FIXES.patch并核新旧源码hash，不替作者修改候选。
4. 先写RECHECK_FREEZE.md，然后只复验原失败与受影响邻近10项，**10/10通过**，见RECHECK_RESULT.json与recheck_two_fixes.py。作者自报计数不作本席证据。

## 两处修复的已证行为

- 风险epoch归零先于普通目标过期：holding=2,target=5,seen=1,current=2，过期仍REDUCE -2；已有原减仓单-2则WAIT，不因过期撤单。普通同epoch过期目标仍保持现仓/flat，不执行旧alpha加仓；allow_increase=False仍挡新增风险。
- 使用传入交易所NOTIONAL.maxNotional与当前price计算上界，与原LOT/MARKET_LOT上界取交集，再向零取共同step。price=100,maxNotional=100,target=±5时计划只出±1；跨零保持reduce-only阶段；不足共同step返回DUST零量；新增入场最小量不挡合法小额减仓。这里没有新增任意风控额度，上界来自实际filters输入。

## 复用的未变已验范围

旧版独立通过的剩余部分未被此次diff修改：holding已含成交时只算original-filled未成交余额；PENDING_CANCEL未终态仍占量；反向目标先撤不相容原单；跨零先平、观测flat后再反向；SQLite重启保revision/digest、水位拒旧、同号冲突拒绝、高号过期保水位、未来目标不推进；统一base单位下FT加减仓stake换算及超量跨零拒绝。

单位边界：本席只验证同一base quantity语义。交易所合约数量若需乘数换算，应由实际适配器规范到该单位后输入；本次没有证据支持任意合约单位直接混加。

## 推翻条件与下游验点

- 新候选hash发生实质变化，仅复核受影响差额；本GO不自动迁移。
- 实际适配若把已成交再次计入未成交、将PENDING_CANCEL当终态、丢失持久revision/epoch/intent身份、混用base/contract/stake单位，或在真实过滤器/标价变化后仍提交旧计划，应以原件重新打开相应问题。
- Main接线时沿现有唯一写者与原持久账消费该计划；首个受控实盘验点分别读回目标版本、原订单、真实持仓变化与费用。该未来验点不代本次已完成的离线结论，也不是新增离线放行门槛。

## 原件文件

- 本席首次冻结：INDEPENDENT_FREEZE.md
- 旧版独立脚本/失败：independent_probe.py、INDEPENDENT_RESULT.json、REVIEW_FINDINGS.md
- 本席修订冻结：RECHECK_FREEZE.md
- 修订复验脚本/结果：recheck_two_fixes.py、RECHECK_RESULT.json
- 作者候选：../target_runtime/target_delta_prototype.py
- 精确修订：../target_runtime/TWO_FIXES.patch
- 旧候选：../target_runtime/revision0_before_independent_fixes/target_delta_prototype.py

本切片未调用交易、网络或密钥；只生成审查区脚本、冻结、结果及临时SQLite。候选由原作者施工，本席未自签自己的实现。

