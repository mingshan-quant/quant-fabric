# quant-fabric

[AGENTS](AGENTS.md) · [SOP](SOP.md) · [职责](ROLES_SCOREBOARD.md) · [流水线](PIPELINE.md) · [02当前](https://drive.google.com/file/d/1qsrLm6tpgKmN-vxbxAIKIu2fqib5U1bl/view)

Mac mini研究与签名，主动GET游标反馈、持久处置后ACK；Hub独立负责行情、执行、风控和对账，Hermes巡查并产生日报，Main维护工程。发布、安装、加载与业务分别取证，当前事实沿02和原账追溯。

<!-- pipeline-diagram:start -->

[工位定义](PIPELINE.md)：7生产/5管理职责，status_v1保留13条原机器记录。
Mini主动签名GET，实线反馈箭头表示响应数据；Main虚线表示工程维护。

```mermaid
flowchart LR
  mini["Mac mini：研究与签名"]
  hub["Hub：独立行情、执行与风控"]
  hermes["Hermes：巡查与日报"]
  owner["Owner"]
  main["Main：工程与串行集成"]
  mini -->|签名HTTPS上行| hub
  hub -->|GET游标响应| mini
  mini -->|持久处置后ACK| hub
  hub -->|机器源| hermes
  hermes -->|原任务日报| owner
  main -.->|工程| mini
  main -.->|工程| hub
```

<!-- pipeline-diagram:end -->
