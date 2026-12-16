# 重塑验收

| 项目 | 状态 | 复核命令与证据 |
|---|---|---|
| 0 · 冻结写入与盘点 | PASS | `gh pr view 1414 -R quant-fabric-labs/quant-fabric --json mergedAt,mergeCommit,mergedBy` · [合入记录](https://github.com/quant-fabric-labs/quant-fabric/pull/1414) · [基线](https://github.com/quant-fabric-labs/quant-fabric/actions/runs/49724648256) · [矩阵](https://github.com/quant-fabric-labs/quant-fabric/actions/runs/49724648344) · 本机累计验收通过，2026-12-16 15:06 JST |
| A · 必检拒合 | PASS | [测试 PR](https://github.com/quant-fabric-labs/quant-fabric/pull/1417) · [layout](https://github.com/quant-fabric-labs/quant-fabric/actions/runs/49743148244/job/153236359411) · qf-main[bot] 以当前头调用合入接口，GitHub 返回 HTTP 405，主线保持 c85c5e2ec05b。规则评估 5860980180 记录 3 项必检均失败。关闭 #1417 以保留拒合证据，故意违规的验收样本不进入主线。 |
| A · 绿色合入 | PASS | [#1415](https://github.com/quant-fabric-labs/quant-fabric/pull/1415) 发布三项检查，[合后 15 项](https://github.com/quant-fabric-labs/quant-fabric/actions/runs/49736827875) 无新增失败。[#1416](https://github.com/quant-fabric-labs/quant-fabric/pull/1416) 更新手册和读者，[PR 15 项](https://github.com/quant-fabric-labs/quant-fabric/actions/runs/49739239914) 通过，规则评估 5861036318 的三项必检通过。下一批交付分工与入口。 |
| A · 三席身份 | PASS | [#1418](https://github.com/quant-fabric-labs/quant-fabric/pull/1418) 同一草稿核验 [Main](https://github.com/quant-fabric-labs/quant-fabric/pull/1418#issuecomment-7763145468)、[Claude Code](https://github.com/quant-fabric-labs/quant-fabric/pull/1418#issuecomment-7763161992)、[Codex](https://github.com/quant-fabric-labs/quant-fabric/pull/1418#issuecomment-7763163646) 的独立作者与单仓范围。验收完成，关闭草稿，样本不合入。 |
| A · 入口复验 | 部分通过 | #1416 [合后 15 项通过](https://github.com/quant-fabric-labs/quant-fabric/actions/runs/49746083202)。三席读回的在用入口未命中旧目标。Main 三个签名入口在 7,208 秒后均通过非交互复验。其余席位的全时段确认次数 UNKNOWN。 |
| A · 分工与验收入口 | 已合入 | [#1419](https://github.com/quant-fabric-labs/quant-fabric/pull/1419) · [主线 9bfd9d13edba](https://github.com/quant-fabric-labs/quant-fabric/commit/9bfd9d13edba7bc238c4654db909a8f11801b164) · [基线](https://github.com/quant-fabric-labs/quant-fabric/actions/runs/49747255754) · [矩阵](https://github.com/quant-fabric-labs/quant-fabric/actions/runs/49747255764) · [合后复验](https://github.com/quant-fabric-labs/quant-fabric/actions/runs/49752448532)。下一批先验证 B 离线评分，不接执行器。 |
| A · 分工生效 | 已核 | [#1419 合后矩阵](https://github.com/quant-fabric-labs/quant-fabric/actions/runs/49752448532) 的 15 个作业通过。8 份结果包同树，4 个变体无新增失败。 |
| B · 离线评分 v1 | 已合入 | [#1420](https://github.com/quant-fabric-labs/quant-fabric/pull/1420) · [主线 637350c91470](https://github.com/quant-fabric-labs/quant-fabric/commit/637350c91470c7dc862dd7bbc90e6574faeacc95) · [基线](https://github.com/quant-fabric-labs/quant-fabric/actions/runs/49753088530) · [矩阵](https://github.com/quant-fabric-labs/quant-fabric/actions/runs/49753088338) · [合后复验](https://github.com/quant-fabric-labs/quant-fabric/actions/runs/49758547087)。测试 `python3 -m pytest tests/unit/research/diagnostics/test_promotion_score_v1.py`。独立审查限离线计算。下一批核任务统计，策略链继续核首件交接。 |

## 原生功能

| 功能 | 选择与证据 |
|---|---|
| 主线规则与合入 | 限制更新与必绿分离。只允许 squash。可用自动合并，仍须核实际提交、CI 和适用的独立审查，只有 Main 合入。未使用合并队列，先看组合冲突和排队是否形成瓶颈。 |
| 清理 | 已开启合并后自动删除头分支，逐个读回是否删除。未合并的旧头只在核对 PR、差额、下游与恢复清单后处理。 |
| 公开仓扫描 | 保留 GitHub 既有原生保护。免费代码扫描按实际覆盖另验，配置和逐项回执留在本机。 |

## 2026-12-16 分工与依赖

明山 16:25、16:35 JST 指令。以 22:30 JST 为本轮结算点。红灯拒合已实证。下表中的独立工作同时进行，依赖只约束使用前序成果的部分。只有 Main 可合入，必检未过不得合入。每项只有一个写者。未列的任务继续搁置。

| 工作 | 负责人 | 唯一写域或交付物 | 前置条件与下一步 |
|---|---|---|---|
| A 集成与验收 | Main | AGENTS.md、docs/RESHAPE_DONE.md、tools/reshape/accept.py、tests/tools/test_roadmap_entry.py | 记录红绿对照，逐批核对合成树和主线复验。各席仅在同一草稿验身份。 |
| B 策略链 | 本机 Codex 研究席 | 本机离线研究回放，候选差额只限 qf/research/diagnostics | 复用冻结评分与登记，先核最早未消费项，保留原始判定。由 Main 接入。 |
| B 独立审查与现场读回 | 本机 Claude Code | 本机独立审查报告与只读回执 | 接收完整差额、测试和验收标准。变更须先获 GO。不得自审。 |
| C 消费者清点 | 本机 Codex 清理席 | 本机引用图、现装交集和分批候选清单 | 现在清点。等待 B 的实际覆盖和两机调用记录，证据不齐留存。Main 逐批删除。 |
| D 测试与积压 | 本机 Codex 回归席 | 本机测试节点、失败根因和开放 PR 对照表 | 先冻结节点并核重。等 C 确定存活对象再合批。不得减少收集。 |
| E 目录文档 | 云端 Claude Code | 仅 docs/DIRECTORY_MAP.md | 以 layout.toml 和受控路径列实际布局与待迁项，单独交 PR。迁移需等 D。 |
| F 任务统计 | 云端 Codex | 仅 tools/reshape/task_metrics.py 与 tests/tools/test_task_metrics.py | 用合成记录核无人值守比例和停摆时长，交 PR。Main 接入真实记录后验收。 |
| E 迁移、F 日报、G 唤醒与 7 总验收 | Main | layout.toml、路径清单、其他生产与部署目录、工作流及机器入口 | 路径清单由 Main 集成。迁移先核消费者，日报等原账，唤醒等 A 通过。总验收再决定恢复任务。 |

云端仅用各自已核身份推本人任务分支并提 PR，禁止改规则、改工作流、触碰钱路或实盘。只能写表内文件。未验通身份时保留本机产物，禁止借用其他席位。新文件的登记由 Main 集成，登记和必检未通过不得合入。

## 收口口径

| 工作 | 状态 | 仍需验证 |
|---|---|---|
| B | 待验 | 首件前向提议已两次复现，仍未登记和消费。普通递归结论 UNKNOWN。保留 NOT_GRANTED，模拟与实盘均未证。 |
| C | 待验 | 每批无消费者证据、删除理由与回归，生产删除须另审。 |
| D | 待验 | 四变体仍有 121、92、48、72 个既有异常。节点等价后才可验绝对通过。 |
| E | 待验 | 单一布局、干净检出全测和两机等价。 |
| F | 待验 | 原账复算与连续两日自动产出，缺证 UNKNOWN。 |
| G | 待验 | 真实事件的身份、接收、回写与恢复。保留原有可用入口。 |
| 7 | 未完成 | 工程未完成，生产未证，真实盈利 UNKNOWN。旧目标追踪及小时任务保留暂停。 |

合入、装载、首消费和后效分别核对，不以准备或指派计入完成。
