# quant-fabric

[AGENTS](AGENTS.md) · [SOP](SOP.md) · [职责](ROLES_SCOREBOARD.md) · [流水线](PIPELINE.md) · [02当前](https://drive.google.com/file/d/1qsrLm6tpgKmN-vxbxAIKIu2fqib5U1bl/view)

两机业务、工程及Hermes日报拓扑由[PIPELINE](PIPELINE.md)生成。QQ仅过渡工程，不在业务环；虚线为Main工程。两端2026.10采用、Windows停供/冷备、首件、唯一24h窗均须原证，本文UNKNOWN。保原13键及7生产/5管理，不以图或CI证明运行。

<!-- pipeline-diagram:start -->

[唯一工位源](PIPELINE.md) · SHA256 `649f850364d251dc9d828f52d74e7d7be624d0518ed927fbd703409c999350e3`。
图示7生产/5管理展示组；status_v1仍为13条原机器记录。图存在不证明运行。
跨线边为首断点上报与条件复验；实际影响取原change/receipt的工位ID，未列UNKNOWN。

```mermaid
flowchart LR
  mini["Mac mini：研究与签名"]
  hub["Hub：独立行情、执行与风控"]
  hermes["Hermes：巡查与日报"]
  owner["Owner"]
  main["Main：工程与串行集成"]
  mini -->|签名HTTPS上行| hub
  mini -->|签名GET游标反馈| hub
  mini -->|持久处置后ACK| hub
  hub -->|机器源| hermes
  hermes -->|原任务日报| owner
  main -.->|工程| mini
  main -.->|工程| hub
```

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
