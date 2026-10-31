# 流水线

<!-- topology:start -->
```mermaid
flowchart LR
  Mini["Mini：研究"]
  Hub["Hub：独立执行"]
  Hermes["Hermes：巡查与日报"]
  Main["唯一Main：集成"]
  Mini -->|HTTPS：签名包与结果| Hub
  Hub -->|游标分页反馈 / 持久处置后ACK| Mini
  Hub -->|机器原证| Hermes
  Main -. 固定发布与采用核验 .-> Mini
  Main -. 固定发布与采用核验 .-> Hub
```
<!-- topology:end -->

## 生产
| 工位键/展示名 | 负责者 | 输入 | 输出 | 完成标准 | 状态来源 |
|---|---|---|---|---|---|
| `candidate_generation` 数据与假说|Mini|行情/假说/已试|小批/父子任务|去重/续研/恢复|task/result;一楼1|
| `cost_verdict` 成本回测/验证裁决|Mini|候选/成本|回测/裁决|可追溯/淘汰回流|task/run|
| `package_signing` 策略封装|Mini|裁决/策略|签名包|合同/签名；钥本机|task/package|
| `hub_intake` 中枢验收|Hub/Main|包/公钥|receipt|验签/幂等|package/receipt;一楼2|
| `strategy_simulation` 执行与风控|Hub/Owner|收件/闸门|run/订单|风控/对账|run/order;一楼3;一楼5|
| `reconciliation_feedback` 对账与反馈|Hub/Mini|订单/行情|反馈/后继|独立运行/补交幂等|reconcile;一楼4|

## 管理
| 工位键/展示名 | 负责者 | 输入 | 输出 | 完成标准 | 状态来源 |
|---|---|---|---|---|---|
| `intake_feedback` 需求立项|Owner/程序|目标/反馈|原任务|原ID/授权|command/task|
| `gpt_claude_review` 独立审计|两Claude/Main|源/原证|审查/首断点|各守ROLES职责|task/review|
| `engineering_claim` 施工联调|Main|授权/基线|Core/安装|独写/实收/定版|task/change|
| `release_regression` 发布上线|Main/Git/CI|PR/源|发布/影响|CI/采用核验|PR/CI|
| `evidence_followup` 发布上线|Main/Hermes|发布/回执|后效|实收/采用|receipt|
| `knowledge_adoption` 知识沉淀|Main|原话/原证|01/02/03|回读/复用|command/01/02/03|
| `next_improvement` 知识沉淀|Main/程序|首阻/后效|假说/后继|可比成熟窗复核|task/后效|

<!-- views 生产 p1:数据与假说:candidate_generation,p2:成本回测:cost_verdict/backtest,p3:验证裁决:cost_verdict/verdict,p4:策略封装:package_signing,p5:中枢验收:hub_intake,p6:执行与风控:strategy_simulation,p7:对账与反馈:reconciliation_feedback -->
<!-- views 管理 m1:需求立项:intake_feedback,m2:施工联调:engineering_claim,m3:独立审计:gpt_claude_review,m4:发布上线:release_regression+evidence_followup,m5:知识沉淀:knowledge_adoption+next_improvement -->
<!-- edges p1>p2,p2>p3,p3>p4,p4>p5,p5>p6:中枢闸门,p6>p7,m1>m2,m2>m3,m3>m4,m4>m5,p3>p1:淘汰,p7>p1:反馈,p7>p6:独立运行 -->
<!-- bridges p*>m1:首断点,m4>p*:受影响复验 -->

## 命名对照
|展示名|机器键|误写/边界|
|---|---|---|
|研究工蜂一号|Mini/research-01|勿写研究工蜂·一号；二号|
|旧工蜂|Windows/local-01-qfthin|历史身份保留|
|Main|mac-mini/qfmain|云端仅切片|
