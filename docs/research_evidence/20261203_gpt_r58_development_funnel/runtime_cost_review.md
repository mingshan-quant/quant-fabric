# R58 非施工者独立审——中筛过滤器及 WAIT 开发路径

本席未参与 `development_funnel.py` 或 `vec_panel_screen.py` 施工，不外发、不改作者源码、不调用交易所。先写 `runtime_cost_review_independent.md`（SHA256 `6d980c0f62b233952301d04605b0dcd6fb65bfda48460518dbdb07a11dc3b2cb`），后读实现。额外WAIT假设见 `runtime_cost_review_wait_hypothesis.md`。

## 结论

对本次实际审到的两个差额给 **限域 GO**：

- `core/producer/development_funnel.py` SHA256 `8bde89ff99dee4ad3cf47b52aa101407d353cdd2e5da64f6249e6ea9090bc636`。
- `tools/vec_panel_screen.py` SHA256 `746d578cf14848c6d34eb4c0b6824be244bf6e1655aa4400aea627c88dab2f40`。

此结论只指模型过滤器不再吞掉原close/reopen交易腿，以及真实可达的统计WAIT块不会阻断其中完整开发候选；不代整个selector统计含义审查、Main消费者接入、现场产能或S24/实盘资格。

## 1. 同币同毫秒原模型两腿

初读版 `a8a0f49ff9196f30fea9120ce446fa360d3b4d1af400232fecb18eab143ab63b` 将同币同毫秒trace净额合并；原向量器明确short再抵押close/reopen有两腿并计两边费用。另一非施工审已交该反例，故本席不重复列新发现。

修后逐腿核量，本席独立实跑 `EXIT +.01 / ENTRY -.01`，同价100、最小额5：两笔都回 `below_minimum_order_requires_native_replay`，总体UNKNOWN；把过滤器源改None，两笔都回filter_source，仍UNKNOWN。不得以净额0隐藏两笔原模型交易。3项通过，脚本 `runtime_cost_review_filter_probe.py`，输出 `runtime_cost_review_filter_results.json`。

`middle_screen` 的 `qualification=NOT_GRANTED`、`executable_net_usdt=None`、`fee_kind=QUOTED_SCHEDULE_ESTIMATE_NOT_FILL` 保留，因此错误及修复影响模型成本/过滤器诊断，不能夸成已发生生产错单或已建立实盘资格。它检查market-order数量/最小额，未对limit报价tick宣称执行证明。

## 2. 实际可达 WAIT / VERDICT_UNKNOWN 块仍可有完整正开发坐标

直接使用冻结 main 原 `alpha_factory.factory`、`run_alpha`、`run_block`、`commit`，没有伪造receipt status或结果行。

合成公开面板4币73小时，同族两个真实表达式 `ret_1h`、`log_qvol`，48小时预热、24小时重平衡。给ret_1h会持有的一币在第50小时一个资金费覆盖缺口；log_qvol选另两币、费用覆盖完整。原评价器产生：

- ret_1h：INCOMPLETE、unknown_legs=1；
- log_qvol：COMPLETE、NEW、net_usdt=2.3323897369937185；
- 同族：SCREENED、verdict=UNKNOWN、effective_ids空；
- 原run_block：WAIT / VERDICT_UNKNOWN；
- 原commit：保存上面完整output、实际receipt hash与绑定line；原screened(line)=True。

修后8bde版对这份实际构造的原receipt，选中log_qvol开发细筛，score UNKNOWN、资格NOT_GRANTED，不把族统计UNKNOWN伪装成经济显著。6检查通过，脚本 `runtime_cost_review_wait_probe.py`，输出 `runtime_cost_review_wait_results.json`。

测试只在公开数组加载、manifest输入指纹、canonical磁盘IO采用明示合成接口；表达式计算、组合持仓/费用、族判断、run_block状态机、receipt构造和selector均执行实际函数。原统计幸存者发布省略，不影响已持久receipt内容；没有识别实际现场某一个被堵候选，也未得现场新增有效细筛量。

冻结 main 来源：run_research_block Git blob `762d617559210e7b8fe41ec59256171a450a3054`；alpha_factory Git blob `f7b5282f2d44d3e37b25173dedea701d178d9f65`。原字节导出随 `runtime_cost_review_source/` 保存，review source SHA见结果JSON。

## Main接入条件与复用

接入时应把 DONE 与实际 `WAIT/VERDICT_UNKNOWN` 的绑定原receipt都提供给开发分配器；保持原统计台账、失败分母、旧BY结果，不把WAIT整块改写DONE。只取其中COMPLETE/NEW、独立科学身份未消费的坐标；其中未知分数明确保UNKNOWN。需要Main现场同窗证明：新题身份→细筛真实领取→结果→DECIDED，不用本次合成通过代现场后效。
