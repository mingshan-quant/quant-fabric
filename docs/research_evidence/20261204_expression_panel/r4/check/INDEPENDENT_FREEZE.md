# R4 独立适配复核预注册

审查席：GPT 云端非施工者；仅原件独判，未读本轮 GitHub 作者评论，未读实现席新代码或结论。原 Main 头 d4701e2e439a9a8b24881d6cf568c3e8f637477b；原适配源为 r3/impl。本席不改实现、不接现场。

## 原件判断与推翻条件

1. Main LiveRuleEvaluator._signals 只在 callable(strategy.bind_closed_panel) 时调用闭合面板源，并将同源字段加入 RuleDataProvider；r3 原适配器无该方法，trade_size/trades/taker_imb 需要的字段没有入路，首断明确。若原调用链另一入口已有全部精确字段，应撤回此判断。
2. 扩展字段仅 quote_volume/count/taker_quote；high/low 等 OHLCV 字段不能触发新面板门。任意 OHLCV-only 表达式被 bind_closed_panel 暴露或阻断即失败。
3. 原 closed_panel_rows 绑定同一个 boundary、完整连续闭合 OHLCV，ClosedPanelWitness 对同小时差异重叠隔离。RuleDataProvider 通过 date 合并，适配器不得自行换列语义、顺序、币池或参数。官方原函数 AST + 依赖桩能证局部调用语义，不能证明官方 SDK 装机、完整 analyze 路径或经济资格。
4. 最小验证冻结：完整闭合数据与直接完整字段 alpha 输入/分数/多空集合精确相等；缺币/缺行/重复/冲突、形成中 K 线与错 boundary 不混入；同 timestamp 重算能反映变更且主源冲突不能被重新启用；币池/参数冻结拒绝改写；OHLCV-only 无额外门。
5. 使用原 Main closed_panel_rows / ClosedPanelWitness / RuleDataProvider / _signals 函数 AST；Stub 只承担 Freqtrade 生命周期/类载入等无法安装依赖，并逐项明示。若 runtime/model 版本不匹配，保 UNKNOWN，不签官方 SDK 或实盘 GO。

输入为固定 seed=20261203 合成开发样本，本席测试结果仅工程局部；不抵销既有共享算子 recursive 反例，不捏造费用、资金费、收益或收益资格。
