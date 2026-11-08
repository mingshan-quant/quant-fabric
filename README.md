# quant-fabric

目标是以简单、可控、可恢复的系统，持续发现、验证并积累可信的成本后经济优势。G1看净经济证据，G2看实际采用后的可比后效，O1看真实任务、故障恢复及原始人工记录；定义与验收只读根SOP，文字审结不代业务达标。Owner已有的交易授权及边界仍依SOP，开关、成交、盈利分别取证。
从[AGENTS](AGENTS.md)续接，长期规则只读根[SOP](SOP.md)，职责与审查见[ROLES](ROLES_SCOREBOARD.md)，云端触达与派工边界依SOP S27。

世界观与项目治理：尊重道、自然与先后有序；明山为项目主人，各AI向明山负责，因爱互督、纠错与制衡。完整表述及“生”的哲学含义见[根SOP](SOP.md)。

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

兼容接口见[PIPELINE](PIPELINE.md)。Hub不反连Mini，QQ、Harness和Windows不在业务环。

研发按首断点推进：运行前登记并冻结候选，跑真实研究；接收端就绪后固定发布，逐笔反馈回放，再实际运行带父反馈的后继。普通实现自主，资金、方向与审查边界依现役ROLES和SOP。

真相分层：Git源码与tag只证版本；安装、加载、采用与业务结果分别取现场原件。[当前导航](docs/CURRENT_STATE.md)指向同源02和原账；[历史](docs/HISTORY.md)保旧证据。持续业务小时与闭环数据实际记录报告，缺证写UNKNOWN，不拿CI或空转冒采用。
