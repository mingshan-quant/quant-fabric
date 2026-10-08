# 原治理 Fresh 有界只读阶段回证

**采样 2026-10-08T03:45:23Z，北京时间11:45:23。** 一次原SSH bounded collector；仅两原票、已知Root/Registry/资源引用、现役manifest和指定新工程原件。无新票、SDK/model/provider、Worker、生产写、签署、大库复制或全库复验。结论是准入缺项，不是盈利接受。

## 决定性 Fresh 结果

| 对象 | 当前实测 | 与原回证相比 |
| --- | --- | --- |
| `t_0feef415` | BLOCKED、assignee/claim/run/PID/session空；真实run0；2个created/blocked事件；comment0；同key唯一 | **全记录及body未变，无领取/处理/更晚资源回复** |
| `t_9174d027` | BLOCKED、未分配、run0、event2、comment0；target仍33db5427...、readiness仍累计cap/charged-output未资格 | **全记录及材料body未变**，不是本批FT审阅claim |
| t0输入 | **14/14固定Hub原件bytes/SHA全匹配**；Main input-completion回证22:56:48Z | **原5个源缺件已关闭**，不再要求重交这5件 |
| 当前Root | V9 / V9-R1-20260824，pointer/root hash同原绑定且正文校验一致 | 未变；不与Worker release号混同 |
| 当前Worker | 1.1.23.147，package8e66b4dc...、source4ac929a9...、manifestd0a4c8ef... | 不是原scope144；工程维护增量独立保留 |
| 148 | 本机build记录`BUILT_NOT_QUALIFIED_NOT_PUBLISHED`；提供的Hub publication路径缺失，fresh现役为147 | 仅工程候选，**不推定发布/Windows资格/经济grant** |
| FT正式接受 | 当前原Registry投影03:40:08Z，本ftdir无canonical_accepted=true | 未见更晚Hermes正式接受/Registry消费 |

t0 body SHA **d1f3e4b201d09fb632be52ec95289364fe914a30bb7361ea228e39dbd669c150**。
t917 body SHA **7bec8a2c70dddd47fbffa9a16accc8212cce8d7b1be6a37c9081be856df27e7d**，全字段digest仍 **f37af91a0416c37a9041899d133a68cc41b2f4d19c56521ca898e52842d1aebb**。
Root SHA **30efd540f32e875a5d90010aa980506df19d6eaec034846104c5545db9bd2619**，pointer SHA **ba8287dca5d3f4484cd346f03f601cad05e0884a5e67f1c63957eb6213c94f8d**。

“无领取/处理”只指本卡可核assignee/claim/run/result/comment/event事实；不声称没人手工看过。输入齐全仍不是模型/费用grant。接收期限尚未到，但caps0/BLOCKED不能派审。

## 已知上级资源有没有更晚可用事实

本轮**在原已知引用中没有**。没有穷尽所有项目资源，不能泛化为Hermes或项目没有任何合法上级资源。

- Registry仍指原successor12 policy，SHA `cd29b64e...`：enabled=true但期限 **2026-10-07T13:49:29Z已过**；2提案/1经济执行、model300秒/task1800秒、并发1、2400Worker秒名义保留、Worker132身份绑定。enabled/理论未满不构成当前可支用余额。
- 原r48 parent SHA `e1f03c8f...`仍 **2026-09-26T20:41:29.012197Z到期**，no_refill/no_refund。14400是父总帽、2400是子policy保留上界；不把旧差额当新余额。
- settlement receiver SHA `105823b7...`仍enabled=false、期限 **2026-10-02T07:27:28.466267Z过期**；resource revision SHA `ffe152ce...`未见新epoch/期限。
- 原SDK candidate财务ABI的两精确command types `engineering_resource_inventory_v1` / `engineering_funding_allocation_v1`，当前原kernel matching count仍 **0**；Registry匹配财务对象0。仅此ABI/引用范围，不证明其它上级不存在。
- 原两个SDK probe费用 **UNKNOWN**、财务 **HELD** 继续作为历史未结算事实留证；本次未重读其大body、重启或调用模型，也未见可用作新费用结算/新grant的更晚回证。
- 原Source24特定3CNY到期票，不挪给本批、不给它续期限。健康维护的持续Owner授权仍有效，不因这些专用票到期一并停工。

## 谁会消费原票

通知job11:35:37 last_status=ok、no_agent=true；continuity job11:32:14 last_status=ok，monitor空bytes hash仍e3b0c442...、last_changed仍09/26。它们的既有目的已在原NEXT_RECEIVER窄核：前者Registry通知，后者旧委托终态，不是t0的自动审阅消费者。**last_status=ok不等于实际model启动或读过新ticket。**

当前首阻塞从“源材料缺件”变为：**输入已齐，但原Hermes实际consumer_task/run/session与本scope的有效资源绑定仍未证；卡本身仍0cap/BLOCKED。** Main原资料/维护职责可以继续零新增provider动作交接输入已齐事实；不能把Main输出改称Hermes签署、改hardcoded reviewed_by或自动unblock。

## 机器绑定与适用独验缺项

### FT2026.9正式Windows版本化采用

不是所有实现从零缺失：当前147已带原runtime-binding/Core maintenance代码。core-maintenance-003原件有claim/generation、package/source/manifest身份和READY hash、old-source预探及实际上传ACK。**但是** result仍 `UNKNOWN_EXECUTION`、execution_checks_passed=false、comparison_compatible=false、runtime_qualified=false、financial_gate_passed=false。传输确认true不能将它升级为成功/接受；冻结文件中旧gap不改写，也不因保留“uploader not yet supplied”字面就否定后来已存的上传ACK。

