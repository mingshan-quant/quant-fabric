# R56 带仓消费者接线：现有入口、缺失契约与最小验收

> **12/03 本轮对碰后的选择：优先固定策略类＋已验签规则数据／净目标。** 已直接读 Claude [7371649337](https://github.com/aba415319ming/quant-fabric/issues/949#issuecomment-7371649337)、[7371670538](https://github.com/aba415319ming/quant-fabric/issues/233#issuecomment-7371670538)。若原策略退出被已审且签名的过渡政策明确替代，现仓按新目标管理，可以省去下面多数双策略退出路由。下面保留先前原件判断及接口地图；“A/B 双路由”顺序降为**尚未迁移的 legacy 仓退路**，不是采用固定类净目标的默认前置。新主路最短差额和同类反例见 [same_class_source_note.md](same_class_source_note.md)。

> 同类名只解决一部分策略类比较，不能替代 LIVE entry source、已加载规则数据／费用快照、原请求归属与反馈版本契约。本轮已直接运行这些原消费者，结果见 [same_class_source_probe_result.json](same_class_source_probe_result.json)。要求的是 Main 今天先交第一份可验真实消费者 head，不是等到到期前一日才施工。

基线：`b603b7bd79ad27c782199856fa50341de6b62607`。云端代码原证，不是现场读回。
独判：`runtime_independent.md`（原轮冻结文件）。可复跑：`python tests/source_fixtures/r56_runtime_consumer/run_probe.py`，原输出 `runtime_consumer_probe_result.json`。
本席不写 Main 的生产文件，不发布未绑定真实 owner/control 的路由器。

## 结果

已存在一条能运行的 TEST 等价包续寿消费者；尚未观察到 LIVE 更换策略而保留旧仓的消费者。相应工程首断不是一行“有仓拒绝”，而是同一写者体系只表达一个策略源码、参数、币池和归属。当前 `collect_native` 的全局绑定、Root Gate 的请求绑定、WorkerPermit 的来源以及反馈读者互相一致，单点放松会破坏这种一致性。

本轮新增源实验成功复现三类具体错误，另用真实 SQLite 证实 collector 首拒。只验原入口编排，策略/交易所边界为明示的合成夹具；没有网络、SDK真实实例、交易或生产状态写入。

| 原入口 | 实验结果 | 对接线的意义 |
|---|---|---|
| 官方 `handle_trade → _check_and_execute_exit → execute_trade_exit` | 只在最后 `execute_trade_exit` 才路由 A：当前 B 先返回“不退出”，A 路由根本不被调用 | 路由必须在信号/ROI/止损判断之前生效 |
| 同一个原方法，在此前选回 A | 用 A 的 1h dataframe、A 的 should_exit、A 的 confirm，抵达 reduceOnly=True 原下单边界即停止 | 证明完整决策早期钩子的最小区别；不冒实际发单 |
| 官方 `manage_open_orders` | B 的超时规则选择 replace；A 的原规则选择 cancel | 即使包住 handle_trade，下一轮独立挂单维护仍会错用 B |
| 官方 `_update_trade_after_fill` | 当前 B 把已归 A 的成交回调送 B，并按 -30% 重设止损；A 应 -5% | 原 owner 必须持续到成交回调/after_fill，不只到首次平仓请求 |
| main `collect_native` | 真实 SQLite 的两笔 A 仓通过；第2笔改为合成 B 策略名后立即 `native_trade_binding` | collector 的单策略模型必须迁出；不能改 A 的历史列让它假装 B |
| 两次 collector 调用 | DB 字节保持不变 | 反例没有通过修改读者输入回避原检查 |

## 真正需要改的文件与调用链

### 1. 已有等价续寿，先复用它的事务与发布方向

`executor/freqtrade_native_supervisor.py` 的原循环 → `executor/native_test_rotation.py:consider` → `_consider_held_test` → `executor/account_native_root.py:NativeAccountRoot.select_equivalent_entry`。

后者在原 `AccountGate.tx` 中把 `entry_source` 写进 account 状态，原 observer 通过 `expired_writer_control` 发布到 protected `entry_gate.json`。这证明没有必要新造第二个账户写者或交易数据库。

但本分支明确 TEST、同版本/源码/参数/全 prepared recipe，且拒 dynamic/account_policy。现有 `entry_authority_version=1` 不能直接扩写为多策略或 LIVE 权限。

### 2. Root / Worker 同源权限

- `executor/account_gate_v1.py:reserve_intent / _reserve_intent_in / _entry_reason / selected_test_entry_record`：`entry_source` 明确 TEST-only；当前请求须是 RUNNING writer；`body.strategy_id == record.strategy_class`、pair 在单 record.pairs。
- `executor/account_native_client.py:WorkerPermit.expected / predispatch / _permit`：expected 直接从 writer binding 写 run、package、strategy；predispatch 的额外 source 只接受 TEST；permit 又核同一 body hash。
- `executor/account_native_ordinary.py:begin_entry`：从 protected account projection 提取 entry_source，再走原请求事务与原 signals 去重。
- `executor/freqtrade_bootstrap.py:EntryGuard.allow`：entry_authority 只接受 TEST version 1，与 account_gate.entry_source 同值。

**必要契约：** 物理 writer identity 不变；当前准入 source 单列，绑定已验签且准备完成的包、源码/参数/配置与 entry validity、S24准入回执及 Root revision；同一原事务只允许已选 source。worker 必须读回其实际已加载 source digest，不能把“有控制字段”冒作加载成功。已有 source 的到期只关它的新开，不能切断已归属的退出。

### 3. Loader 与原生全部回调

`executor/freqtrade_bootstrap.py:init` 当前只核一个 `loaded_strategy_source`、一个参数文件、一个 pair_whitelist，且只有单一 `bot.strategy`；旧输入固定在 `/input/strategies/strategy.py`。

真正 hook 至少覆盖下列官方消费者：

1. 正常退出：`exit_positions`（含 stoploss_on_exchange 分支）→ `handle_trade` → `_check_and_execute_exit` → `execute_trade_exit`。
2. 既有挂单：`manage_open_orders` → `ft_check_timed_out` / `replace_order` / `handle_cancel_order`；订单未决不能借新来源更换 identity。
3. 成交处理：`update_trade_state` → `_update_trade_after_fill` → `order_filled / stoploss / ft_stoploss_adjust(after_fill)`。
4. 新入场：`execute_entry` 新建 Trade 时自然写该入场规则的 strategy；不能在之后改旧 Trade.strategy。
5. 生命周期中用到的 strategy settings 和 `bot.config` 都须对应 owner，不能只替一个 strategy 对象；本实验已触及 timeframe，源码还读 `use_exit_signal`、`ignore_roi_if_entry_signal`、`unfilledtimeout`、order_types/time_in_force。

**必要契约：** 由 trusted prepared records 解析完整 rule；规则registry不能由 incoming策略自报任意文件路径。原 policy 及参数的 content pin、依赖源和加载结果须可读回。对某仓 owner 缺证，只保该仓原恢复/诊断，其他已知仓继续原生管理；账户未知/未决仍服从原账户门禁。同版本策略实例被多币共享与跨策略同名class的情形均不得按 class name 猜 owner。

### 4. 数据并集不等于多拿几根K线

原 Freqtrade DataProvider 的分析缓存按 pair/timeframe 提取；同 pair/timeframe 的 A、B 指标列或信号不同，如果共写单缓存会串策略。旧横截面规则可能依赖它原宇宙中的未持有币，不能把 A 的需求缩成三仓。

**必要契约：** 共享原始行情可以去重；分析结果按 rule identity 隔离，旧 A 完整数据依赖与所有 active entry source 的需求取并集，逐周期刷新。某新源数据坏只关相关新开，不能停止旧仓原减险路径。PR1056 `execution_view.data_requests` 只是声明，此处需真实 reader/analyzer 消费与读回。

### 5. 原账与反馈不能用全局新包重贴标签

- `executor/freqtrade_supervisor.py:collect_native` 当前全 Trade 强制同一 strategy/pairs；随后每个 order event 都标成物理 writer 的 run/package/strategy。
- `executor/feedback_v1.py:retain_entry_request_originals` 与 `entry_request_evidence` 核原 body 的 strategy_id 为 record.strategy_class。
- `ROUND_CLOSED` 用 writer run + trade.id 生成事件ID，属于现有幂等身份。

**必要契约：** 保留现有物理 DB、writer run、trade.id、order.id、原反馈 event_id 及已ACK原文；另从原始 request→venue order→trade 的证据绑定不可变 rule/source owner，出生订单与后续追加订单分开。未来新 B 仓自然带 B 归属，旧 A 不改写。多规则反馈在既有事件上增加可追溯原源证据或既有可兼容投影，不能重发旧回合并冒新盈利样本。

## 可切分的最短真实施工顺序

不先追求全库、净额加减仓或万能动态策略。第一版业务验收可限定为：A 仍持旧BTC，B 对未持有ETH的真实合法信号通过原唯一writer；A按原完整规则退出。旧持有币的净额调整另沿原审4续做，但不能因此继续挡全部新币/新规则。

1. **保管/owner 切片**：Main 在原 Root/worker journals 中接通上述 source与owner契约，复用已验签 prepared records。首先使 collector/feedback 能按原输入验证 A/B，而不是删 `native_trade_binding`。用现有三个真实 trade 的无钥脱敏映射验证；旧已ACK字节不变。
2. **实际 loader / callback 切片**：在原 bootstrap / 固定安装闭包中加载 B；逐 trade 应用 original A 的完整退出、挂单维护、成交回调；用本轮源反例作为必需回归。对应现有 observer 验 loaded receipt，未知加载不准新开。
3. **数据与新开切片**：原始行情并集＋每规则分析缓存、原 position_policy / WorkerPermit / Gate 三段核同 current source；只在可用未持有币触发真实原生 dryrun entry。
4. **一次完整隔离验收**：在 Main 同构 engine/runtime 上，A持仓→采纳B→B新仓→A原退出→真实SQLite/费用事件→Mini消费；含重启、B到期/新开停闸、原挂单未决和部分成交。通过适用独审后由Main采用；云端不得把此文当生产GO。

可并行做 loader 与 original owner reader，但两者接口事先固定；Main写共享入口串行集成。不存在安全的一行开关切片，也没有理由再另起一个无人调用的通用模块。

## 现场所缺原件（Main已有权限，无需明山）

1. 实际 writer 完整 prepared/binding、loaded_runtime、已核 source/params/config，以及其固定SDK版本；只取公开执行元数据，不读钥值。
2. 三仓原 Trade/Order、entry_attempts 和 AccountGate 原请求中的 run/package/source/订单映射；保原观察时刻。
3. 新候选 PREPARED与LIVE admission记录、实际规则依赖/时间框架/参数pin、当前有效期；只需要被第一版接入的一个B。
4. Main 7371465392 声称已跑的“三仓原身份＋原策略＋官方SDK”隔离输出与源码定位；可复用同版有效原件，不要求重跑已验旧退出。
5. 当前共享入口的具体写域/版本和Main下一隔离运行时点。以这次最新head验消费者，不以空仓自然等待代施工等待。

## 范围说明

这份交付减少的是接口盲点，不声称已带仓运行，也不声称本轮带来G1收益。Root正修PR1056四个坏policy/TF反例；此处不重复改其算法。

## 冻结工程源

- [quant-fabric collector](https://github.com/aba415319ming/quant-fabric/blob/b603b7bd79ad27c782199856fa50341de6b62607/executor/freqtrade_supervisor.py)
- [quant-fabric bootstrap](https://github.com/aba415319ming/quant-fabric/blob/b603b7bd79ad27c782199856fa50341de6b62607/executor/freqtrade_bootstrap.py)
- [AccountGate](https://github.com/aba415319ming/quant-fabric/blob/b603b7bd79ad27c782199856fa50341de6b62607/executor/account_gate_v1.py)
- [WorkerPermit](https://github.com/aba415319ming/quant-fabric/blob/b603b7bd79ad27c782199856fa50341de6b62607/executor/account_native_client.py)
- [原反馈读者](https://github.com/aba415319ming/quant-fabric/blob/b603b7bd79ad27c782199856fa50341de6b62607/executor/feedback_v1.py)
- [官方 Freqtrade 2026.11 方法](https://github.com/freqtrade/freqtrade/blob/5defb92b6064de80c19c197f7d7668015118f4ba/freqtrade/freqtradebot.py)
