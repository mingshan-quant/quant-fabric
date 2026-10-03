# 日报证据接口 r2：独验反例窄修

同一原 Cloud 工程任务、原 codex/source24-loader-offline-20261003 分支，仅新增 evidence/report-evidence-r2-20261004。r1 的 16 文件582026B及3元数据、Source24旧包/原件/拒绝记录均保留原字节。r1/r2皆离线候选；无生产采用/自然投递/15s性能通过。

## 已复现的七个 r1 反例

reproduce_r1.py：旧缺 owner_evidence 与新 facts=[] 摘要不同；两个事实重排摘要不同。reproduce_r1_sources.py：首条历史遮本窗待办；UNPAID80账单显示实付；原SERVICE_A_ONLY被索引ALL_MISSION扩大；87 SCORE当知识字段覆盖；账单0而api_calls125被称业务未发生。两组原始 exit1/2+5失败保留在 evidence/；全部输入明确synthetic且非签署/真实支出。

## 三个函数的改动

operating_report.closed_fact_identity：仅有非空、合资格历史/本窗原件事实时才增加 owner 摘要字段。事实投影为 id/category/原件scope/event_at/status/value/非空unit，并按 canonical JSON 排序；不让索引顺序、读取诊断、源封装或到达元数据变化单独触发事实更正。原件引用、选择器和known_at仍完整保存在报告JSON中。不抹seal，不改旧JSON。真实增改、从报告中撤回事实仍改变摘要；撤回合资格事实不自动等同真实业务撤销。未知/封口后事实不进入历史业务摘要；晚到且已知的本窗事实可进入适用修订。

reporting_evidence.summary_lines：已知事实优先，其内依次本窗→封口后→历史；同层最新事实时点优先、原件id破同分。显示完整总数、时窗各桶、状态未知数、首屏展示1条及其余N-1条见JSON；状态未知数是覆盖维度，可与时窗桶重叠。选择不依索引顺序，也不推断Owner决定已经完成。费用准确称账单金额（CNY、付款未验证），不称实付；估算仍UNKNOWN，零账单不代零调用。

reporting_evidence.read_sources：在 /1 索引合同允许增加 fields.scope 选择器。缺原件scope选择器或原件scope与索引不符，单条FIELD_NOT_CONNECTED；index_scope原样留证，报告scope来自原件字段。旧 /1 索引仍能解析但缺scope时不能报告业务事实，需原发布者提供真实scope联结，不由Cloud替原件构造范围。knowledge_coverage仅接受原件 {known:int,expected:int} 且0<=known<=expected、原件unit=FIELDS；任意scalar/SCORE不代字段覆盖。零/false“有界未发生”仅适用adoption/formal_acceptance/owner_action且原件coverage_complete=true、scope匹配。actual_api_cost零只报告零账单。原身份/pin/时钟/预算/JSON/路径守卫保留，不造新签署。

原 scan/orphan、canonical/七维指标、投递/锁/队列/接受守卫函数保持r1 AST；reporting_snapshot.py及reporting_dimensions.py字节不变。claim/reuse/后效等未联结仍是缺口，新观察层不覆盖旧canonical UNKNOWN。fixtures保存精确r1纯函数/报告辅助模块和Git来源/AST pins，只为可重复负例，不是已安装生产身份。

## 验证和采用边界

PYTHONDONTWRITEBYTECODE=1 python -m unittest -v test_r2：20项新限定测试PASS。包括真实generate/本地锁/指针/更正请求校验，但collector/project/render被明确替换，所有报告和更正请求仅在TemporaryDirectory，退出自动清理；不发QQ、邮件、网络、paid/model/Worker，不触及Hub/控制队列。实测r1空/重排创建revision2 MATERIAL_FACT_CORRECTION，r2返回旧revision1；真实增改移除仍产生revision2，绑定校验通过，seal/旧revision字节不变。未重跑旧18套件或Source24/性能套件。

不能将r2新hash静默用于曾按r1非空owner算法绑定的未完成更正请求/receipt；如实际发现这种工件，保留其旧hash并由原publisher/适用独审办理具体版本迁移，不改旧请求去迎合新算法。当前没有这种实际生产工件证据，r1未部署；本候选不新增旧记录兼容豁免。旧缺owner字段与新空owner摘要则精确兼容。原Hub实际历史renderer/原投递绑定未测试。

仍需原发布者提供 04_reports/operating_daily/qf-daily-20261004-bj0600/seal.json、current.json及其真实revision json/md、delivery.json，三份现场已安装脚本原字节/SHA和完整source_identity（9458981cdac42b98只是16字符前缀）。新索引必须由原发布者绑定真实identity/scope/value/单位/事实与到达时点；原Hermes适用独审后由原publisher采用。未来自身receipt不是构造本候选的前置；本包不自签、不改Root/Registry。Mac A不重开；B完整治理循环仍NOT_VERIFIED。

GitHub custody不是Hub接受。Dot独占既有托管队列，本次仅定义/提交/读回，不入队、merge、deploy或放request002。历史冷扫描16.557s/15s失败未改判，未运行性能或声称28倍。
