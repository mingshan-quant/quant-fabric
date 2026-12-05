# 资金曲线桥接：独立限域复核
GPT·expiry_audit｜云端隔离目录｜2026-12-04 00:10 JST。
未参与 capital_path_probe.py 施工。只读冻结源码，在本席同字节副本运行；未改 cost 目录或既有 cross_review.md。

## 结论
**该最小实验可作为研究反例和标量费用桥接的核证材料入仓；不是原三方案重新排名结果，也不是生产GO。**
被审最终便携脚本SHA256：6f3e13645ac3015b9df440e17df2de63b8fccd99db8f94f297314ab97eaaa3bb。
独立复跑成功，最终结果在 capital_path_cross_results_portable.json。程序报告的7项检查通过；不把它们当经济样本。初版d048144f到最终版只改变显式--repo-root路径接入，数值和拒绝条件没有变化；本席读差额后按最终字节再跑。

## 直接读过的原方法
- tools/alpha_factory.py：_account、Book.__init__、Book._turnover、Book.run。
- tools/vec_panel_screen.py：ExecutionRisk.__init__及turnover_notional。
- 原blob分别为 f7b5282f2d44d3e37b25173dedea701d178d9f65、1ff370fb97b4bc137cc091e9cdf829a35ed7e5c2。脚本导入前核blob，并核实际import路径；本席副本核验通过。
- 对应SHA256分别为68a9406bfbd9ccf7f814188d0bca583142185232b4231ef5c1581a52af9af409、746d578cf14848c6d34eb4c0b6824be244bf6e1655aa4400aea627c88dab2f40。

## 本轮实跑及边界
1. **复利反例成立。** 原_account在两期合成净收益率上逐期用新权益计量。旧35bp路径净19.38840225；仅对旧仓量改为10bp得到20.487043500；10bp新资金曲线路径得到20.538441000000006。两者跨越合成比较值20.51。这足以反驳“改旧腿成本必然等价原资金曲线重算”。20.51是合成比较值，不能报道为原策略名次已经翻转。
2. **账户阶段与完整Book分开。** 上述20.487/20.538只隔离_account阶段，不声称含Book实际分配。另一个固定S桥接使用原Book运行full_rotation和turnover，分别得到35bp/10bp净值18.9836976037/20.1037043767与19.6963620550/20.3085954276。不能把两组数合并为同一条策略回测。
3. **固定S没有重跑出题器。** 桥接直接读取frozen_scores、既定时点/币序、原行情与资金费事件，调用Book/_books；没有调用factory或重新生成假说。两费率间S字节hash、多空选择和booked掩码核同。资金费事件保持，现金额随原引擎新数量重算，不沿用旧现金额。
4. **费用会改变初始分配，不只改变后续复利。** 原ExecutionRisk allocation=(1-现金预留)/(1+fee)，实验两费率allocation为0.9765819631和0.9790209790，第一期每腿名义48.8290981565与48.9510489510。turnover仍走原预算/已持仓差额函数。
5. **异币成本没有伪装支持。** per_symbol_spreads或per_symbol_fee_rates出现时直接返回UNKNOWN_UNSUPPORTED_COST_MATRIX，net=null，commission_only_replay_run=false；没有取平均费率代替矩阵。标量桥接结果仍明写full_fee_plus_symbol_spread_result=UNKNOWN。
6. **真实输入仍缺。** 复跑使用两币三时点synthetic fixture，real_strategy_repricing=NOT_RUN_MISSING_ORIGINAL_ARRAYS。原候选全集、固定S来源、币序和资金费覆盖仍由上游原账认证；合成成功不能使24h/168h/三方案新口径正数或最好值变为已知。

## 复跑
最终脚本必填--repo-root，从指定冻结checkout/tools读取并核原blob；无需把两份工程源复制进证据PR。为避免默认模式写回cost/capital_path_synthetic_input.json，本席只把同字节最终脚本放在expiry/capital_run，指向已经核同的本地原件目录执行：
python expiry/capital_run/capital_path_probe.py --repo-root cost/capital_source --output expiry/capital_path_cross_results_portable.json

对已有输入可用原脚本的--repo-root/--input/--output，输出不需要写回被审目录。初版与最终便携版分别按同一指定边界复跑，未扩测、未变更既有cost_reprice.py或cross_review.md冻结哈希。

