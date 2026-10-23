# 两线工位

唯一定义；键后五栏。13机器记录不变，7生产/5管理见view。图为设计，运行取回执。新提交/PR用[工位:中文名]，旧[站点:…]仅读。

## 生产
| 工位键/展示名 | 负责者 | 输入 | 输出 | 完成标准 | 状态来源 |
|---|---|---|---|---|---|
| `candidate_generation` 数据与假说 | 工蜂/Freqtrade | 冻结行情/假说 | 候选 | 去重/自动后继 | task/research_result；一楼1 |
| `cost_verdict` 成本回测/验证裁决 | 工蜂/评价器 | 候选/成本 | 回测/KEEP/REJECT | 成本追溯/淘汰回候选 | task/run/裁决 |
| `package_signing` 策略封装 | CodeBuddy | 裁决/策略 | 签名包/hash | 合同/签名通过 | task/package |
| `hub_intake` 中枢验收 | Hub/Main | 包/公钥 | VERIFIED/receipt | 验签/幂等/只消费一次 | package/receipt；一楼2 |
| `strategy_simulation` 执行与风控 | Hub/Owner | VERIFIED/策略 | run/订单 | 实际加载/两轮开平仓 | receipt/run/order；一楼3；一楼5 |
| `reconciliation_feedback` 对账与反馈 | Hub/工蜂 | 订单/独立行情 | 对账/后继 | 停上传60分钟仍运行/恢复不重复 | run/order/reconcile；一楼4 |

## 管理
| 工位键/展示名 | 负责者 | 输入 | 输出 | 完成标准 | 状态来源 |
|---|---|---|---|---|---|
| `intake_feedback` 需求立项 | Owner/程序 | 目标/反馈 | 原任务 | 授权/原ID可追溯 | command/task |
| `gpt_claude_review` 独立审计 | GPT/Claude | 逐站证据 | 独审/首断点 | 独立审执行结果 | task/review |
| `engineering_claim` 施工联调 | Main/Cloud/B | claim/授权 | 有效开始/施工 | 写面/lease有效 | task/change |
| `release_regression` 发布上线 | Main/Git/CI | PR/commit | 发布/回归 | CI/现场分验 | PR/CI/deploy |
| `evidence_followup` 发布上线 | Main/Hermes | 发布/回执 | 采用/后效 | 真实消费者采用 | task/receipt |
| `knowledge_adoption` 知识沉淀 | Main/Drive | 原话/回证 | 01/02/03 | 回读/新任务复用才03 | command/01/02/03 |
| `next_improvement` 知识沉淀 | GPT/执行者 | 首断点/后效 | 假说/后继 | 两可比成熟窗复核 | task/后效 |

<!-- views 生产 p1:数据与假说:candidate_generation,p2:成本回测:cost_verdict/backtest,p3:验证裁决:cost_verdict/verdict,p4:策略封装:package_signing,p5:中枢验收:hub_intake,p6:执行与风控:strategy_simulation,p7:对账与反馈:reconciliation_feedback -->
<!-- views 管理 m1:需求立项:intake_feedback,m2:施工联调:engineering_claim,m3:独立审计:gpt_claude_review,m4:发布上线:release_regression+evidence_followup,m5:知识沉淀:knowledge_adoption+next_improvement -->
<!-- edges p1>p2,p2>p3,p3>p4,p4>p5,p5>p6,p6>p7,m1>m2,m2>m3,m3>m4,m4>m5,p3>p1:淘汰,p7>p1:反馈,p7>p6:独立运行 -->

TEST止于模拟，VERIFIED非盈利/真钱资格；真钱仅Owner自控。独立运行保研究/214心跳；反馈须被工蜂采用，Hub不派研究。观测不阻业务。
