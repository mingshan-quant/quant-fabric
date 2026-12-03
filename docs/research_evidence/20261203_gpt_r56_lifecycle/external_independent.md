# R56 外部方法／原生消费接口独立冻结

## 版本与读源边界

- 目标：G1 真实成本后盈利、O1 自主闭环、G2 可比改善；本席无生产、SSH、钥匙、交易或对外发帖动作。
- 工程基线：`aba415319ming/quant-fabric@b603b7bd79ad27c782199856fa50341de6b62607`。
- 已直接读 AGENTS、SOP、GPT_REVIEW，核 `r55/target_source/main` 对应 blob 与该树相符。`r56/runtime_source` 有字节差额，因此不用它作为精确内容依据。
- 已读 main 的 `freqtrade_bootstrap.py`、`account_native_ordinary.py`、`account_native_root.py`、`native_test_rotation.py` 实际路径。
- PR1056 实际代码固定 `98eb5c83fcd4f76e87ebf7025cb030ad885529f0`：`held_rule_adoption.py` blob `d422f161981f686a8e0f962b2af061e405533727`；`opportunity_revalidation.py` blob `46e88143ea794d446933d82ee6f183ac3e5a6999`。
- 官方 Freqtrade 2026.11 `freqtradebot.py` 缓存已核 Git blob `1087e90854d4b3233e05f23c9b80098538626b57`，目标主源 commit `5defb92b6064de80c19c197f7d7668015118f4ba`。本轮随后再浏览官方核当前合同。
- 冻结前未读别席评论或 R55 审查文件。读取 PR metadata 的工具同时返回了 PR 作者正文，已看见其中的旧 39/20 与审查摘要；本席不据它判断通过、不复跑这些无变更集合。故不是完全零摘要暴露，后续判断只引用上述代码与本轮反例。

## 初始判断（尚非采用回执）

1. 约束最多的环节是“原生消费者尚未接入”，不是再写一份策略归属或机会算法。PR1056 两个模块只做纯计算；main 现有 Root `select_equivalent_entry` 限普通 TEST 且整份执行配方等价，不能宣称允许 LIVE 变参数、变币池或不同规则的带仓采用。
2. 应优先在现有 `freqtrade_bootstrap.install_hooks` 和原 Root/Worker 事务上交付窄的原生接线差额；没有证据支持再建第二个循环、进程、订单客户端、许可账或通用执行器。
3. “同执行器换数据”可以成立，但必须把不可变规则版本作为数据：新入场取当前规则，旧 Trade 取出生规则。模型或目标修订不是开仓事件；同币已有仓及在途先计入目标差额，原机会累计消费不能因平仓或新版本归零。
4. 单独委派 `custom_exit` 不能保完整退出。官方 `handle_trade` 依赖 bot.config 与 owner timeframe 的分析缓存；`should_exit`、`execute_trade_exit` 读取当前 strategy 的 ROI/stoploss、订单类型、退出价格、确认、TIF；`manage_open_orders` 的 timeout 和重挂同样读当前 strategy。因此必须证明完整原生调用域绑定 owner，不能以纯模块的 `dispatch_exit` 返回值冒充原生退出已覆盖。
5. 最小低成本路线优先保持一个 FreqtradeBot、同一 Exchange/DB/EntryGuard，把已解析、参数验真的策略实例和分析缓存按规则 hash 留在本进程内；原始原生方法仍执行订单与仓位管理。只需为实际存在的策略差额建立明确分派边界，不预先支持任意源码、时间框、钱包配置或异步 callback 的组合。
6. 同源码且明确将模型快照作为数据输入的家族，更便宜的接口是周期开始原子选取只读快照、按 Trade 原身份读出生规则，复用已经存在的原生参数/退出实现。若当前策略源码没有这样的接口，就应明确差额并实现它，不用替换源码或重启来假装换“数据”。

## 本轮可复取的推翻条件

- 若完整官方退出路径在不同 owner 下仍只需 `custom_exit` 即可保持 ROI/stoploss、订单类型/TIF、confirm、退出价格与重挂一致，则推翻第4项；用旧 ROI、新 ROI 差异及退出重挂反例判别。
- 若一个共享 DataProvider 的 `(pair,timeframe)` 分析缓存能同时保留两规则不同指标/信号且无覆盖，则可省掉 owner 分析隔离；否则缓存串用即拒绝采用。
- 若现有单 writer 包装实际已有 LIVE 不同规则带仓、owner 原生栈与原账 CAS 完整调用者，则推翻“尚未接入”，直接复用，不另建框架。
- 若只读快照切换仍触发新的 `create_order`，但现仓+确认在途已满足目标或原机会已消费，则该实现无效。
- 若 owner 切换能漏过旧仓退出、改写原 Trade/run/tag，或错误落入新 entry gate，拒绝采用；模拟通过也不计现场及真实收益。
- 若确有必要引入新的通用适配层，须展示现有包装无法表达的具体原生路径和原件；仅因模块叫 prototype 不足以新增。

## 下一验点

官方文档/源码核合同；离线提取官方方法，最小反例验证参数、退出及缓存路由。只审本轮差额，不重复无变更 39/20。
