# R53 统计独立判断（先读目标与冻结原件，未读其他席位结论）
冻结基线：aba415319ming/quant-fabric @ 3be0d1262476d83b2d4b90a40edfdbec31de5a44。
角色：GPT 云端隔离研究/反证子席；非 Main；不触现场、密钥、生产或 GitHub 写入。
初判冻结：2026-12-03 UTC；外部学术检索之前。

## 独判与推翻条件
1. 扩大搜索可以增加真机会，也必然增加纯噪声的极端赢家。粗筛后在同一价格历史更精细回放能纠正成交/成本/前视错误，不能单凭精度取消选择偏差。推翻条件：证明细筛评价数据在假说/参数/币池/窗口/模型选择中从未暴露，或全搜索校正与真实选择程序一致且有效；这会推翻“该次细筛仅重复同数据”的判断，不会证明任意细筛均独立。
2. 胜率×频率不能决定利润；需比较每笔净期望、共同资本占用、成本随规模/换手变化、尾部损失及依赖。提高胜率可以靠缩小止盈/扩大止损制造，频率增加只有边际净期望为正且容量/风险可接受时才增益。推翻条件：在冻结同资本/同风险/全成本可比试验中，新增机会的净增量与回撤确实更优。
3. 杠杆与币数应是可搜索决策变量，不凭无据常数封死。扩池可能增加独立机会也可能增加相关尾险、滑点和多重选择；杠杆会放大正负收益，几何增长并非随杠杆单调。推翻条件：实测挑战者组合在相同资本风险条件下费用后增长与既定回撤约束改进。
4. “仓里有 FDR/PBO”不等于已消除过拟合。必须连到实际调用、完整失败分母、正确零模型、真实选择准则、可消费结果、采用后效果。DSR 未在已读关键消费者中观察到；不据此宣称全仓不存在。PBO 当前源码明确 retrospective diagnostic_only；它不能自己证明未来盈利。
5. 当前明确先核消费者和适用性，再谈增设/拆除门槛。实验数值只作反例与机制说明，不赋策略经济资格、不产生新放行条件。

## 直接原件依据
- AGENTS.md：⑨第2步先独立判断；云读冻结快照，缺证 UNKNOWN；无同域认领且写域内缺陷方可准备修复，Main 串行合入。
- SOP.md 总则1、S6、S8、S20—S25：G1真实成本后账户净收益及回撤；周期/杠杆/币数/频率按证据放开；完整试验与失败分母；同机制参数非独立假说；DSR/PBO按实际试验、相关收益同窗；回放不充样本外。
- PIPELINE.md §1、§4：粗筛仅分流；细测包含完整回放与未见留出；每折选择只用训练信息；暴露窗口进入历史；经济与工程后效分证。
- tools/alpha_factory.py 1—8、1034—1099、1175—1295：family-max零模型，BY（默认）/BH（可选）；同一次调用已SCREENED族构成m；输出 scope COARSE_RESEARCH_ONLY、qualification NOT_GRANTED；survives_fdr不自动等经济资格。
- tools/vec_panel_screen.py 1—95、507—659：同一组bar×coin随机重标，用每次族最大值构造零模型；Monte Carlo p=(1+h)/(B+1)；未知不变零，有限采样有p分辨率。
- tools/research_pbo.py 1—10、128—163、225—230：要求调用方供应完整、同步收益矩阵；选拔标准是均值净PnL，非production TEST复合排名；midrank处理并列，diagnostic_only=True；CLI无法单独证明调用方未遗漏试验。
- tools/run_research_block.py 1—102：实际块级runner会调用alpha_factory/research_batch；按state所有已筛block重算BY并当前handoff，避免旧survivors历史当当前放行；未取得现场state或消费者领取原账，运行采用与实际有效输入仍UNKNOWN。新阶段选择按已有family结果调整，静态BY对适应性供给/连续查看的总体覆盖尚需核其声明范围。
- 已直接读 tools/research_batch.py、producer/freqai_research.py、producer/forward_paper_eligibility.py、core/producer/pack_new.py、core/producer/generated_return_risk.py、producer/research_evaluation.py、producer/node_research_current.json、producer/paper_forward_comparison.py。未读取Claude/GPT评论或报告；源码注释属于被审原件，引用其中的外部结论不视为已核证明。

## 接下来最小验点
- 追踪run_research_block.current_handoff实际消费者和DSR相关实现，明确已有校正边界与缺证。
- 固定种子、完整搜索分母：纯噪声搜索N递增，训练赢家、同历史精确复算、独立未来和选择校正对比。
- 胜率/频率/杠杆反例；原论文验证校正条件；所有结果只为合成研究。

