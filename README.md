# quant-fabric

G1成本后盈利能力、G2证据改进、O1可验证自治；原Mission、旧账与期限接续。

[00导航](https://drive.google.com/file/d/1VYAe6GUlAPjjma-3LfloA9OFZyt1HxuB/view) → [02唯一当前](https://drive.google.com/file/d/1qsrLm6tpgKmN-vxbxAIKIu2fqib5U1bl/view) → [现役SOP原ID](https://drive.google.com/file/d/1Fy42Fv9ZV-ptE9ZeXpSzkrQYRk3Asu-m/view)。

[两线工位](PIPELINE.md) · [职责/计分](ROLES_SCOREBOARD.md) · [工程手册](docs/ENGINEERING_CORE.md) · [来源索引](docs/ENTRY_SOURCE_INDEX.json) · [交件合同](producer/INTERFACE.md) · [历史/恢复](docs/HISTORY.md)。

研究工蜂·一号在Windows `D:\qf_thin\`自主供给；交易中枢收包/行情/执行/风控/反馈，不派研究。Main独写Core Git/Hub/共享；Cloud满足职责中的能力与租约条件后接班，此前隔离施工。Harness按固定工件独写现场，CodeBuddy退出新工程；真钱关闭。源码、CI、发布、采用分证；当前载荷/原证读02，旧源只从历史链接进入。

<details>
<summary>流水线图（同源生成；图不证明运行）</summary>

<!-- pipeline-diagram:start -->

[唯一工位源](PIPELINE.md) · SHA256 `b07fbc04a7b890a62f8ecb74670301ed57b59a688579ba9b2ac13063073cd679`。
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
