# G1 informative时间语义：适用窄审

2026-10-07 UTC。裁决：有限GO，支持固定源码与严格输入条件下的时间语义结论；不构成真实安装、全Freqtrade运行、正式准入或交易资格。

## 固定身份

- quant-fabric payload：fedd9d8ade5a34bb0448268f8180bdd35bd52762
- metadata：b2591e52d58c443f7ca95a12b2de42a3af26fe1c
- 路径：evidence/g1-informative-time-semantics-r1-20261007/
- manifest SHA256：3622236dcd42f0893dd03c3d7881d5feb48ac51923f55113468c546a2ca26929
- 18件118021B均独立核大小、SHA256和Git blob。Git比较仅新增此目录18件，未改生产实现
- 三份upstream文件另从freqtrade/freqtrade固定9f10e357a93c1dcf10c2a2b367659214d89c073e直接取回，与交付全文逐字节一致，不只相信builder的来源声明
- execution-contract保持28eed4d8054702d74d55c54309a198825b25257c248ba3641cffc41ec84d6cc6；rendered源码保持8a4e72696b9ef3857bb7fda1ca3f7e567117a1006b80e99a51d40ccdce9f60de

## 可以消费的结论

原_prepare_informative_pair对base1h/mark1h直接使用原date作为merge标签，不增加一小时。固定informative回调是identity，格式产生mark_close。对递增、唯一、连续、相同整点UTC candle-open轴，并且输入不可变、缓存为空或确由相同输入构造的情况，合并mark_close与R2同标签直接对齐一致。之后使用相同六方法，向量等价有源码依据，无需改shift、候选或001。

这个结论只闭合源代码层面的条件关系；R2历史全量结果仍是原工程消费，不能改称本次运行了完整Freqtrade。

固定生成方法还使用当前行volume>0。因此lag1价格特征不能把整根当前bar的信号放到同bar开盘；完整当前bar volume在收盘才固定。行date是开盘标签，不是发单或成交时间。此结论也不保证恰在收盘即成交，未覆盖provider发布延迟、下单调度、成交价或费用。

## 两个新观察

本次不重跑作者10个merge/2个normalizer测试，也不重跑R1/R2或现场。只运行两个新增边界观察；使用原已固定函数体，未另写合并/策略实现。

### 1. 首段补值可在错轴数据上带入未来标签

3行合成、有限且OHLC几何有效的数据：base标签为00:00、01:00、02:00；mark首标签改为00:30，后两行仍01:00、02:00。原_create_and_merge_informative_pair及merge helper输出base00:00的mark_date=00:30、mark_close=110。

原因是首段特殊补值选取“首个成功合并标签之前”的最后informative行，并未逐个要求其标签不晚于每个待补base行。该反例在同1h参数下成立，故不能泛化为“same1h合并总是只取过去”或将源码注释当证明。

它不推翻固定原件结论：这份错轴合成输入违反原材料严格整点/连续/精确同轴约束，实际完整原包不是此输入。现有材料检查必须留在合并之前；不得借一般ffill默认行为放宽。未声称原现场出现该问题，不要求改候选或重跑市场数据。

### 2. 空prior与未认证parent字符串可通过局部normalizer

对同一冻结合同，原normalize_proposal在prior_keys=set()、合成非空parent字符串、identity validate_dsl double、entry_feasibility=False时返回规范化结果，execution_key为47765fe0ac8bd5d83e19145ea0964f4d6444398507016b46133bd6b2f0091c01，independent_mechanism_increment仍false。

这说明该局部函数依赖调用方提供真实库存和父系绑定。语法成功不能证明真实prior为空、合成字符串是canonical parent、六字段已获正式接受或候选新颖。该合成对象未提交、未创建请求。

另实际只读核了固定供给源码397320214806c49cb86ce6758f7906faaadc6626的相关调用：新received分支合并round keys和observed_execution_keys，还检查行为重复与request.context父系相等；prior_keys=set()位于既有visible publication恢复分支，伴随for_admission=False、原请求/回执验证。它不是新研究的空库存来源。未读取真实库存、Registry或执行这些函数。

## Doubles和剩余证据边界

one_hour_minutes只支持1h并代替CCXT；FakeDataProvider只支持固定mark/pair；CandleType、列列表、异常类是边界替身；dict cache不是TLRU生命周期；normalizer验证器double关闭feasibility。它们足以观察指定纯函数分支，不能证明真实provider/candle列、缓存TTL、库依赖或framework事件顺序。

作者的缺行ffill、重复戳和同末行缓存修订反例与源码相符，保持其边界；本次没有重复运行。特别是“完整当前输入”本身不够，还须确保没有来自另一版历史的缓存。此包不证明实际缓存曾陈旧或其真实TTL行为。

原端三文件安装路径/原字节绑定由原责任链另办，本审查没有重复现场。在本报告证据时点，该物理安装映射未提供给本审查；不能把固定upstream或曾记录的安装版本称作新观测。即使三文件日后同hash，也只闭合实际文件映射，不自动覆盖加载依赖、缓存状态、provider发布、实际框架交易执行。

正式canonical parent、真实语义/行为prior库存、当前Source24/runtime/Root/Registry/资源/准入和经济执行仍是原consumer缺口。旧R2 live cap未读回的边界不变。financial HELD、historical fees UNKNOWN、SDK R7拒绝停止、001/002原状态保持。

## 产物和范围

github-readback.json包含18交付件、manifest及三原始upstream的完整身份；independent-observations.json保存两个新观察。没有原行情、请求正文、秘密、模型/Provider/Worker/SDK调用、安装、现场操作或生产写入。原六方法仅由既有测试加载器构造，未对任何数据执行。

源代码直接链接：
- https://github.com/freqtrade/freqtrade/blob/9f10e357a93c1dcf10c2a2b367659214d89c073e/freqtrade/strategy/strategy_helper.py
- https://github.com/freqtrade/freqtrade/blob/9f10e357a93c1dcf10c2a2b367659214d89c073e/freqtrade/strategy/informative_decorator.py
- https://github.com/freqtrade/freqtrade/blob/9f10e357a93c1dcf10c2a2b367659214d89c073e/freqtrade/exchange/exchange_utils_timeframe.py
- https://github.com/aba415319ming/quant-fabric/blob/397320214806c49cb86ce6758f7906faaadc6626/runtime/hub/research_development_supply.py
