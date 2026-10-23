# quant-fabric

[两条流水线与唯一工位定义](PIPELINE.md)；当前读数仍读固定02，同源投影只观察。

<!-- pipeline-diagram:start -->

[唯一工位源](PIPELINE.md) · SHA256 `512a03f51ae37240f185efea3590c9ec951c281a8f252d4c6922cb545c4b913e`。
图示7生产/5管理展示组；status_v1仍为13条原机器记录。图存在不证明运行。

```mermaid
flowchart LR
  subgraph production["生产"]
    p1["数据与假说"]
    p2["成本回测"]
    p3["验证裁决"]
    p4["策略封装"]
    p5["中枢验收"]
    p6["执行与风控"]
    p7["对账与反馈"]
  end
  subgraph management["管理"]
    m1["需求立项"]
    m2["施工联调"]
    m3["独立审计"]
    m4["发布上线"]
    m5["知识沉淀"]
  end
  p1 --> p2
  p2 --> p3
  p3 --> p4
  p4 --> p5
  p5 --> p6
  p6 --> p7
  m1 --> m2
  m2 --> m3
  m3 --> m4
  m4 --> m5
  p3 -->|淘汰| p1
  p7 -->|反馈| p1
  p7 -->|独立运行| p6
  click p1 "PIPELINE.md#生产" "candidate_generation"
  click p2 "PIPELINE.md#生产" "cost_verdict/backtest"
  click p3 "PIPELINE.md#生产" "cost_verdict/verdict"
  click p4 "PIPELINE.md#生产" "package_signing"
  click p5 "PIPELINE.md#生产" "hub_intake"
  click p6 "PIPELINE.md#生产" "strategy_simulation"
  click p7 "PIPELINE.md#生产" "reconciliation_feedback"
  click m1 "PIPELINE.md#管理" "intake_feedback"
  click m2 "PIPELINE.md#管理" "engineering_claim"
  click m3 "PIPELINE.md#管理" "gpt_claude_review"
  click m4 "PIPELINE.md#管理" "release_regression+evidence_followup"
  click m5 "PIPELINE.md#管理" "knowledge_adoption+next_improvement"
```

<!-- pipeline-diagram:end -->

私有仓库 `aba415319ming/quant-fabric`，ID `1400728485`。Mission `CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926`；G1成本后盈利能力、G2证据驱动改进、O1可验证自治持续，不重置旧账、期限或T_run。

1. 读[00导航](https://drive.google.com/file/d/1VYAe6GUlAPjjma-3LfloA9OFZyt1HxuB/view)→[02唯一当前](https://drive.google.com/file/d/1qsrLm6tpgKmN-vxbxAIKIu2fqib5U1bl/view)。
2. 读[角色与计分](ROLES_SCOREBOARD.md)、[AGENTS](AGENTS.md)及[工程短入口](docs/ENGINEERING_CORE.md)，核在途与排他写面。
3. 沿[固定SOP原ID](https://drive.google.com/file/d/1Fy42Fv9ZV-ptE9ZeXpSzkrQYRk3Asu-m/view)及[来源索引](docs/ENTRY_SOURCE_INDEX.json)读取实际版本。Git内2.19是历史已核副本；[2.20核心候选](docs/sop/SOP-2.20-CORE-CANDIDATE.md)尚未发布采用，不能冒现行规则。
4. 执行→按事件保全01→串行替换02→登记候选；验证并被新任务采用才进03。

[CURRENT_STATE](docs/CURRENT_STATE.md)只给02指针与静态源码锚点，不复制动态运营正文。目标由工蜂Windows本机程序持续研究，自主生成/续研是否过门仍按02与PIPELINE验收；Hub停止新研究派发，负责签名收包/验收、独立行情/执行与风控对账。部署、真实成本消费、持续有效产量各取实际证据。 Core研究/自动供给/必要展示源码由Main集成Git；B独写现场安装、适配、运行与回证。先核现役源码清单/差异并实收基线，未接收不签移交；固定commit核包、任务边界单实例采用，不自动pull main。

## 历史源码与恢复来源

历史[213增量源码](docs/WORKER213_SOURCE_CANDIDATE.md)包含三币成本输入、受限原生CLI与Root101/原签发入口的同源映射；保留212及更早历史。实际部署、加载与研究消费仍读02。

[来源与重建](docs/REBUILD.md)｜[交接](docs/HANDOFF.md)｜[边界](docs/OPERATING_BOUNDARIES.md)｜[旧入口原件](docs/archive/entry-pre-r19-ccf383ae72b8/ARCHIVE_SOURCE_PINS.json)。

Root owned-v2 local10、固定R4 IO及197/198终态工具的有限来源前向，见[213与恢复来源](docs/WORKER213_SOURCE_CANDIDATE.md)；Source推送不代运行接受。

Root [R25 RUN102七件差额与精确重建](docs/R25_RUN102_SOURCE_ARCHIVE.md)沿用[RUN73五件差额与精确重建](docs/RUN73_SOURCE_ARCHIVE.md)复用96件已有Source，保留[k恢复/RUN517/Nativea9](docs/K_PUBLISHED_SOURCE_CANDIDATE.md)历史；源码托管与服务加载、资源授权、研究消费分证。

[m单次daemon与原cron源码归档](docs/M_ORIGINAL_SOURCE_ARCHIVE.md)补齐9386/1401/5625来源及离线重建；历史m绑定不设默认，不代研究接受。

PR新增文件受[Git字节/路径门禁](governance/git-file-policy.json)与固定反例检查；[预算基线](governance/STATUS_BASELINE.json)单列旧债/未知，[分支计划](governance/branch-retirement-plan.md)不代已删除。Drive候选合同独立，Git CI不代Drive执法；检查器须非作者审阅，Main串行合并。

[Native12 c298 来源发布索引](docs/RELEASES/index.json)复用5件既有Source、归档7件精确差额；原Parent Native接纳引用与Source重建分证，不代child、日运行、Task或经济消费。

[214 单任务数据页来源候选](evidence/worker214-source-forward.json)保留原213硬钉，以14件精确差额和原编译器输入重建；CI、Root新facts、发行、GEN与消费分别回证。

本轮[producer→交易中枢合同v1](producer/INTERFACE.md)与[用户自行运行材料](executor/USER_RUN.md)是Source候选；[职责/SOP差额](docs/sop/LOCAL_PRODUCER_EXECUTOR_V1_DELTA.md)和02同PR对齐，实际登记/加载/消费另验。
