# R56 runtime consumer 独立判断冻结

- 席位：GPT 云端隔离代码席；无 SSH、密钥或生产动作。
- 基线：aba415319ming/quant-fabric main `b603b7bd79ad27c782199856fa50341de6b62607`。
- 原证：GitHub exact-ref AGENTS/SOP/ROLES；完整树未截断；下述执行文件用树 blob 与本地 r55 原源码逐个 git-blob SHA 核同后直接阅读。
- 旧候选：PR1056 exact head `98eb5c83fcd4f76e87ebf7025cb030ad885529f0` 的 executor/held_rule_adoption.py（blob d422f161981f686a8e0f962b2af061e405533727）与 executor/opportunity_revalidation.py（blob 46e88143ea794d446933d82ee6f183ac3e5a6999），从 GitHub 直接取读。
- 隔离界：未读任何 PR 讨论或 Claude 结论。冻结前收到 root 自动消息，含“#1057 仅 profile 修复”的别席摘要；本判断不以它为证，当前源码判断在此前已直接读得。因消息不可撤读，不把本轮称为完全未接触别席摘要；下文只依据所列源码。

## 判断

1. 当前 main 完整树不包含 held_rule_adoption / opportunity_revalidation 两模块。已读原执行链未导入它们。PR1056 的 dispatch_exit、refresh_data、revalidate_entry 均要求 caller 提供真实 evaluator/reader/持久原账；它们没有实现这些信任边界。
2. 当前已存在的带仓续接为严格等价 TEST entry-source 续接：
   - NativeSupervisor 循环 -> native_test_rotation.consider -> _consider_held_test。
   - _consider_held_test 明确拒 LIVE、dynamic/account_policy、daily；有仓且无未结订单并达到 checkpoint 后调用 NativeAccountRoot.select_equivalent_entry。
   - select_equivalent_entry 对剔除收件/寿命/派生身份后的整个 prepared recipe 比相等，源码/参数/ROI/执行件变更均拒；持久 entry_source 在原 AccountGate 事务。
   - expired_writer_control / EntryGuard.allow / OrdinaryAccount.begin_entry 消费 entry_source；原 Freqtrade worker、Trade/Order DB、trade.strategy 仍属于 writer A。
3. LIVE 实际换包仍经 native_test_rotation.consider 的空仓路径；切换前 fresh collect_native 明确拒任何 is_open trade / ft_is_open order。不能把 TEST 等价续寿称为 LIVE 带仓换新策略。
4. “只让 LIVE 过 _consider_held_test”或“只换 bot.strategy”均不构成可用接线：
   - bootstrap init 只按一个 binding 验 loaded_strategy_source、params、pair_whitelist，输入位置固定 /input/strategies；没有历史规则 loader。
   - bootstrap 对 exit 只包装 execute_trade_exit；选择退出理由此前已在原 Freqtrade handle_trade -> _check_and_execute_exit -> strategy.should_exit 上完成。只在 execute_trade_exit 才派发旧规则太迟。
   - handle_trade 的 config/use_exit_signal、dataframe timeframe、get_exit_signal，should_exit 的 ROI/stoploss/custom_exit，以及 execute_trade_exit 的确认/价格/ordertype 都须同一原规则上下文；单 custom_exit 不覆盖。
   - collect_native 对全部 trade 强制 strategy == binding.strategy_class 且 pair in binding.pairs；混合旧新策略/币池会先被 native_trade_binding 拒绝。
   - entry_authority 仅 version 1 TEST 等价 recipe 路径；它没有新规则加载、LIVE admission 或多 owner 契约。
   - 数据刷新只有当前 bot.strategy 的分析入口；PR1056 的 data union 只是纯返回值，未进入真实 DataProvider。
5. 最短完整路径应保持原唯一写者/原 DB，将“入场来源”和“历史退出归属”分别接入现有入口；新策略最小额资格沿 S24/S25，并不需要新增本人授权，但未有实际消费者不应宣称能带仓直接换上。

## 优先可施工切片（待写域协调）

拟写现有文件：executor/freqtrade_bootstrap.py；对应现有 tests 中 bootstrap integration（若 Main 认领该域则不写）。
目标切片：把旧规则分发前移到原 Freqtrade handle_trade / exit_positions 调用之前，并使整段退出栈使用原规则、原 timeframe/config/data，不把路由仅置于 execute_trade_exit。加载来源、入场权限、数据并集和归属仍需相邻施工明确提供，不能用手填 routing dict 冒生产可用。

更保守且当轮立即可交的独立源实验：
- 使用 exact 原 Freqtrade 方法，A(旧仓)与 B(当前入场)的 ROI/stop/confirm/TF 故意相反。
- 实证“仅换 custom_exit/execute_trade_exit”导致 B 的 should_exit 先决定，旧 A 原规则失效。
- 以 main 的 collect_native 真实 SQLite 输入放 A/B 两 strategy 行，复现 native_trade_binding；不改 DB 身份、无交易网络。
这两个实验可作为 Main loader/完整退出/归属接线的具体验收输入，而不是另造无调用者模块。

## 证伪条件

- 若同版 main 存在已核真实入口加载多个 rule 版本且该原 Freqtrade 完整退出栈按原 owner 执行，以上“缺 loader/exit consumer”结论撤回。
- 若 LIVE exact consumer 在持仓且无未结单状态实际采纳不同 source/params 包、保原 DB/交易身份，并原生 old exit 与新 entry 都运行，则“LIVE 仍空仓换包”结论撤回。
- 若原 collect_native 在不改旧 trade.strategy/pair 的条件下接受多个已验证 owner，则归属首断撤回。
- 候选验收必须同时证明：旧 A ROI/stoploss/custom_exit/confirm/timeout/TF 分支不被 B 覆盖；A 退出不受 B 到期或停新开影响；新入场只在当前签包权限；同币不叠；同一真实 DB/订单/feedback 身份连续；unknown/partial 只对原单查，不重送。
- 仅纯函数测试通过、mock reader 返回、文件合入或新模块存在均不能证伪消费者缺口。

