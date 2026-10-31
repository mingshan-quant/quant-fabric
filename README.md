# quant-fabric

[AGENTS](AGENTS.md) · [SOP](SOP.md) · [职责](ROLES_SCOREBOARD.md) · [流水线](PIPELINE.md) · [02当前](https://drive.google.com/file/d/1qsrLm6tpgKmN-vxbxAIKIu2fqib5U1bl/view)

<!-- pipeline-diagram:start -->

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

<!-- pipeline-diagram:end -->
