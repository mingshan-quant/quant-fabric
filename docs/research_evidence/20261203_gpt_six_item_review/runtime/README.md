# R52：开发包反馈、条件止损的隔离反例
基线：`aba415319ming/quant-fabric@35d7d264d68c827184eb39d2f78a59c6f2d30438`。
本目录只有两个脚本、一份合成结果及本文；没有生产执行器、交易连接、订单钥匙或源码副本。Main保留执行写域，是否采用由原审查/装机流程处理。

## 运行
仓库内交付位置为 `docs/research_evidence/20261203_gpt_six_item_review/runtime/`。从包含本证据目录的仓库检出运行，使用现有Python环境；先把冻结源码导出到临时目录，再让脚本显式读取该目录，避免把后来主线误当成本次基线：
```sh
qf_r52_repo="$(git rev-parse --show-toplevel)"
qf_r52_source="$(mktemp -d)"
git -C "$qf_r52_repo" archive 35d7d264d68c827184eb39d2f78a59c6f2d30438 | tar -x -C "$qf_r52_source"
QF_R52_SOURCE_ROOT="$qf_r52_source" python "$qf_r52_repo/docs/research_evidence/20261203_gpt_six_item_review/runtime/probe_feedback_layers.py"
QF_R52_SOURCE_ROOT="$qf_r52_source" python "$qf_r52_repo/docs/research_evidence/20261203_gpt_six_item_review/runtime/probe_stop_wire.py"
```
上述命令需要本地Git对象库含该冻结提交，且环境已有Python、tar及cryptography。`QF_R52_SOURCE_ROOT` 必须指向包含 `executor/`、`producer/`、`core/producer/` 的源码根；本证据目录不附源码，不能依赖脚本旁默认的 `sources/` 路径。源码导出目录由命令现场生成，不依赖原审查机器或其临时目录。
脚本读取指定源码；实验状态仅用TemporaryDirectory。本次只跑Python源码，不启动Freqtrade、不连交易所。
`result.json`记录本次合成观测；实际时间戳重跑会变。净额、分支原因、ACK游标及订单调用数必须一致。

## 主线增量复核
冻结实验后另读 `35d7d264d68c827184eb39d2f78a59c6f2d30438...6633693b5c1af3e01a9716342b28fba7ca9d42a3`。差额仅为PR #1041的 `deploy/owner_r187/R187_OWNER_HUB_COORDINATE.py` 与 `tests/test_r187_registered_probe_transition.py`，处理已准备开发包的原准备件复用及绑定校验。该差额未修改这里核验的反馈注册、消费、费用投影或条件单合同，不能据此称反馈后继已修复。
本目录两脚本与 `result.json` 保留旧实验原件；本次只更新交付说明，未重跑实验，也未将旧结果改标为新main结果。所有下述项目行号仍绑定原冻结提交。

## 已验证的差额
1. 2026.11 LIVE真实费投影：毛益2、佣金0.04+0.0408、带符号资金费−0.03→净额1.8892。故意置本地账999并不能覆盖交易所原件。非USDT费用净额UNKNOWN；费用证明不全不产闭合回合。
2. 没有冻结比较时，真实净额仍持久接收、NO_CHANGE、签名ACK同字节重试、ACK游标1、后继0。旧2026.10比较不混入2026.11样本。2026.12未列入合同会拒绝；放宽引擎版本需明确变更实际合同。
3. 原WireJournal对无上下文stop_market报original_operation_required，对有上下文报order_type；两例实际vendor调用0、持久订单0。只启用stoploss_on_exchange不能接通。
4. 多规则代数示例只有目标/持仓/挂单差额，不冒成交：+5−2−已持仓2−原单剩余1=0。

## 调用链：不要把一条旧函数等同整条反馈
费用：`loop.SideWork(native=True) → native_sidework → refresh_hub_status.native_cycle → consume_feedback.receive_transport_page → _round_execution/_economic_disposition → Store → transport_ack_request/confirm_transport_ack`。
源码定位：loop.py L47–50/L581–592；refresh_hub_status.py L1364–1400；consume_feedback.py L792–848/L1115–1180/L1383–1462/L1539–1597。
费用投影：live_account_v1.py L272–317按订单取userTrades、按窗口取FUNDING_FEE；feedback_v1.py L424–543使用实际原件，LIVE净额L517–522为realizedPnl−USDT佣金+带符号funding。

