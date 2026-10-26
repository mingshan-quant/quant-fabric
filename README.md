# quant-fabric

研究工蜂持续筛选成本后候选，交易中枢独立验收、模拟与对账，目标是有证据的盈利能力、改进和自治。

- 看现在：[02唯一当前](https://drive.google.com/file/d/1qsrLm6tpgKmN-vxbxAIKIu2fqib5U1bl/view)；入口：[00](https://drive.google.com/file/d/1VYAe6GUlAPjjma-3LfloA9OFZyt1HxuB/view)。
- 做工程：[AGENTS](AGENTS.md) → [规则生效索引](docs/ENTRY_SOURCE_INDEX.json)／[SOP](SOP.md) → [职责](ROLES_SCOREBOARD.md)。
- 看合同：[生产接口](producer/INTERFACE.md)；资金操作材料：[USER_RUN](executor/USER_RUN.md)。
- 找恢复：[历史](docs/HISTORY.md)／[重建](docs/REBUILD.md)。

<details>
<summary>同源工位图</summary>

<!-- pipeline-diagram:start -->

[唯一工位源](PIPELINE.md) · SHA256 `f0e8f2ed0293f0f43f78573d88394bf9789e7a85eee403ccad39deeefd839158`。
图示7生产/5管理展示组；status_v1仍为13条原机器记录。图存在不证明运行。
跨线边为首断点上报与条件复验；实际影响取原change/receipt的工位ID，未列UNKNOWN。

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
  p5 -->|中枢闸门| p6
  p6 --> p7
  m1 --> m2
  m2 --> m3
  m3 --> m4
  m4 --> m5
  p3 -->|淘汰| p1
  p7 -->|反馈| p1
  p7 -->|独立运行| p6
  p1 -->|首断点| m1
  p2 -->|首断点| m1
  p3 -->|首断点| m1
  p4 -->|首断点| m1
  p5 -->|首断点| m1
  p6 -->|首断点| m1
  p7 -->|首断点| m1
  m4 -->|受影响复验| p1
  m4 -->|受影响复验| p2
  m4 -->|受影响复验| p3
  m4 -->|受影响复验| p4
  m4 -->|受影响复验| p5
  m4 -->|受影响复验| p6
  m4 -->|受影响复验| p7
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

</details>
