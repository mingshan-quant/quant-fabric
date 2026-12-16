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
| B · 评分合后 | 已核 | [#1420 主线复验](https://github.com/quant-fabric-labs/quant-fabric/actions/runs/49758547087) 覆盖四个变体，无新增失败。现场消费未证。 |
| F · 任务统计 | 已合入 | [#1421](https://github.com/quant-fabric-labs/quant-fabric/pull/1421) · [主线 de297a1fe780](https://github.com/quant-fabric-labs/quant-fabric/commit/de297a1fe780796e6fc20afae958da6662e8e021) · [基线](https://github.com/quant-fabric-labs/quant-fabric/actions/runs/49758907146) · [矩阵](https://github.com/quant-fabric-labs/quant-fabric/actions/runs/49758907126) · [合后复验](https://github.com/quant-fabric-labs/quant-fabric/actions/runs/49764797910)。运行 `python3 -m pytest tests/tools/test_task_metrics.py`。仅验合成回执。下一批核目录分工和两种布局。 |
| A · 分工入口 | 已合入 | [#1422](https://github.com/quant-fabric-labs/quant-fabric/pull/1422) · [主线 21c3b452ce56](https://github.com/quant-fabric-labs/quant-fabric/commit/21c3b452ce56ef60abc5cce5dccd4ff9a4d94c0b) · [49765203137](https://github.com/quant-fabric-labs/quant-fabric/actions/runs/49765203137)、[49765203161](https://github.com/quant-fabric-labs/quant-fabric/actions/runs/49765203161)。规则记录 5864137062，手册 7858 字节，0 和 A 复验通过。合后 [49771027333](https://github.com/quant-fabric-labs/quant-fabric/actions/runs/49771027333) 单列。下一批为 agents。 |

## 原生功能

| 功能 | 选择与证据 |
|---|---|
| 主线规则与合入 | 限制更新与必绿分离。只允许 squash。可用自动合并，仍须核实际提交、CI 和适用的独立审查，只有 Main 合入。原生队列试运行未通过，已恢复严格同步。只有 qf-main 经 PR 合入，必绿规则无豁免。 |
| 清理 | 已开启合并后自动删除头分支，逐个读回是否删除。未合并的旧头只在核对 PR、差额、下游与恢复清单后处理。 |
| 公开仓扫描 | 保留 GitHub 既有原生保护。免费代码扫描按实际覆盖另验，配置和逐项回执留在本机。 |

## 2026-12-16 分工与依赖

明山 16:25、16:35 JST 指令。按 18:05 JST 追加指令，20:00、22:00、24:00 JST 记录实测数，24:00 JST 收口。红灯拒合已实证。下表中的独立工作同时进行，依赖只约束使用前序成果的部分。只有 Main 可合入，必检未过不得合入。每项只有一个写者。未列的任务继续搁置。

| 工作 | 负责人 | 唯一写域或交付物 | 前置条件与下一步 |
|---|---|---|---|
| A 集成与验收 | Main | AGENTS.md、docs/RESHAPE_DONE.md、tools/reshape/accept.py、tests/tools/test_roadmap_entry.py | 记录红绿对照，逐批核对合成树和主线复验。各席仅在同一草稿验身份。 |
| B 策略链 | 本机 Codex 研究席 | 本机离线研究回放，producer/ 和 qf/research/diagnostics | 复用冻结评分与登记，先核最早未消费项，保留原始判定。由 Main 接入。 |
| B 独立审查与现场读回 | 本机 Claude Code | 本机独立审查报告与只读回执 | 接收完整差额、测试和验收标准。变更须先获 GO。不得自审。 |
| C 消费者清点 | 本机 Codex 清理席 | agents/、交接文档及其直接读者的迁移差额 | 现在清点。等待 B 的实际覆盖和两机调用记录，证据不齐留存。Main 逐批删除。 |
| D 测试与积压 | 本机 Codex 回归席 | judge/、钱路测试选取器和节点对照表 | 先冻结节点并核重。等 C 确定存活对象再合批。不得减少收集。 |
| E 目录文档 | 云端 Claude Code | docs/CLAUDE_AUDIT.md、docs/DIRECTORY_MAP.md 和 third_party/ 的许可、补丁及依赖清单核对 | 按 layout.toml 清点读者。只交文档和核验结果，生产依赖改动归 Main。 |
| F 任务统计 | 云端 Codex | docs/CONTINUOUS_LOOP.md、tools/reshape/task_metrics.py、tests/tools/test_task_metrics.py 和 schemas/ 的非交易样本验证 | 用合成记录验证统计和结构，分开交付。交易相关结构交 Main。 |
| E 生产契约 | 本机 Codex CLI | core/ 和对应契约测试 | 核清晋级调用、动态加载和导入后再迁，保留 B 需要的模块。 |
| E 迁移、F 日报、G 唤醒与 7 总验收 | Main | 根文件、runtime/、layout.toml、共享登记、其余 qf/、tests/、deploy/、tools/、docs/、.github/ 和机器入口 | 路径清单由 Main 集成。迁移先核消费者，日报等原账，唤醒等 A 通过。总验收再决定恢复任务。 |

每个目录由表中负责人独立核消费者、清理、回归并迁移。跨目录引用列明文件，交各自负责人先迁读者。每个 PR 只含一个写域，原作者修到绿，禁止自审。分工不代表 GitHub 已自动请求审查。

云端仅用各自已核身份推本人任务分支并提 PR，禁止改规则、改工作流、触碰钱路或实盘。只能写表内文件。未验通身份时保留本机产物，禁止借用其他席位。新文件的登记由 Main 集成，登记和必检未通过不得合入。

### 12 月 16 日 18:47 JST 追加任务的 19:11 JST 回执

| 交付件 | 文件或目录 | 已有证据与下一步 |
|---|---|---|
| 云端 Claude Code 审计指引 | `docs/CLAUDE_AUDIT.md` | [#1423](https://github.com/quant-fabric-labs/quant-fabric/pull/1423) 已进入检查。原作者修正历史章节引用，签名提交 `897b556a68f2` 的 [49771785357](https://github.com/quant-fabric-labs/quant-fabric/actions/runs/49771785357)、[49771785755](https://github.com/quant-fabric-labs/quant-fabric/actions/runs/49771785755) 已通过。区分提交作者与连接器创建 PR 的账号。 |
| Mac mini Claude Code 安装说明 | `docs/CONTINUOUS_LOOP_INSTALL.md` | [#1425](https://github.com/quant-fabric-labs/quant-fabric/pull/1425) 的 PR 与提交均为本机 Claude App，[49769157801](https://github.com/quant-fabric-labs/quant-fabric/actions/runs/49769157801)、[49769157766](https://github.com/quant-fabric-labs/quant-fabric/actions/runs/49769157766) 已通过。待跟上主线后复验。 |
| 云端 Codex 旧目标说明 | `docs/CONTINUOUS_LOOP.md` | 未进入检查。已交单文件补丁。保存的环境指向本仓 ID，实际检出仍指向迁移前仓库，未核得本席独立提交身份。待修正检出和身份，不由其他席位代发。 |
| Main | `agents/` | [#1424](https://github.com/quant-fabric-labs/quant-fabric/pull/1424) 已进入 [49768973964](https://github.com/quant-fabric-labs/quant-fabric/actions/runs/49768973964)、[49768973669](https://github.com/quant-fabric-labs/quant-fabric/actions/runs/49768973669)。修复旧视图入口测试，等最新主线组合树验证。 |
| Main | `judge/` | [#1426](https://github.com/quant-fabric-labs/quant-fabric/pull/1426) 已进入 [49769739516](https://github.com/quant-fabric-labs/quant-fabric/actions/runs/49769739516)、[49769739502](https://github.com/quant-fabric-labs/quant-fabric/actions/runs/49769739502)。42 份 JSON 原样搬迁。单独验证与基线均在同一处收集失败，先合 agents。两者组合后两个视图各过 73 项及 113 个子项。 |

文档两件的基线、布局、快测及钱路汇总执行成功。重型作业按变更范围跳过，未计入四变体实跑。开单和通过检查均不计为已迁目录。

## 定时读回

按日本时间实测。根项含目录与根文件，分支和开放 PR 按 API 全量分页。删除和迁移从重塑前 `bf81b693` 沿主线逐次累计，Git 认定的改名只计一次。目录只在主线原根消失、合并记录与差额相符时计入已合入。预计完成时间缺证写 UNKNOWN，24:00 如实结算。

| 时刻 | main | 根项 | 分支 | 开放 PR | 已删文件 | 已迁文件 | 已合入目录 | 在检查目录 | 其余在办 | 未开始目录 | 预计完成 |
|---|---|---:|---:|---:|---:|---:|---|---|---|---|---|
| 20:00 JST | [`815818870fde`](https://github.com/quant-fabric-labs/quant-fabric/commit/815818870fde6d08dbe48324c6cbe316bfcd2a3d) | 22 | 312 | 59 | 0 | 3 | agents | judge | 已启动未进托管 schemas、core、producer、runtime、third_party | 无 | UNKNOWN |
| 22:00 JST | 补采 22:01:54–22:02:39 JST  [`6c83c71e765b`](https://github.com/quant-fabric-labs/quant-fabric/commit/6c83c71e765b9753fc529b77536fb4b9423cac3e) | 20 项，.env.example、.github、.gitignore、AGENTS.md、CLAUDE.md、GOALS.md、PIPELINE.md、README.md、ROLES_SCOREBOARD.md、SOP.md、core、deploy、docs、layout.toml、producer、qf、runtime、tests、third_party、tools | 316 | 63 | 1 | 48 | agents、judge、schemas | 无 | 已启动未进托管 core、producer、runtime、third_party | 无 | UNKNOWN |
| 24:00 JST | [`ec8b5cfd447b`](https://github.com/quant-fabric-labs/quant-fabric/commit/ec8b5cfd447b51e675f500038ff08c3c2c05adfd) | 12 项，.env.example、.github、.gitignore、AGENTS.md、CLAUDE.md、README.md、deploy、docs、layout.toml、qf、tests、tools | 316 | 63 | 1 | 103 | agents、judge、schemas、core、producer、runtime、third_party | 无 | 无 | 无 | UNKNOWN |

### 已核合入记录

- [#1427](https://github.com/quant-fabric-labs/quant-fabric/pull/1427) 更新三席交付记录。基线 [49772424266](https://github.com/quant-fabric-labs/quant-fabric/actions/runs/49772424266)，钱路汇总 [49772424217](https://github.com/quant-fabric-labs/quant-fabric/actions/runs/49772424217)，合后 [49772623156](https://github.com/quant-fabric-labs/quant-fabric/actions/runs/49772623156)。下一批核两份独立文档。
- [#1425](https://github.com/quant-fabric-labs/quant-fabric/pull/1425) 本机 Claude Code 交付暂停安装说明。更新分支后 [49772987657](https://github.com/quant-fabric-labs/quant-fabric/actions/runs/49772987657)、[49772987701](https://github.com/quant-fabric-labs/quant-fabric/actions/runs/49772987701) 通过，合后 [49773124135](https://github.com/quant-fabric-labs/quant-fabric/actions/runs/49773124135)。下一件为云端审计指引。
- [#1423](https://github.com/quant-fabric-labs/quant-fabric/pull/1423) 云端 Claude 修正历史章节编号。更新分支后 [49773396371](https://github.com/quant-fabric-labs/quant-fabric/actions/runs/49773396371)、[49773396320](https://github.com/quant-fabric-labs/quant-fabric/actions/runs/49773396320) 通过，合后 [49773532137](https://github.com/quant-fabric-labs/quant-fabric/actions/runs/49773532137)。Claude 原提交签名有效，合入者为 Main。GitHub 将压缩提交作者归到 PR 创建账号，未证明全程独立作者。下一批为 agents。
- [#1422](https://github.com/quant-fabric-labs/quant-fabric/pull/1422) 的合后 [49771027333](https://github.com/quant-fabric-labs/quant-fabric/actions/runs/49771027333) 已核 15 个作业、8 份结果包，四个变体未增加失败，既有异常仍为 121、92、48、72。D 尚未验收。
- 三席中本机 Claude 和云端 Claude 已交付。云端 Codex 新环境复核仍未取得与本仓匹配的检出和独立提交身份，未开 PR。保留补丁，不代发。
- [#1424](https://github.com/quant-fabric-labs/quant-fabric/pull/1424) 已迁 agents。基线 [49773775940](https://github.com/quant-fabric-labs/quant-fabric/actions/runs/49773775940)，四变体相对检查 [49773776181](https://github.com/quant-fabric-labs/quant-fabric/actions/runs/49773776181)，合后 [49779556161](https://github.com/quant-fabric-labs/quant-fabric/actions/runs/49779556161)。下一批为 judge。
- [#1426](https://github.com/quant-fabric-labs/quant-fabric/pull/1426) 的 judge 仍未合入。该时点的检查为 [49779814585](https://github.com/quant-fabric-labs/quant-fabric/actions/runs/49779814585)、[49779814611](https://github.com/quant-fabric-labs/quant-fabric/actions/runs/49779814611)。

- [#1424](https://github.com/quant-fabric-labs/quant-fabric/pull/1424) 合后复核 [49779556161](https://github.com/quant-fabric-labs/quant-fabric/actions/runs/49779556161)，四变体无新增失败，现存异常为 121、92、48、72。
- [#1426](https://github.com/quant-fabric-labs/quant-fabric/pull/1426) 已迁 judge。主线 [`c0a017c6cf9e`](https://github.com/quant-fabric-labs/quant-fabric/commit/c0a017c6cf9e8dea5c73d4c365595a5699134133)，必检 [49779814585](https://github.com/quant-fabric-labs/quant-fabric/actions/runs/49779814585)、[49779814611](https://github.com/quant-fabric-labs/quant-fabric/actions/runs/49779814611)。下一批为schemas。
- [#1426](https://github.com/quant-fabric-labs/quant-fabric/pull/1426) 合后复核 [49785370798](https://github.com/quant-fabric-labs/quant-fabric/actions/runs/49785370798)，四变体无新增失败，现存异常为 121、92、48、72。
- [#1429](https://github.com/quant-fabric-labs/quant-fabric/pull/1429) 已迁 schemas。主线 [`4d62ef4dae7d`](https://github.com/quant-fabric-labs/quant-fabric/commit/4d62ef4dae7d7ea05ae37f85d97698b39dc8fa74)，必检 [49786252809](https://github.com/quant-fabric-labs/quant-fabric/actions/runs/49786252809)、[49786252773](https://github.com/quant-fabric-labs/quant-fabric/actions/runs/49786252773)。下一批为构建材料登记。
- [#1429](https://github.com/quant-fabric-labs/quant-fabric/pull/1429) 合后复核 [49791249848](https://github.com/quant-fabric-labs/quant-fabric/actions/runs/49791249848)，四变体无新增失败，现存异常为 121、92、48、72。
- [#1437](https://github.com/quant-fabric-labs/quant-fabric/pull/1437) 已迁 四份根文档并更新构建及路径读者。主线 [`a1a716813b36`](https://github.com/quant-fabric-labs/quant-fabric/commit/a1a716813b367f2fc98591e78719978d95df6d45)，必检 [49803383891](https://github.com/quant-fabric-labs/quant-fabric/actions/runs/49803383891)、[49803384176](https://github.com/quant-fabric-labs/quant-fabric/actions/runs/49803384176)。下一批为四个目录。
- [#1437](https://github.com/quant-fabric-labs/quant-fabric/pull/1437) 合后复核 [49809888215](https://github.com/quant-fabric-labs/quant-fabric/actions/runs/49809888215)，四变体无新增失败，现存异常为 121、92、48、72。
- [#1438](https://github.com/quant-fabric-labs/quant-fabric/pull/1438) 已迁 core、producer、runtime、third_party。主线 [`574e2deb0eed`](https://github.com/quant-fabric-labs/quant-fabric/commit/574e2deb0eed1fe7d1199db8f32fdb55039a1a0c)，必检 [49810589051](https://github.com/quant-fabric-labs/quant-fabric/actions/runs/49810589051)、[49810589173](https://github.com/quant-fabric-labs/quant-fabric/actions/runs/49810589173)。下一批为目录及消费者复验。
- [#1438](https://github.com/quant-fabric-labs/quant-fabric/pull/1438) 合后复核 [49816529570](https://github.com/quant-fabric-labs/quant-fabric/actions/runs/49816529570)，四变体无新增失败，现存异常为 121、92、48、72。
- [#1428](https://github.com/quant-fabric-labs/quant-fabric/pull/1428) 记录 20:00 实测。两项检查及合后执行 [49785631765](https://github.com/quant-fabric-labs/quant-fabric/actions/runs/49785631765)、[49785631715](https://github.com/quant-fabric-labs/quant-fabric/actions/runs/49785631715)、[49785771102](https://github.com/quant-fabric-labs/quant-fabric/actions/runs/49785771102)。仅文档，未计为四变体运行。

- [#1430](https://github.com/quant-fabric-labs/quant-fabric/pull/1430) 队列工作流已合入 `852ec4a16a09`。检查 [49791551790](https://github.com/quant-fabric-labs/quant-fabric/actions/runs/49791551790)、[49791551437](https://github.com/quant-fabric-labs/quant-fabric/actions/runs/49791551437)。支持合成树及 pip 缓存，下一项为文档实测。
- [#1430](https://github.com/quant-fabric-labs/quant-fabric/pull/1430) 合后矩阵 [49797382877](https://github.com/quant-fabric-labs/quant-fabric/actions/runs/49797382877)，无新增失败。
- [#1436](https://github.com/quant-fabric-labs/quant-fabric/pull/1436) 已由 qf-main 合入 `6c83c71e765b`。21:51 JST 恢复严格同步。三项必检通过，验绿与合后运行 [49798417705](https://github.com/quant-fabric-labs/quant-fabric/actions/runs/49798417705)、[49798417904](https://github.com/quant-fabric-labs/quant-fabric/actions/runs/49798417904)、[49800972490](https://github.com/quant-fabric-labs/quant-fabric/actions/runs/49800972490)。文档范围跳过重作业，未计为完整矩阵。后续五项纳入 #1437 一起验绿。

- [#1439](https://github.com/quant-fabric-labs/quant-fabric/pull/1439) 测试夹具已合入。[49817164822](https://github.com/quant-fabric-labs/quant-fabric/actions/runs/49817164822)、[49817164406](https://github.com/quant-fabric-labs/quant-fabric/actions/runs/49817164406) 各变体减少 10 条既有异常，剩余 111、82、38、62。绝对清零未完成。
- Main 已核 #1431 至 #1435 的改动被 #1437 覆盖。五个旧 PR 仍开放，待核准清理后逐项关闭并复查分支。
- Main 继续处理剩余测试与路径依赖。定时任务、策略晋级和现场采用分别验收。

### 24:00 JST 结论

工程重塑未完成。目标旧路径均已离开根目录，其他验收逐项核对。生产链路与真实盈利按独立账证核实，缺证 UNKNOWN。远端分支 316 个，证据不足或现有身份无法核准删除的分支保留。

## 收口口径

| 工作 | 状态 | 仍需验证 |
|---|---|---|
| B | 待验 | 首件前向提议已两次复现，仍未登记和消费。普通递归结论 UNKNOWN。保留 NOT_GRANTED，模拟与实盘均未证。 |
| C | 待验 | 每批无消费者证据、删除理由与回归，生产删除须另审。 |
| D | 待验 | [#1439](https://github.com/quant-fabric-labs/quant-fabric/pull/1439) 合入前四变体实测剩余 111、82、38、62 个异常。合后另核，未清零。 |
| E | 待验 | 根目录已迁。兼容视图选中 299 个模块，直接按物理路径选中 204 个。保留现有兼容入口，待选测等价、干净检出全测和两机等价验证。 |
| F | 待验 | 原账复算与连续两日自动产出，缺证 UNKNOWN。 |
| G | 待验 | 真实事件的身份、接收、回写与恢复。保留原有可用入口。 |
| 7 | 未完成 | 工程未完成，生产未证，真实盈利 UNKNOWN。旧目标追踪及小时任务保留暂停。 |

合入、装载、首消费和后效分别核对，不以准备或指派计入完成。
