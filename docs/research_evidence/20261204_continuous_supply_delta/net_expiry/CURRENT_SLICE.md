# 当前多规则连续供给：最短切片与剩余绑定

冻结：558ef957f72d2caea61347d485494deed89df3a4；追加核到 65f4775ca7b2c9fcf83d1e70dfba9cff424b6b43。下述 client、ordinary、net、orders 四文件在两头 Git blob 相同。源码与纯函数审查，不冒现场生效。

## 最短空仓首装切片

当前 #1064 实际变动的生产文件共九份。空仓首装可省去“搬迁当前旧仓”步骤，但不能省掉首次成交后的跨规则持有／到期／退出，否则下一次到期马上回到缺口。以原账户库、唯一 writer、原 position_policy、原 Wire 为闭环，直接在这组现有文件完成接线；无需等 12/10，也无需另建一个交易系统。

| 精确文件 | 本切片职责／剩余验点 |
| --- | --- |
| executor/live_ctl.py | 发布完整受保护规则版本；绑定现役 run、原库与已加载 reader |
| executor/freqtrade_consumer.py | 原签包、准入、账户和执行引擎约束；不同规则独立有效期 |
| executor/live_account_v1.py | 验签来源、版本发布、原资金批准 sizes、净目标账和新鲜账户依据；将 prepare_rule_net_targets 接入原周期 |
| executor/account_native_client.py | Worker 版本游标、原事务、签名字节；分离“可新开源”与“仍须求旧退出源” |
| executor/account_native_ordinary.py | 原签策略求值、按各规则周期闭合行情；到期继续求持仓原退出 |
| executor/freqtrade_bootstrap.py | 官方循环、规则 receipt、原退出；把净目标差额接到原单写执行，不靠旧 writer 自身信号代替多规则 |
| executor/freqtrade_native_supervisor.py | Root 周期控制、原账户／行情／在途对账与规则 projection |
| executor/live_net_targets.py | 逐规则贡献、归属和净差额；已修到期归零，尚须允许有效 B 的独立增量并消费到期 A 原退出 |
| executor/live_orders_v1.py | 最后 create 边界复核当前规则许可、原 client/order ID 与 UNKNOWN；解除旧 writer 入场期限对新规则的不当否决 |

现有差额测试文件：tests/test_live_daily_native.py、tests/test_live_execution.py、tests/test_live_net_targets.py、tests/test_native_closed_flow.py、tests/test_native_supervisor.py、tests/test_r187_exact_helper_integration.py。应在这些原测试域追加针对上述差额的反例，不重复旧 rotation / #1071 实验。

安装闭包：native_prepare_profile.py 的 LIVE_SUPPORT 已含 Worker 的 account_native_client / ordinary / live_orders；新 live_net_targets 当前是 Root import，不据此凭空要求把它塞进 Worker 支持清单。需按实际新调用端核 install manifest 与读回；代码合并不等于现役已加载。

## 当前仍在的三个原 writer 绑定

1. **原 EntryGuard 新开期限**：freqtrade_bootstrap.py 224–228 对 LIVE 有准入 writer 用 entry_deadline(binding)。reader 已不随 guard 关闭停止求值，不能再报“过期后读不到新包”；它仍不是已证明新规则能走完整入场链。
2. **Wire 最后边界仍用旧 writer 准入**：live_orders_v1.py 97 在 target ENTRY 上调用 _owner_entry_allowed；56–58 在 binding.live_entry_admission 存在且其 entry_deadline 已到时返回 False。即使新规则有效，也未由此替代原 writer 入场有效期。该判断是直接可达的函数条件；本切片未证明现场已触发。
3. **原 writer 币池／周期**：ordinary.py 124–126 要求 needed 是 binding.pairs 子集，且每个 source.timeframe 等于 bot.strategy.timeframe；client.expected 225–226 仍要求 pair 在 binding.pairs。要扩币／异周期，需真实行情订阅、热身与每规则时钟，不能只发布更大的 sources 清单。

原 EXIT 缺口：client.live_rule_inputs 165–166 先丢到期 A；bootstrap.observe_live_rule_inputs 将剩余 sources 交 ordinary.evaluate；ordinary 158–159、253–254 只在该集合中求 exit。net 新版保留 A target，但拒绝含已到期 A exit 的 decision（独立实测 live_net_rule_members_changed）。仅保留量不等于保全原规则退出。

入场时点：ordinary.py 117–121 仍用当前 writer 周期 boundary + min(interval, signal_ttl_seconds) 为当前信号窗口。把上次目标随时拿来建仓属新增规则语义，须以原签入口／退出及信号 TTL 核证；不从“处于目标持有期”推出可任意时点首开。原签包 5143 缺件继续 UNKNOWN。

## 审者与最小验收

施工和现场采用由 Main 原 #1064 承接。本次独立只读审查者是 GPT-6 Astra Pro / expiry_independent，限函数差额。生产前按冻结 [ROLES_SCOREBOARD](https://github.com/aba415319ming/quant-fabric/blob/bf49c2d0289faf9b133043571f0c9f0e344c8a52/ROLES_SCOREBOARD.md)：非施工者 Opus high；额度不可用时用未参与施工且可用的 Codex 独立只读审，记录真实模型、版本和实际读过的调用链。已有同版同域有效审查复用，不另加全量重审或新排期。

最小连续验收：空仓发布两份各自有效规则→现有资金策略批准→同币净额／现仓／在途求差→原 Wire 单次下单→部分成交／UNKNOWN沿原编号恢复→逐规则费用归属；再将 A 入场到期，验证不重补 A、不冻结有效 B，且 A 原退出仍执行。只有原函数和实际调用结果支持，才签该差额；本报告不给整链 GO。

主源码：
- [558ef 的九文件差额](https://github.com/aba415319ming/quant-fabric/blob/558ef957f72d2caea61347d485494deed89df3a4/executor/live_account_v1.py)
- [65f 的 Worker 输入](https://github.com/aba415319ming/quant-fabric/blob/65f4775ca7b2c9fcf83d1e70dfba9cff424b6b43/executor/account_native_client.py)
- [65f 的策略求值](https://github.com/aba415319ming/quant-fabric/blob/65f4775ca7b2c9fcf83d1e70dfba9cff424b6b43/executor/account_native_ordinary.py)
- [65f 的净目标](https://github.com/aba415319ming/quant-fabric/blob/65f4775ca7b2c9fcf83d1e70dfba9cff424b6b43/executor/live_net_targets.py)
- [65f 的最后下单边界](https://github.com/aba415319ming/quant-fabric/blob/65f4775ca7b2c9fcf83d1e70dfba9cff424b6b43/executor/live_orders_v1.py)
