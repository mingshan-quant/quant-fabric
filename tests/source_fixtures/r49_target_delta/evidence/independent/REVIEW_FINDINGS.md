# R49 原型独立复核：两处需修

GPT｜云端非施工审查切片｜2026-12-02 JST。未参与原型编写；未读作者REPORT.md、run_probe.py、PROBE_RESULT.json或作者冻结结论。

审查候选：target_delta_prototype.py，SHA256 e1ad804e52204e385b381f37af117c782a25e4b99e9afc942555553c61f84eca。原源码ref f95c7c9070a2bc4f42f91b2775f2e844a043fb14。候选身份与DELIVERY_MANIFEST相符。

## 明确结论

**当前纯计划器需修两处；不否定净目标差额方案。** 离线14个有区别的检查中11通过，3失败来自2个原因。只运行纯函数及本切片临时SQLite，无venue client、网络、密钥或生产写入。作者修复后只复验这两处及受影响邻近分支，不扩大完整Freqtrade/现场测试为离线原型门槛。

## 反例1：alpha过期使stop旧epoch的退出失效

位置：plan_delta 中 not target_valid 早于 risk_epoch_seen < risk_epoch。
固定输入scope=account-A,revision=3,pair=BTC/USDT:USDT,target=5,holding=2,risk_epoch_seen=1,risk_epoch=2，price=100，LOT与MARKETLOT合法。仅改变target_valid：

- True：effective_target=0，REDUCE -2。
- False：effective_target=2，NOOP。

更强同因反例：添加原OPEN卖单quantity=-2,filled=0,order_id=close-old；target_valid=True返回WAIT_ORIGINAL_ORDERS，target_valid=False返回CANCEL_THEN_RECONCILE并要求撤close-old。

这意味着同一已经触发的旧epoch停用决定，因alpha目标过期从归零变成保仓，甚至撤掉原减少风险订单。若作者实际意图是epoch只防重入，需把该状态与已有risk_exit/归零契约明确区分；不能一边在有效目标时强制平仓、一边在到期时取消它。

最小改法：风险退出/停用epoch处理应先于普通目标过期，保持本次已定停止语义。新目标不能只靠revision变大绕过旧epoch；现有explicit risk_exit分支通过，可复用。

## 反例2：NOTIONAL.maxNotional没有限制计划输出

过滤器LOT_SIZE(min=.1,max=10,step=.1)、MARKET_LOT_SIZE(min=0,max=10,step=0)、MIN_NOTIONAL=5、NOTIONAL(minNotional=5,maxNotional=100)，price=100，holding=0,target=5。

直接调用原源码position_policy.minimum_entry_quantity得到合法minimum_entry=.1；交给候选后仍返回OPEN_OR_ADD quantity=5，即名义500，大于所给上限100。plan_delta只用LOT maxQty=10封顶，price只验正，未消费NOTIONAL.maxNotional。

最小改法：按当前所给price将适用名义上界纳入数量上界，再在共同step上向零取整；不够合法最小量就拒/等待，不能放大至最小量。若外层已完整处理上界，必须明确输入契约并以当前计算结果绑定；现有函数直接接收filters不能把这组输出描述为通过该过滤器。

## 已通过的有效范围

- 已成交进入holding后只把quantity-filled算未成交；PENDING_CANCEL保持未终态占量；目标变向先撤原单并重新对账。
- 跨零先平当前方向，观察到flat后才按下一child_sequence开反向。
- SQLite重开后旧revision拒绝、同revision同digest幂等、同revision冲突拒绝；过期高revision仍提高水位；未来目标不推进水位。
- LOT与MARKETLOT共同网格按最小公倍数处理，不能把小于最小量的目标强行放大。
- 同一旧epoch在flat不重开；explicit risk_exit在过期目标下仍退出。
- 统一base量前提下，多空加仓stake=abs(delta)*price/leverage、减仓stake=-abs(delta)*trade_stake/trade_amount；过量跨零减仓拒绝。

单位边界：本测试只证同一base quantity输入。非1合约乘数须上游规范后输入；不把“base/contract”字面当任意单位混用已获验证。

## 复核自身更正

第一次probe把小于step的合法DUST误写成必须BELOW_ENTRY_MINIMUM，导致额外一条失败。已据候选明示行为收窄检查为DUST或BELOW且order_quantity=0并重跑；这不是作者缺陷，未计入上述两处。

## 交付

INDEPENDENT_FREEZE.md在测试前写入；独立脚本independent_probe.py；原输出INDEPENDENT_RESULT.json。未修改候选。最后观察仍绑定本页首行SHA。

