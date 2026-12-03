# R56 官方合同对碰：固定执行类换数据，旧退出双路由只作过渡

## 结论与修订

**主路采用固定执行类＋已验签规则/净目标数据；对已明确签约接管的仓位，不必永久保留两套策略退出栈。** 本席最初独判提出的每规则 strategy/DataProvider 分派，降为尚未迁入新净目标合同的旧规则备用路线，不能作为每次更新模型的必经层。

这是方法选择，尚非现场采用 GO。固定类名只解决某些原生绑定；现 main 的来源、commission 快照、参数加载、订单身份与反馈仍按整包冻结。把一个字典赋成新模型，不等于新规则已经由原消费者采用。

本席先冻 `external_independent.md`，后直接读 Claude [16:57 冻结](https://github.com/aba415319ming/quant-fabric/issues/949#issuecomment-7371649337)、[16:58 方案](https://github.com/aba415319ming/quant-fabric/issues/233#issuecomment-7371670538)；与其对碰后作上述修订。没有以模型名或票数决定。

## 今天已做的最小判别：10/10

提取官方固定 commit 中的原方法体，使用明确的合成 Trade、交易所边界和数据框。没有新造 SDK，没有启动 Freqtrade 实盘实例；到模拟 create_order 边界即停止。main 的 commission 函数亦直接提取原函数体，仅替换认证/费用读取边界。

|实际原方法判别|本轮观测|决定含义|
|---|---|---|
|同一个 IStrategy 实例，同一根 K 线，模型 A 改 B|正常新 K 线缓存规则仍返回已缓存 A|模型数据可更换，是否重分析须明示|
|同一实例仅本次 `process_only_new_candles=False` 后恢复|原分析函数只新增一次 B 分析，缓存变 B|不需要新进程；若生效点是下一根 K 线，也可依原周期自然更新|
|main `install_current_commission_reader` 安装后改 `model_exports`|旧闭包拒绝，原策略入场函数未调用，enter_long=0|同类名仍不能绕过冻结快照；必须同步原已验签来源与读取合同|
|只转旧 `custom_exit`，ROI 使用当前策略|旧 1% ROI 已达；当前 50% ROI 不退出|未迁旧规则若要求保原退出，不能只转 custom_exit|
|`custom_roi=50%`，静态 `minimal_roi=1%`|官方仍在 1% 触发|数据驱动 ROI 不能忽略静态 ROI 下界；不能以 callback 伪称完整参数覆盖|
|同一退出决策继续到原 `execute_trade_exit`|旧/新策略给出不同 TIF、价格、confirm 输入|签明净目标接管前，owner 要覆盖最终退出方法|
|官方退出 timeout|旧 60 分钟不超时，新 1 分钟已超时|若保旧归属，挂单维护也须保旧合同|
|官方成交回调|旧回调/−3%止损与新回调/−20%止损不同|只管最初退出信号会漏成交后重设止损|
|同币同周期共用原生分析缓存|新规则覆盖旧规则缓存|只有确实并存旧规则时需要隔离分析缓存；原始行情仍可共用|
|两原生 DataProvider 分离分析缓存与币池视图|各自保留 owner，旧币池保未持仓依赖币|备用双路由可复用原生对象，不需要再建数据引擎|

这10项由同一便携脚本产生；其中数据缓存隔离与币池视图为各自独立断言，完整测试名称和输出见 JSON。旧 R55 的 39/20 无变更集合未重跑。

## 真正节省施工成本的接口

### 1. 一份不可变数据修订，由原 Root 发布，原 Worker 每轮认领

沿现有 protected control 和原账户事务，单列当前执行类/执行组件的源码 hash、签包/准入来源、规则数据与模型 hash、参数版本、有效期、目标修订与生效决策点。物理 writer、原数据库和 Exchange 不变。Worker 读回加载数据的 digest，只有这个 digest 与当前选中修订一致时，新开路径才可使用它。

本轮不需要引入新轮询服务、消息队列、订单账或通用多策略执行框架。官方 `bot_loop_start` 已允许加载外部数据；若换币池/信息币需求，须注意官方 `process` 先刷新数据再调用该 callback，因此应在现有 wrapper 的周期入口先确定本轮数据需求，或等数据齐备后才准新规则产生新单。不能假设 callback 后立刻已有新增币的预热历史。

### 2. 复用现有一次重分析模式，明确 commission 快照语义

main 已在 `install_current_commission_reader.analyze` 中实现“同一根 K 线的费用证据首次补齐时，仅本次关闭 process_only_new_candles，调用原分析，再恢复”。本轮原方法实验表明该机制足够触发数据更新，无须重启。

该函数也把 `model_exports`、`model_valid_until` 在安装时 deepcopy，调用前后检查一致。这是实际阻点。最小差额应在这个既有函数及其可信输入合同上处理：一次周期冻结一个已选规则快照，按其已验签 digest 校验模型、期限与费用读者，不可直接删除校验，也不可让未授权字段覆盖旧闭包。不同源码/参数的模型不能只靠类名相同认作同一合同。

若规则明确只能在下个决策点生效，采用该点即可，不需每轮强制全市场重算。仅新修订首次生效或当前规则明示允许同 K 线重评时，对受影响币重分析一次；重复读取同一 revision 应 NO_CHANGE。

### 3. 目标更新与订单尝试分开

净目标按基础币数量表达，原程序计算 `目标 − 已持有 − 已确认在途`；目标已满足时不下单。新模型、新候选晋级或新签包本身不是买入事件。旧机会的累计消耗不因版本更新、平仓或重启清零。

目标修订有自身绝对有效期；一次订单尝试仍要有最新账户/行情、有限请求期限及原账 CAS。将旧信号60秒与长寿命目标分离，不等于取消订单尝试期限，更不等于 UNKNOWN 可以换 ID 重发。

### 4. S2 不能只放开 `position_adjustment_enable`

官方 `check_and_call_adjust_trade_position` 的正额继续走 `execute_entry(mode='pos_adjust')`；现 main `Exchange.create_order` 包装仍无条件拒同币 `same > 0`。因此只改加载开关，正调整仍会被原下单路径拒绝。

官方负额回调使用 stake 单位，换基础币量的公式是 `abs(stake_delta) * trade.amount / trade.stake_amount`，再做交易所合约精度、最小剩余量检查并进入 partial exit。直接把“目标基础量差”或“当前标记价名义额差”塞给负 stake 会产生错误数量。正负额、部分成交、撤单未确认、目标修订与在途扣减，应在原链上用实际差额补验。

### 5. 标记价交接是归因估值，原成交事实保留

可以追加签约接管记录，明确 trade/order 原身份、新旧 source、目标修订、切换时刻、标记价来源及接管政策。用标记价划分前后收益的那一段属于归因估值；不能伪造平仓/开仓 fill、手续费或已实现收益，不能改写旧交易/ACK。以后真实成交、费用、资金费继续来自原账。

初次从 QFCausalMomentum13 三仓迁入常驻类，仍需让 collector 和 feedback 接受可验证的旧身份＋接管关系；类名“从今固定”不能自动使已有三仓的历史 strategy 列变成新类名。无需为此永久维持两套退出引擎，但迁移合同和源证不可省。

## 官方原件与复跑

官方源固定 `freqtrade/freqtrade@5defb92b6064de80c19c197f7d7668015118f4ba`：

- [freqtradebot.py](https://github.com/freqtrade/freqtrade/blob/5defb92b6064de80c19c197f7d7668015118f4ba/freqtrade/freqtradebot.py)，Git blob `1087e90854d4b3233e05f23c9b80098538626b57`。
- [strategy/interface.py](https://github.com/freqtrade/freqtrade/blob/5defb92b6064de80c19c197f7d7668015118f4ba/freqtrade/strategy/interface.py)，Git blob `2df5679398681559754b74559aae5154630f1149`。
- [data/dataprovider.py](https://github.com/freqtrade/freqtrade/blob/5defb92b6064de80c19c197f7d7668015118f4ba/freqtrade/data/dataprovider.py)，Git blob `1d587db79665f37390b56741effc481afb8bdf83`。
- [resolvers/strategy_resolver.py](https://github.com/freqtrade/freqtrade/blob/5defb92b6064de80c19c197f7d7668015118f4ba/freqtrade/resolvers/strategy_resolver.py)，Git blob `84f40c67199847eb070736528cc7cfd90551e325`；官方顺序包括文件特殊参数、config 覆盖、类型归一，之后 ft_bot_start 加载 Hyperopt 参数，不能只复制自定义参数 dict。
- [官方 callbacks 文档](https://github.com/freqtrade/freqtrade/blob/5defb92b6064de80c19c197f7d7668015118f4ba/docs/strategy-callbacks.md)，Git blob `8ade6103b9cef5d8e7be39b0ed22153fd349fb6a`。已浏览官方公开合同，并按固定 commit 直接读官方文档和源码；没有采用第三方文章。
- [main 原包装](https://github.com/aba415319ming/quant-fabric/blob/b603b7bd79ad27c782199856fa50341de6b62607/executor/freqtrade_bootstrap.py)，Git blob `80010c7b8bc36fc6a8615127daef5727a8f3322e`。

便携复跑（Python 与 pandas；不要求安装 Freqtrade 包）：

```bash
python tests/source_fixtures/r56_native_contract/independent_probe.py \
  --main-root /path/to/quant-fabric-frozen-main \
  --freqtrade-root /path/to/freqtrade-official-source \
  --output docs/research_evidence/20261203_gpt_r56_lifecycle/external_native_contract_probe_result.json
```

脚本运行前逐件核上列实际执行源的 Git blob，不匹配即停止；完整报告记录脚本 SHA256。官方源许可证见同 commit [LICENSE](https://github.com/freqtrade/freqtrade/blob/5defb92b6064de80c19c197f7d7668015118f4ba/LICENSE)。没有把这些合成反例当作实际三仓、51笔回放或真实收益；这些现场输入仍应由 Main 提供原件并按本次消费者差额验收。
