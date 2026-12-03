# R53：搜索越多，如何把发现能力与幸运赢家分开
冻结：aba415319ming/quant-fabric @ 3be0d1262476d83b2d4b90a40edfdbec31de5a44。
身份：GPT云端隔离研究/反证子席，非Main。原始独判见 statistics_independent.md；先冻结独判，再查论文，未读取Claude/GPT评论或报告。
源码23/23 Git blob核同，清单见 statistics_sources/manifest.json。没有GitHub写入、没有生产修改、没有实盘动作。

## 结果
扩大搜索值得继续；提高同数据回放精度、提高胜率、提高次数或杠杆，均不自动提高真实费用后利润。应把两类工作分别量：执行与成本更准确，是工程改善；新独立信息支持净优势，才是经济证据。规则已允许按证据扩币、调频、调杠杆，无需另设无据常数。

最重要的源码发现是**有两条不同的粗筛链，不能混报为全链已经做FDR/PBO**：
1. alpha/向量块研究链确有实际BY调用、完整state内筛选分母和当前交接验证。
2. 原生SDK粗筛的直接判定是成交不足/净正/净非正；这条函数没有调用BY/PBO/DSR，且明确 ranking_eligible=False。
3. PBO独立工具确实可执行，但明确是回顾诊断，选择准则为均值净PnL，不是生产TEST的复合排序。
4. 在本次直接读取的关键实现中未观察到DSR调用；这不是全仓不存在的证明，更不是现场未运行的证明。实际加载、台账输入与消费者自然领取尚无云端原证，记UNKNOWN。

## 固定种子最小实验
脚本 selection_bias_experiment.py；seed=20261203；Python3.12.16、NumPy2.3.5、SciPy1.17.0。2000次重复，每次最多10000个先验固定纯噪声净收益假说；每个均为252期正态净收益，真净期望为零。使用其精确充分统计量生成样本均值，粗筛将均值舍入到0.1bp，细算读同历史的全精度。每次只按训练结果固定一个赢家，再看独立未来，绝不在未来重挑。嵌套N集合不能把各行分母相加；独立最大搜索分母2000万，合成设计无失败或删行。

|每次搜索题数|同历史精算的赢家平均标准化Sharpe|独立未来均值|未校正显著/2000|Bonferroni显著/2000|BY有拒绝/2000|
|---:|---:|---:|---:|---:|---:|
|1|-0.002|0.001|103|103|103|
|10|1.544|0.016|807|96|38|
|100|2.499|0.009|1991|89|21|
|1000|3.238|-0.036|2000|98|13|
|10000|3.854|-0.034|2000|106|5|

此处“Sharpe”使用已知σ与252期年化，不能直接视为真实金融序列样本Sharpe。未来均值-0.034的Monte Carlo标准误0.02285，与零相容，不能说策略具有负预期。未来名义5%检验在10000题行误过112/2000，说明独立确认仍有误差，并非神奇归零。BY相较Bonferroni的数值差异来自其任意依赖保护在全零情形较保守，不表明BY永远更差或更好。

另有完全显式252×10000日收益矩阵：粗算赢家Sharpe3.324，原历史精算3.368，固定赢家未见未来-0.072。这个单例及重复试验共同反驳“精细回放本身能消除搜索运气”。

### 真实仓库PBO函数也实跑
直接加载冻结原件 tools/research_pbo.py.cscv，128期×128纯噪声完整列，8块、70种组合：
- pbo_below_median=0.5；
- selected_oos_loss_fraction=36/70=0.514286；
- diagnostic_only=True。
又通过原CLI对 pbo_synthetic_input.json复跑，结果与函数调用逐字段一致。没有给策略经济资格。原CLI只核矩阵形状、有限值与列身份；“这些就是所有研究过的策略”仍需原试验账绑定，不能由矩阵自身证明。

