# 工位

7生产5管理

## 生产
| 工位键/展示名 | 负责者 | 输入 | 输出 | 完成标准 | 状态来源 |
|---|---|---|---|---|---|
| `candidate_generation` 数据与假说 | Mini | 行情/假说/已试集 | 冻结小批/父子任务 | 去重/耗尽/触发/恢复 | task/result；一楼1 |
| `cost_verdict` 成本回测/验证裁决 | Mini | 候选/成本 | 回测/KEEP/REJECT | 成本追溯/淘汰回候选 | task/run/裁决 |
| `package_signing` 策略封装 | Mini签名器 | 裁决/策略 | 包/hash | 合同验签/钥本机 | task/package |
| `hub_intake` 中枢验收 | Hub | 包/公钥 | VERIFIED/receipt | 验签幂等/单消费 | package/receipt；一楼2 |
| `strategy_simulation` 执行与风控 | Hub | VERIFIED/闸门 | run/订单 | 订单对账 | receipt/run/order；一楼3；一楼5 |
| `reconciliation_feedback` 对账与反馈 | Hub/Mini | 订单/独立行情 | 对账后继 | 停传60分钟/幂等 | run/order/reconcile；一楼4 |

## 管理
| 工位键/展示名 | 负责者 | 输入 | 输出 | 完成标准 | 状态来源 |
|---|---|---|---|---|---|
| `intake_feedback` 需求立项 | Owner/程序 | 目标/反馈 | 原任务 | 原ID/授权 | command/task |
| `gpt_claude_review` 独立审计 | GPT/Claude | 逐站证据 | 独审/首断点 | 独立审执行结果 | task/review |
| `engineering_claim` 施工联调 | Main | 授权/基线 | Core/安装 | 写面/实收/定版 | task/change |
| `release_regression` 发布上线 | Main/CI | PR/commit | 发布/影响站 | CI/影响站/采用 | PR/CI/deploy |
| `evidence_followup` 发布上线 | Main | 发布/回执 | 采用/后效 | 实收/采用 | task/receipt |
| `knowledge_adoption` 知识沉淀 | Main | 原话/回证 | 01/02/03 | 回读/新任务复用才03 | command/01/02/03 |
| `next_improvement` 知识沉淀 | GPT | 首断点/后效 | 假说/后继 | 两可比成熟窗复核 | task/后效 |

<!-- views 生产 p1:数据与假说:candidate_generation,p2:成本回测:cost_verdict/backtest,p3:验证裁决:cost_verdict/verdict,p4:策略封装:package_signing,p5:中枢验收:hub_intake,p6:执行与风控:strategy_simulation,p7:对账与反馈:reconciliation_feedback -->
<!-- views 管理 m1:需求立项:intake_feedback,m2:施工联调:engineering_claim,m3:独立审计:gpt_claude_review,m4:发布上线:release_regression+evidence_followup,m5:知识沉淀:knowledge_adoption+next_improvement -->
<!-- edges p1>p2,p2>p3,p3>p4,p4>p5,p5>p6:中枢闸门,p6>p7,m1>m2,m2>m3,m3>m4,m4>m5,p3>p1:淘汰,p7>p1:反馈,p7>p6:独立运行 -->
<!-- bridges p*>m1:首断点,m4>p*:受影响复验 -->

<!-- topology mini>hub:签名HTTPS上行,mini>hub:签名GET游标反馈,mini>hub:持久处置后ACK,hub>hermes:机器源,hermes>owner:原任务日报,main~mini:工程,main~hub:工程 -->

## 命名对照

|展示名|机器键|误写/边界|
|---|---|---|
|研究工蜂一号|切换后Mini/research-01|勿写工蜂·一号/二号|
|旧工蜂|Windows/local-01-qfthin|历史署名|
|Main|mac-mini/qfmain|云仅切片|
