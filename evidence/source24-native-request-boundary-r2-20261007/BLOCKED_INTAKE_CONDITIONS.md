本增量只补原d3c367/464e2a包的来源与接收合同解释，保留原18件和测试结果，不新开工程任务、不重跑旧测试、不建立付费guard/Controller/新board。

feasibility原件固定于 aba415319ming/quant-fabric `d2c32a38ead77a7671b15984ce6178fd3017841a:runtime/hub/research_proposal_feasibility.py`，8292B，完整SHA256 `615c6256415870839f35a421892de85b32b6bbb0362b4e8a1f72a29b0f471c0f`，blob `4b38b13755f5ffc6c291aee673c9203510696d13`。该原件为额外离线确定性消费者，不在Source24替换列表，不改变24源/三允许替换合同。本轮精确远端文件、本地Git对象和工作字节均一致；无新增原正文导出。来源JSON见feasibility-source-binding.json。

研究机制措辞纠正：实际代码要求lag1价格收益方向与基差向零收敛一致，是方向确认，不要求价格刚发生反转。旧问题中的price reversal不是额外代码条件，不据其宣称反转机制。原5long/0short与startup240→正式0的已核结果保持；不重生成合同/renderer/切片，也不改历史18件来迁就文字。

原生blocked入口可由原角色安全登记一个待治理请求，但以下条件须在现场同时成立，不能从静态源码或Owner费用批准推定已满足。

1. 使用现役原Hermes入口、当前原角色、原有board和已存在schema，不新建board。先核实际安装kanban CLI/db/graph/parser身份、真实home/board路径及现有db/schema，再由有原写权的board责任方执行。原`kanban_db_connect.connect(db_path=None, *, board=None)`没有通用readonly参数：普通路径能mkdir、初始化/backfill schema及启用WAL；仅原delegate-descendant fence分支按原规则使用mode=ro。不冒充descendant/不改fence来取得只读，也不把connect/show当零写操作。若现役schema/迁移/WAL副作用未获准并验证，暂停该CLI操作；复用原有合格读取面，不能临时复制活DB或使用immutable伪快照。

2. 原受影响单写者覆盖预检→create→回读的整个区间，排除dispatch/operator/其他写入竞争。先检查**全部同key记录，包括archived**及其完整body/targethash、status、claim_lock/current_run_id、run历史和worker PID。原create key lookup位于写事务之前，且命中不比较body、忽略archived，不是并发去重或same-scope证明。

3. 同key为零才允许在既有写权和锁下做一次原`create --initial-status blocked`，正文必须逐字匹配本R2 native-task-body.r2.md SHA256 `7bec8a2c70dddd47fbffa9a16accc8212cce8d7b1be6a37c9081be856df27e7d`，内含本R2 request及target-manifest.unsigned.r2 SHA256 `33db54277c81b9443e89a298f97ff1a58b2f4562b06c4dfba9dff412f70b3e92`。不修改原key/body、归档旧记录或换key绕行。仅有一件现役完全匹配且始终无run/PID/claim的BLOCKED记录，可报告EXISTING_EXACT_HELD_REQUEST，不再create，不报新领取。任何archived、重复、不同body/target、未知历史、非BLOCKED、已有run/claim/PID记录均停该动作，交原责任方处置。

4. 回读须保全实际ID、全部原字段/body、target绑定、blocked事件、run历史和PID，确认BLOCKED、无当前claim、无native run/worker。ID或exit0不足以证明本scope受理；也不能从该card推断其他历史请求没出站。UNKNOWN create终态只回读同key/原ID与事件，不盲重发。后续show也需上述connect副作用资格；不声称本Cloud已执行登记、领取或原Hermes消费者已收到。

5. `max-retries=1`仅连续失败breaker阈值，不是Owner累计physical wire=1。infrastructure failure可能不递增，部分动作会清连续计数；不得将其用于费用授权。blocked的sticky事件可阻止自动recompute_ready，但任何后续unblock/promote/assign/claim/dispatch仍须独立、适用、原有权办理且经过验证的单次累计费用/物理请求合同。默认chat/goal/恢复/辅助summary都不在本接收动作内，不自动调用模型。

6. 原Owner本次最多3CNY、实际wire1、零retry、2026-10-07T04:00:00Z截止继续保持。金额已批准，不代全局累计消费、剩余库存、原Hermes签署或目标运行资格；原952ae guard进程内sent不单独证明全局单次，旧两探针/旧研究票不复用。新目标future signature不是构造或登记请求的前置；实际后继启动所需原适用资格必须真实办理。未验证阶段维持HELD，不自行造grant，不新增付费guard审阅，不延长截止。停止等待不代远端计费停止，UNKNOWN已耗不退款。

可交现场固定输入：原d3c367cf114745f98e0dd8cde722622d14e884b6/evidence/source24-native-request-r1-20261007的native-task-body.md、governance-request.json、target-manifest.unsigned.json；本补件只绑定source locator与上述原消费条件。原Dot协调、Mac现场集成与实际Hermes治理/结果消费者沿原分工办理。Cloud本轮仍无Hub原生提交工具，无生产/queue/Registry写、Provider/Worker、签署、001/002、合并或部署。

本批同时纠正六件已证404引用，全部改用经本地Git对象和本次远端字节核实的d2c32a38/runtime/hub原路径。24-source bytes/scope/candidate完全不变。新manifest及正文是首次登记前的locator修订，不静默修改已登记body。原key不变；若原协调发现任何旧key记录、archived或UNKNOWN，就停create，走原有版本处理，不能用新key绕过。R2输入明确为本补件的native-task-body.r2.md/governance-request.r2.json/target-manifest.unsigned.r2.json/native-entry-contract.r2.json；原费用源及其他历史成员仍按固定d3c367引用。旧18件、404报告及原接收边界均保留。
