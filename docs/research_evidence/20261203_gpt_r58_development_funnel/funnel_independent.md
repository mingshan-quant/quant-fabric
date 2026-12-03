# R58 漏斗隔离独判（尚未读 Claude 指定帖/PR）

席位：GPT 云端漏斗施工子席；2026-12-03 19:13 JST；本文件先于代码施工。基线 main `25e028f08be389aaa9bd9f0a2354fb02833223fa`。已读本轮用户目标、当前 AGENTS/SOP/职责/GPT_REVIEW、下列原代码，以及 Main 19:00/19:03 原帖7374859473；没有读取 Claude7374668304或PR1065正文。用户已经转述其观点，不能称完全盲读。

## 判断与原件

1. 粗筛到细筛有可定位的设计性窄口：`tools/run_research_block.py` blob762d617559210e7b8fe41ec59256171a450a3054 的 `handoff_of` 只输出全局BY集合中每块best一题，`export_fine_book` 只接收当前handoff。`producer/macos_resident_host.py` blob1e34d8a28456ecb816f51fb59607e93ded5f53fc 的 `tick_fine` 又以同一handoff核验并按p取一题。因此只放宽上游生成/计数不能增加可消费细筛题。
2. Main7374859473原件报19:03细筛196、经济晋级0、唯一READY为旧基线；这是Main现场原帖，不是本席机器亲核。97%空闲的具体时间因果仍缺逐时队列原JSON，不能仅凭BY窄口宣布全因果已证。第二槽修复已合入但自然领取待验，不能计增产。
3. 最短施工是独立开发细筛候选选择器：各机制族从当前原receipt完整坐标按去偏排序取可用K，按原科学question身份去重，既有已投递/在跑不重领；K为一轮资源分配量，消费后继续，不能成为永久规则数或实盘数上限。保全全局BY作统计/经济证据，取消其作为DEV细筛唯一入口的作用。真实采用仍须Main把现有handoff/export/host三个消费点一致接线；本席不另造常驻或改Main在做文件。
4. 去偏评分必须如实：已有同族最大值置换null可形成每坐标保守尾概率并处理未完成draw上界；`tools/alpha_factory.py` blobf7b5282f2d44d3e37b25173dedea701d178d9f65 默认keep_null=False，所以历史receipt通常没有逐drawnull，不能把净收益排序命名DSR/已去偏。缺统计数据可启发式分配细筛且明示UNKNOWN，不另设DEV硬门；以后保留原本已算出的null摘要/样本无需重跑全粗筛。
5. 秒级中筛只作低成本诊断/排序：复用签名数据未来消费所需的目标差额语义，按合成后实际数量变化计换手费用，逐决策点应用真实LOT_SIZE/MIN_NOTIONAL与资金费事件，未执行小差额继续持原仓，净相抵不凑单。费用/过滤器/资金费覆盖缺失要回UNKNOWN或明确缺口，不能填0；不把中筛通过冒看前/递归/正式SDK通过，不新设样本笔数/留出等待。

## 推翻条件/最小验点

- 若Main实际消费者已从不依赖全局BY的完整坐标源持续领取，本席“该口阻断当前细筛供给”需缩到未采用/特定分支；需其队列源、已投递question、实际调用版本。
- 若原receipt只记录best、不含完整rows，本席每族TopK不能只读旧receipt完成，须新生成差额或保留缺口；现代码commit实际存output.rows，故可直接验证。
- 若独立回放出现同一科学题重复送出、变化窗口/费用被误当同题、未来资金费入特征、同仓持有被每轮重复收全换手费、无法成交仍享其持仓收益，则本候选必改。
- 若中筛与原SDK在适用范围同输入费用/数量/资金费不符，保留诊断而不用于自动拒绝候选；先接可用DEV选择而不等待全中筛。
- 验收分开：云代码反例与速度实测；Main真实新question→细筛READY→RUNNING→DECIDED；DEV资格→签包/实际净目标/真实费用另证。

同域检查：本轮读取open PR元数据/正文（排除PR1065）；已有Main1064为Hub修订，1063已不在open。尚须根席对#233最新认领核并发；拟只新增`core/producer/development_funnel.py`及独立测试，不碰run_research_block/macos_resident_host/generated_history_supply写域。

隔离范围补记：写本文件前收到同团队r58_rules_review子席主动提醒“DSR需要同窗全试验统计，缺则UNKNOWN且不新增DEV门”。本席没有读Claude指定原帖，但上下文不是完全隔离；上述BY调用链、完整rows及keep_null=False均由本席直接读原代码所得。