### 连续查看的BY边界
在全零假设下生成独立均匀p值，固定终点m=1000执行一次BY，模拟误拒72/10000。若每个前缀都看结果，新来的p_i≤0.05/(iH_i)就足以使该前缀BY拒绝。因此“历史上至少一次BY拒绝”的解析概率下界：
1−∏[1−0.05/(iH_i)] = 13.6302%。
固定种子模拟下界事件1423/10000。它严格反驳“每次BY是5%，整个连续搜索历史也最多5%”的解释。它**不直接证明项目当前交接或经济资格有缺陷**：现代码正确拒绝过期交接，并把粗筛限定为研究；最终未见证据与真正采用者的消费口径尚须查清。不能用此例再添加一道人为固定门。

## 源码调用与边界
以下位置均以冻结文件为准：

|对象|实际实现|已经做到|不能据此宣称|
|---|---|---|---|
|alpha_factory.py 984—1030、1272—1294|族内所有已接收坐标的共同随机重标最大值；族间BY/BH|对该次冻结族集合的选择作统计处理；未知不伪装完整|已经覆盖所有历史设计、AI改题、所有state与未来盈利|
|research_batch.py 87—104、294—348、371—449|默认BY；未知p仍在m；原池缺币等待|保本次族分母；不静默删掉困难币|有效p条件自动成立；FDR等于亏损概率|
|run_research_block.py 482—510、654—703|科学身份去重、首筛计划绑定；所有state已筛族重算BY；current_handoff核前缀/receipt|不是只对幸存者校正；当前handoff不能冒用旧列表|全项目跨state、持续自适应改题及任何时刻误报已受控制|
|run_research_block.py 1292—1451|export_fine_book确实消费current_handoff；同原始数据、同窗导出|BY出口接到了具体细测导出函数|这次导出创造新的OOS信息|
|generated_history_supply.py 228—240、369—442|同一coarse包注册1倍/2倍费用原生回放|核引擎差额与成本敏感性|费用重评是新发现或独立确认|
|generated_history_supply.py 968—1044|原生SDK粗筛：trades<minimum→INSUFFICIENT；exact_net>0→ADVANCE；否则REJECT；ranking_eligible=False|低成本分流的逻辑与经济资格有区分|这条原生路径已经调用另一路的BY/PBO/DSR|
|research_pbo.py 128—163、225—230|CSCV按均值净PnL选赢家、OOS用中位秩；完整输入由调用者提供|可执行的回顾选择不稳定诊断|替代生产复合排名诊断、真正前向验证或真实成本确认|
|research_evaluation.py 342|cumulative_trial_count=UNKNOWN_REQUIRES_ORIGINAL_EXPERIMENT_LEDGER|明确不把单条会计路径当全部试验分母|DSR/PBO总分母已经自动完备|

需要保留的关键条件：
- family-max随机化p的(1+h)/(B+1)公式并不自己证明交换性。按bar×coin重标是否符合所选零假设、是否改变信号持久性/风险暴露，需用与真实收益依赖相称的零模型校准；不能仅凭BY处理相关性，就认为输入p一定有效。
- BY控制的是“被拒绝零假设中错误拒绝的期望比例”，且单位是该实现的族/块。它不是“这只策略有95%概率赚钱”，也不保证一族内每个坐标有效。
- DSR要求试验范围及相关性、收益长度与非正态矩，不应把“粗筛题数”“信号相关聚类数”未经核算直接代入独立试验数。PBO还要匹配真实选择准则。
- 同一时期多个币、重叠持有或多个频率不天然提供独立样本。独立留出反复根据结果改题后会成为开发数据；原pipeline对此已有明确规则，执行是否落实需原件核。

## 胜率、频率、杠杆反例
固定每笔名义规模与一个相同观察周期，E净/笔=p×平均盈利−(1−p)×平均亏损−平均全成本：
- A：55%胜率，赢100bp、输80bp、成本5bp；每笔+14bp，10笔期望+140bp。
- B：80%胜率，赢20bp、输100bp、成本5bp；每笔−9bp，40笔期望−360bp。
胜率和频率同时提高，仍能亏得更多。此处只为代数反例，不声称现实容量或可独立重复。

