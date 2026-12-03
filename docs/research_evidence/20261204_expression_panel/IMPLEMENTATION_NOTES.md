# 表达式面板原型交接

冻结基线：`aba415319ming/quant-fabric@9dccc67eb6a1c9c239f5603a0ecebe6059c5237e`。
源码缓存与Git blob校验：`../source/IMPLEMENTER_PINS.json`（25件全部核同）。
施工者：GPT云端代码子席；仅新增两个实现文件，不自签，不接Hub，不读钥、不发包。

## 已实现

`tools/expression_panel.py`直接复用`alpha_factory.Panel.eval`与`vec_panel_screen.book`，没有第二套算子。
冻结pairs保留原顺序，整点小时网格保留缺币与缺小时为NaN。
数据列volume按原loader口径为base volume，qvol精确为volume×close。
真实quote_volume/count/taker_quote按字段需要提供；trade_size拒绝用近似quote替代。

研究行r对应策略行r−1，信号只读已闭合条。资格调用原export_fine_book的prior_activity做法，
即V.eligible(ones,qvol)。原导出函数另外做了实际opn[r]资格的同选证明；这个历史证明仍须独立保留。
first_execution_ms固定调仓相位，输入窗口起点不改相位；last_execution_ms只在显式指定时产生末尾平仓。

`producer/expression_panel_strategy.py`每轮直接从DataProvider读取冻结全池，调用同一个核心。
不读frozen_book或录制信号。config可提供qf_expression_panel；单文件包可将同一spec内嵌到
QFExpressionPanel.panel_specification，冲突配置拒绝。

## 实际发现：递归不通过的原有算子

独立测试席已复现：13币、T2401、seed44，各列前2161小时不同、末240小时完全相同。
ts_mean(ret_1h,24)完整前缀仍出现约3.7e-16的虚假分差，选出多空；截到末120小时成为真并列NO_BOOK。
ts_std与ts_corr同类。原因在原A的首次finite基准与全前缀浮点累计，不是本原型复制失真。
禁止用allclose忽略交易选择不同。本原型保留原算子，未擅改研究身份，也没有把这些表达式标成recursive PASS。

可继续分别验证的无前缀归约分支包括ret_1h、ret_24h、log_qvol、delta、ts_rank、cs_rank及其rank_mul/div组合；
rvol_24h内含ts_std，仍属上述风险范围。每个实际候选仍以独立原带校对与递归结果为准。
Main若修A，可将mean/std/corr变成窗口自身确定性归约并分块控制内存；须以新源码/新证据身份重跑，而非改旧结果。

## 单文件构建，不改四文件契约

原件：producer/contract_v1.py:16固定strategy.py、params.json、config_fragment.json、evidence.json；
executor/freqtrade_consumer.py::config_for从白名单字段重建配置，不保留qf_expression_panel；
同文件prepare只把strategy.py写到input/strategies。

核心新增render_strategy_bundle(source_root,spec)，从冻结A/V/panel_from_pit提取所需AST节点的原始源码文字，
校验原Git blob；只改导入连接，用私有模块装入同一源码，不手抄算子。生成strategy.py内嵌冻结spec。
构建示意（source_root为冻结源码检出，运行PYTHONPATH同时含新件与冻结源码）：

```python
from pathlib import Path
from tools.expression_panel import PanelSpec, render_strategy_bundle

# spec_data必须由已核的原候选PACKET/RECEIPT取得，不能从本夹具冒候选。
spec = PanelSpec.from_mapping(spec_data)
Path(output_directory, "strategy.py").write_text(render_strategy_bundle(source_root, spec))
```

本目录bundle/strategy.py只是ret_24h三币假数据导入样例，非真实候选；初版43,971字节，低于50KB。
已做源/core与bundle的100点相等冒烟，使用IStrategy导入桩，只说明闭包导入可解。
尚未通过Hub intake、真实Freqtrade resolver或签名契约；bundle不会授予资格或绕过这些入口。

## Main最小接点

1. 保留原consumer/signing四文件边界，用已核原候选生成单strategy源码；或安装并pin共享模块闭包。
2. executor/freqtrade_bootstrap.py::install_hooks在1281/1282会替换
   strategy.custom_stake_amount与strategy.leverage，复用position_policy.frozen_stake/native_plan。
   不需要策略多继承。原型未装这些hooks时LIVE的stake为0，故不能直接实盘。
3. 现VOL_STOP_SIGNAL_V1通用分配路径可读close/enter_long/enter_short，但采用前要核现policy范围。
   它按最后一根收益/波动/止损分配，与粗筛等权1x、2%准备金账不同；信号相同不等于净值相同。
4. RULE_PROBE路径明确要求long、delayed-return属性和原注册计划；FORECAST路径要求trade_horizon与预测列。
   不得把表达式策略伪装到任一专用契约。S24证据/准入契约由Main按实际范围接入。
5. 标准OHLCV DataProvider不包含原始资金费+已证覆盖。资金费表达式需要显式
   dp.get_qf_panel_funding(pair,until_ms)提供events与known；缺源报PanelInputUnavailable，绝不充零。
6. 在原环境对同一个最终strategy.py、同一个冻结spec/data跑原带逐点、官方lookahead-analysis、
   官方recursive-analysis；然后核同写者费用/资金费/仓位分配路径。当前未跑SDK原生验证。

## 当前验证与缺口

本席编译通过；11表达式×30调仓点、13币自测与原A.Panel的scores完全相等，targets完全相同。
独立测试在../check维护，不由施工者签字。已发现递归反例必须保留为失败证据。
云端有numpy/pandas，无Freqtrade与pytest；未新建环境或付费安装。
未持有实际候选PACKET/RECEIPT/原行情，因此真实候选逐点结果、原生SDK结果、费用盈利和上线后效均UNKNOWN。
