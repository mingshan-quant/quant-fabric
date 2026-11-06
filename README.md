# quant-fabric

目标是用简单、可控、持续改进的系统，提高经验证的真实成本后盈利能力。Owner已于11/06授权USD-M实盘；Hub的Freqtrade按冻结规则执行，AI负责工程。开关、成交、盈利、改进和自治分别取证，定义见根SOP。
从[AGENTS](AGENTS.md)续接，长期规则只读根[SOP](SOP.md)，职责与审查见[ROLES](ROLES_SCOREBOARD.md)。

<!-- pipeline-diagram:start -->

[工位定义](PIPELINE.md)：假说与数据 → 实验与评价 → 发布、Hub执行对账 → 反馈再决策。
Mini主动签名GET拉取反馈，持久处置后ACK；Main虚线仅表示工程。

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

生产四段：假说与数据 → 实验与评价 → 发布、Hub模拟执行与对账 → 反馈再决策。工位与兼容接口见[PIPELINE](PIPELINE.md)。Hub不反连Mini，QQ、Harness和Windows不在业务环。

研发按首断点推进：运行前登记并冻结候选，跑真实研究；接收端就绪后固定发布，逐笔反馈回放，再实际运行带父反馈的后继。普通实现自主，资金、方向与审查边界依现役ROLES和SOP。

真相分层：Git源码与tag只证版本；安装、加载、采用与业务结果分别取现场原件。[当前导航](docs/CURRENT_STATE.md)指向同源02和原账；[历史](docs/HISTORY.md)保旧证据。持续业务小时与闭环数据实际记录报告，缺证写UNKNOWN，不拿CI或空转冒采用。
