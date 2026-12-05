# R53 执行限制隔离判断（先于别席意见）

冻结工程源：aba415319ming/quant-fabric@3be0d1262476d83b2d4b90a40edfdbec31de5a44。读取 AGENTS.md、SOP.md、ROLES_SCOREBOARD.md 及 execution_sources/source_manifest.json 所列源码，21/21 Git blob SHA 核同。未读取 Claude/GPT 评论或 PR 讨论；未读取生产/配置/密钥/Hub。Main 最新机器原输出尚缺，故本报告仅判冻结代码能力，不判已加载/现场已生效。

## 独立判断

1. SOP S25 在规则文字上已取消固定总额、单笔、比例和杠杆上限；源码 schema_version=2 的 dynamic_policy 与 allocation 分支确实不使用 LEGACY_POLICY 的 500/50/1 固定上限。不能看见 LEGACY_POLICY 常量就判当前动态执行受其约束。实际加载 profile 与已签包版本缺证。
2. 多币并行持仓已在配置中允许：max_open_trades=-1；max_pending_intents=1 是未确认提交槽，不是只能持有一仓。ORDER_KNOWN 明确不计占用槽。安全的单写者可以顺序提交并同时持有多币，不必先改账户并发才能提高同时持仓数。
3. 同币不叠是实质限制：S25；config_for(position_adjustment_enable=False)；bootstrap.init 拒绝打开该开关；account_gate._entry_reason 的 SAME_PAIR_ALREADY_OWNED；bootstrap.order 对同币已有 FT Trade 拒绝。仅打开 FT 参数不能通全链。
4. 现有能力还不能称“任意签名规则数据驱动的稳定执行器”：position_policy 动态算法仍是固定 allowlist 与源码分支，包带策略源码且 consumer 做特定策略/规则绑定。已具稳定验签、身份、订单预留和动态风险计算骨架，但未观察到多规则同币净目标聚合、贡献账、部分减仓分摊、持仓内调整和变更杠杆合同。不能把 absence search 当全仓不存在证明，仍待全路径定向核查。
5. 可先拆的是把实验表达力限制在固定杠杆/币数/同币一策略的假设；不能直接删除现有防重/对账。最小候选应在单账户单写者下，把多个规则对同币的有符号目标汇总，再由交易所实际净仓、未决订单和已确认 fill 算 delta；规则贡献保在账内。FT Trade、订单、交易所仓位、规则贡献必须分开。
6. 资金计划现有 notional_first 与 legacy margin-first 是不同经济假设：前者先冻名义敞口再选融资，后者更高杠杆会放大名义敞口。不能把“杠杆无固定上限”转换成临场放大风险或 AI 直接下单；必须冻结候选策略与融资/敞口规则后签包。

## 原件定位

- SOP.md S24/S25/S26：首次开发双费净正且前视/递归通过可最小额取数，未有经济资格不得加码；同币不叠；单写/未知订单先对原单。
- executor/position_policy.py: dynamic_policy、validate_policy、allocation、native_plan；schema=2、固定算法 allowlist、先敞口/后融资以及按交易所实际过滤器取最小量。
- executor/freqtrade_consumer.py: config_for，max_open_trades=-1、position_adjustment_enable=False。
- executor/freqtrade_bootstrap.py: install_hooks/init、price、order，冻结回调/动态与 legacy 分支；同币已有仓拦截。
- executor/account_gate_v1.py: _entry_reason，未知/未对账/过期/回撤/预留/同币拥有及提交槽。
- third_party/freqtrade/project.patch：重启不把无回执旧单臆断撤销，保原单身份。

## 推翻条件

- 若冻结源码有已接入的通用规则数据消费者与多规则贡献账/净目标合同，修正第4/5项，按真实调用链复核。
- 若实际加载文件/配置/已签包原件显示 schema=1，则第1项只属可用代码能力，现场仍有 legacy 上限；不得声称已完成放开。
- 若无钥同版本 FT 2026.11 实跑支持同币多个独立 Trade 且项目已正确对账归因，则重估采用原生 position adjustment 还是净目标账。
- 若移除某限制会使未知回执重发、同币双写、reduceOnly 反开、超额预留或贡献账不守恒，则保该防守，改表达层而非删除保护。
- 若扩大搜索/持仓/杠杆在完整费用与冻结回撤下没有可比改善，不记 G1/G2 已改善。

## 下一验点

官方 Binance USD-M 仓位/订单/杠杆合同；Freqtrade 2026.11 原码与 position adjustment/max_open_trades 文档；一个可跑无钥净目标、部分成交、未知单幂等反例。现场 Main 原输出/加载版本仍 UNKNOWN。