当前开发包首断：
- refresh_hub_status.py L1057–1076的development_sample_sha256分支调用publish_development_sample。
- pack_new.py L727–745调用publish_frozen，未传before_outbox。
- publish_frozen在L473–475默认before_outbox=None，L613–615只在非None时注册。
因此这个实际开发签包分支不登记比较/回放。真实消费NO_CHANGE符合当前源码，不是传输坏了。

相反调用：
- pack_new.py L852–855的原生结果签包hook调用freeze_package_replay。
- refresh_hub_status.py L1135–1143的forward hook调用freeze_forward_package_replay，并在L1170起传给publish_frozen。
- consume_feedback.py L1784–1864/L1865–1927的这两类注册从包或结果钉engine，覆盖BOTH/多币等声明；同版绑定仍必要。
- freeze_package_comparison L1035和_comparison L1089确有旧2026.10/LONG/60m约束，但不能据此判其他注册路径无写入者。已核真实包装路径未调用该旧函数；本云全仓搜索接口回incomplete_results=true，连定义也漏，故没有把“全仓/测试无caller”当完备实证。

## 给Main的最小施工与验收
不要复活旧30笔单币经济比较来冒充当前开发包的执行诊断。修改原publish_development_sample事务，在新包未签发前接入与开发证据相容的before_outbox登记：冻结包/规则/引擎/币/方向/周期、输入及成本模型、评价目的、父反馈与唯一后继语义。可复用现有持久存储、游标、回放队列，必要新增适配只写该分支；现有freeze_package_replay需要native result/plan，不能把开发请求字段硬塞进去。
先实现“真实费用与执行诊断→持久决定→一个带父事件的实际下一题”，经济共同资本比较另证。已签包/已ACK的历史不补写事后规则；当前已登记取数继续，未知回执保原身份。
验收：同一新包的前置规则文件/哈希→Hub原交易→真实费用GET→Mini原父事件处置→ACK→后继登记/领取/完成逐段读回。当前包无成交时只验合成源码链，不能报生产后效。

止损扩展在原唯一写者与WireJournal：保护退出上下文、clientAlgoId/algoId/actualOrderId映射、查询/撤单/触发成交、部分仓位、正常退出竞态及重启恢复。不要另起下单器；按原#233约定，不新增首笔门槛。

## 条件单与费公式原件
官方Freqtrade tag2026.11：
- exchange/exchange.py L1650–1730：create_stoploss是独立方法，futures带reduceOnly，直接调用_api.create_order。
- exchange/binance.py L54–72：stop_market/stop映射、查询stop flag、actualOrderId字段；requirements.txt L11钉ccxt4.5.94。
- persistence/trade_model.py L1058–1069开仓值含fee；L1097–1104平仓值含fee；L1132–1138 funding正=收款、负=付款；L1160–1179 calculate_profit基于这些值；L748/753导出profit_abs=close_profit_abs。
因此“已平仓交易盈亏−手续费−资金费”必须限定起点为毛价差且资金费是非负支出，否则会反向/重复。当前LIVE应为毛realizedPnl−实付佣金+signed funding；FT profit_abs/close_profit_abs本身已净，无须再次扣同一费用。具体反例：2−0.0808+(−0.03)=1.8892；错减signed funding变1.9492。

官方链接：
- https://github.com/freqtrade/freqtrade/blob/2026.11/freqtrade/exchange/exchange.py
- https://github.com/freqtrade/freqtrade/blob/2026.11/freqtrade/exchange/binance.py
- https://github.com/freqtrade/freqtrade/blob/2026.11/freqtrade/persistence/trade_model.py
- https://developers.binance.com/en/docs/catalog/core-trading-derivatives-trading-usd-s-m-futures/api/rest-api/trade
所有项目行号对应冻结main；源码链接根为https://github.com/aba415319ming/quant-fabric/blob/35d7d264d68c827184eb39d2f78a59c6f2d30438/。