正式采用尚需以下**适用证据/消费者绑定**，不要求重做未变历史：

1. 148整件R4 closure的精确source/package/manifest/descriptor及实际Main路由/outer/child Windows边界独审，原publisher/安装身份与后续真实维护结果闭合。当前候选不借R1/R2不同hash接受；Main-route source-only19 tests只适用其原源，不代整Core/Windows/148资格。原报告“Owner确认6cfa hash”已撤回，仅Main/Hypatia提供并独立校验bytes，不作为授权来源。
2. 若沿原独立受权工程维护继续fixed-synthetic资格，需新本次claim/generation/current authenticated release、两侧真实venv/source/dependency origins与各pin、原workspace/READY/volume/recovery根、原派发/outer/tree/pipe/final return/transfer绑定，实际限定Windows运行终态及**全部六组、每组六字段equality literally True**。不重跑旧失败001/002/003；本轮也未运行待004。
3. 对真正的2026.9正式切换，原治理须判断哪个**原安装结果/READY/source+venv/workspace/recovery binding**可被正式消费者采用，并处理旧held install001身份/结果边界。工程准备里已有READY值不等于完全没有安装事实，也不等于held原结果已经被接受；不可伪复原receipt或为此重装猜测。
4. 当前Root下适用于**准确新scope**的真实原Hermes决定/适用P0P1P2/criteria（按合同要求）、正式签署与原Registry消费，以及受控的versioned profile/切换及恢复消费者。t0正文仍API R4-r2 + Worker144，**不自动覆盖147/148或更晚资源/研究身份**；由Main沿原版本接续办理，本核验不建新票、不改旧body。

工程维护及软件版本化准备可以在持续权限内推进，不把将来自己signature前置为构造/独审障碍；正式切换/研究采用则不能由这些准备或技术GO代证。

### 成本后新研究

除运行/安装链，还缺或尚未证以下研究消费者条件：

1. **显式新版本成本/执行合同与成对Worker/Hub消费者**。当前147认证manifest仍是legacy `qf_native_execution_contract.py` SHA765ea4a...、cashflow SHA bd4d0960...；live能力仍cashflow_v1 / native-conformance108。未见正式research路径的cashflow-v2/native-v3认证安装/声明/成对capture/recompute/recovery消费。不能把同包工程Core私有路径当泛研究ABI。148现build变化只说明Core工程closure替换，不证明已部署这些研究消费者。
2. 同一实际安装/任务的audit：version/source_commit/project-bot/trade-model/exchange/backtesting hashes与任务/claim/generation、原native archive/metadata/embedded strategy、command window、summary及无损重算。**八组必要checks全部MATCH、cashflow VALID+complete+valid及hash/recompute一致**；cash.valid、手续费label、COMPLETE字符串、工程minified回放各自不能替代这些绑定。
3. 原Hermes基于真实适用上级资源给**新的exclusive finite decision/resource**：resource_id、scope/worker绑定、币种/金额或非付费compute数值、期限、已耗/预留/当前可用、真实接受/登记/原consumer可消费。旧successor12/parent/003/148工程维护ticket均不能代它。
4. 当前数据/机制/novelty/expected information value、预定fee/slippage/funding/stress/运营费用、样本暴露、research-only/no-live与实际派发/evidence/结果消费边界。工程fixed synthetic和新版本数都不是独立经济机制或成本后利润证据。费用UNKNOWN不置0，环境dependency/perf差异不归因FT单因。

Windows纯技术采用与新研究成本准入分开；研究消费者缺项不泛化为健康维护权限不存在，也不凭已获维护权限补造经济grant。

## 最小实际接续对象

**仍是已存在 t_0feef415，而不是另建任务。** Main可把 `ALL14_FIXED_INPUTS_PRESENT_NOT_REVIEW_OR_GRANT` 的原回证及本fresh hash结果交给原职责；原Hub/Hermes必须提供真实可消费的consumer_task/run/session引用和上级资源/权限scope匹配，或在原责任链明确退回具体缺件。未证这个binding，继续BLOCKED，不派审、不改cap/assignee。

该对象实际已有数值：新增付费 **CNY0.00**、新model/provider/Worker/engine/dispatch/auto-retry/signature/Registry/Root/旧票变更均 **0**；receiving-only期限 **2026-10-09T04:00Z**。原task max_runtime_seconds=300是原护栏，不是可支用模型额度。新付费审阅的可靠金额、当前上级剩余量、该金额对应expiry **UNKNOWN/未提供**，本轮不建议猜测Owner费用或续旧3元票。

新研究最小办理**对象**由原Hermes给新finite资源决定、Main给准确已接受运行/成本消费者及数据scope；**本轮没有实际新额度数值/期限可宣布**。先前1次/1800秒/0模型是未发的compute草案，不是本fresh发现的资源；若原有效上级能覆盖，则按其委派规则办理，不能每个普通子步骤笼统再授权。真正新支出只在可靠费用/库存/用途核定后一次给Owner完整特定决定。

## 工件与边界

`fresh.json`为完整定点投影（无票body全文）；`transport.json`绑定SSH程序与stdout原bytes；`delta.json`机械对照原票全记录/哈希并记新14/14条件。所引用147/148/003是指定本机原件及当前Hub身份，不重新见证或改判旧测试；本机原件hash在delta中。

只此一次fresh现场核验，之后只做本地结构/哈希检查。未运行SDK/付费模型、真实引擎或Worker，不写生产DB、caps、Root、票或签署。保存仅原ftdir下本机 `governance-fresh-20261008-r1`；Main与原Hermes接后继，不自称其actual办理已发生。