再取每笔已扣成本的收益+1%概率55%、−1%概率45%；线性杠杆L且暂不计融资/强平，长期每笔期望对数增长g(L)=0.55log(1+0.01L)+0.45log(1−0.01L)：
- 1倍：0.000950；
- 5倍：0.003753；
- 10倍：0.005008；
- 20倍：−0.000138；
- 50倍：−0.088910。
算术期望随杠杆增加，而长期几何增长先升后降。本例10倍最优只属于这个已知分布，不是建议杠杆，更不是项目新上限。真实费用、跳空、强平和估计误差会改变最优值。

扩币的恰当比较是“同资本现有组合A”对“加入新币/规则后的组合B”，核新增净收益、共同占用、相关尾险和回撤。增币数不是目标本身，但不应凭旧固定币数挡住有价值机会。

## G1/O1/G2下一验点
- G1：Main仅取会改变采用决定的原件：实际加载的粗筛路线、完整trial→选择→细测→未见窗口→前向→采用链，以及同窗费用后组合增量。粗筛量和净正回放不能直接报成已证利润提升。
- O1：沿现有统计与资格链补消费者缺证；不要为了形式上“更科学”把每批研究变成人工审批。初次最小额采样与加码资格仍分开，照已有S24/S25。
- G2：改筛选方法要先冻结共同机会、总资本/风险、计算成本与评价期；比较留下的新候选质量和前向净增量，误杀、UNKNOWN、失败全保。没有采用后可比原件，就记待验。
- 无可确认的当前实现错误足以在本轮冒然改Main；已有设计上的明确保护不应删除。连续FDR、零模型适用性、原生链统计覆盖均给出了具体反证/缺口，后续应先核真实消费者而非凭文档补新门。

## 原论文与官方来源
仅使用原论文/作者与出版社来源；引用以具体假设为边界，不引申成策略盈利证明：
1. Bailey, Borwein, López de Prado, Zhu (2015), The Probability of Backtest Overfitting，算法2.3完整试验矩阵与选择准则：
https://www.davidhbailey.com/dhbpapers/backtest-prob.pdf
2. Bailey & López de Prado (2014), The Deflated Sharpe Ratio，选择偏差、非正态以及附录A.3相关试验的有效数量：
https://www.davidhbailey.com/dhbpapers/deflated-sharpe.pdf
3. Benjamini & Yekutieli (2001), The Control of the False Discovery Rate in Multiple Testing Under Dependency，定理1.2/1.3：
https://www.math.tau.ac.il/~ybenja/MyPapers/benjamini_yekutieli_ANNSTAT2001.pdf
4. Dwork et al. (2015), Generalization in Adaptive Data Analysis and Holdout Reuse，静态多重检验与反复自适应使用留出的区别：
https://proceedings.neurips.cc/paper_files/paper/2015/file/bad5f33780c42f2588878a9d07405083-Paper.pdf
5. Kelly (1956), A New Interpretation of Information Rate，长期对数增长：
https://www.princeton.edu/~wbialek/rome/refs/kelly_56.pdf
6. White (2000), A Reality Check for Data Snooping，全套规则比较与数据窥探：
https://onlinelibrary.wiley.com/doi/10.1111/1468-0262.00152

## 复跑与复核
命令（所在目录包含statistics_sources/tools/research_pbo.py）：
python selection_bias_experiment.py --output selection_bias_results.json
python statistics_sources/tools/research_pbo.py pbo_synthetic_input.json --partitions 8

完整结果 selection_bias_results.json；PBO全矩阵 pbo_synthetic_input.json；原CLI输出 pbo_cli_output.json；标准输出 selection_bias_stdout.txt。
selection_bias_results.json SHA256：fcb1472f2c65084cb7b3e0945d532a1639c6d0c4e200af178ac40b08d7f022da。
脚本 SHA256：9ca0f89191631134b428ccc7eef21c98dbf7eee765675d7a59efb102b5df8e36。
独立非施工者 r53_execution_limits 已只读复核：未发现推翻主结论的问题；确认BY逐前缀概率下界、固定种子、未来不重选、嵌套分母；要求保留已知σ和合成设计等限定，本报告已纳入。
