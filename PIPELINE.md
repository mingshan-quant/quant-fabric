# 两线工位

唯一定义；机读由本表派生，携commit及SHA256。状态只读status_v1投影的source_at/as_of；刷新不刷新证据。Markdown不执行任务。

## 生产
| 工位 | 负责者 | 输入 | 输出 | 完成标准 | 状态来源 |
|---|---|---|---|---|---|
| `candidate_generation` 候选生成 | 工蜂/Freqtrade | 冻结行情/输入 | 三族网格候选 | 去重并自动后继 | task/research_result；一楼1 |
| `cost_verdict` 成本经济裁决 | 工蜂/Freqtrade | 候选/冻结成本 | 回测/KEEP或REJECT | 成本可追溯 | task/run/裁决 |
| `package_signing` 打包签名 | CodeBuddy | 裁决/策略 | 签名包/hash | 合同与签名通过 | task/package |
| `hub_intake` 中枢收包验签 | Hub程序/Main | 包/登记公钥 | VERIFIED/receipt | 同包同receipt | package/receipt；一楼2 |
| `strategy_simulation` 加载模拟资格 | Hub程序/Owner | VERIFIED/strategy_class | run/模拟订单/资格 | 实际加载及两次开平仓；真钱自控 | package/receipt/run/order；一楼3；一楼5 |
| `reconciliation_feedback` 对账回流 | Hub程序/工蜂 | 订单/独立行情 | 对账/成绩/后继候选 | 停上传60分钟仍运行，恢复不重复 | run/order/reconcile；一楼4 |

TEST止于模拟；REJECT是有效经济裁决，非技术故障。VERIFIED不代盈利或实盘资格；真钱仅Owner自控系统执行。一楼原五项逐项0/1：自主续研、首包、加载模拟、独立运行、真钱回执；旧门只在archive。

## 管理
| 工位 | 负责者 | 输入 | 输出 | 完成标准 | 状态来源 |
|---|---|---|---|---|---|
| `intake_feedback` 目标异常反馈 | Owner/机器 | 目标/异常/研究反馈 | 原任务与来源 | 原ID可追溯 | command/task |
| `gpt_claude_review` 归并独审 | GPT/Claude·独立审计 | 原任务/逐站状态 | 一次独审/首断点 | 每轮逐站读状态并指出首断点 | task/review |
| `engineering_claim` 领取施工 | Mac Codex/Cloud/CodeBuddy | 原授权/claim | 有效开始与施工 | 不越写面/lease | task/engineering_change |
| `release_regression` 发布回归 | Main/Git/CI | PR/固定commit | 发布/现场回归 | CI与现场分别验 | PR/CI/deploy/receipt |
| `evidence_followup` 回证后效 | Main/Hermes | 回执/新任务 | 效果/下一动作 | 新任务实测 | task/receipt |
| `knowledge_adoption` 留源当前采用 | Main/Drive | 原话/审议/回证 | 01源/02当前/03采用 | 回读；复验后才03 | command/01/02/03 |
| `next_improvement` 下一改进 | GPT/执行者 | 首断点/积压 | 单一假说/原后继 | 两可比成熟窗复核 | task/后效 |

Owner粘贴仅当前交接；无自动交接写缺口，不冒已派发。施工仅有效开始，提交只算工程变化。绿=新鲜符合预期，黄=待核/陈旧/阻塞，红=已证未恢复，灰=明确停用/封存。正常等待不报红；技术率与经济晋级分列，缺数UNKNOWN。投影失败只影响观测，不阻研究、收包、退出或对账。
