# 系统总图（图源）

首页 [README](../README.md) 显示的是由下面图源生成的 [overview.svg](overview.svg)，手机 App 也能看。改图只改本文件，再用 `mmdc -i <图源> -o docs/overview.svg`（`htmlLabels:false`）重出 SVG，两者同一 PR 提交。图只画规则链路，不代表各段已经接线；现在卡在哪看 [#233](https://github.com/aba415319ming/quant-fabric/issues/233) 顶部。

```mermaid
flowchart TB
  ext["⓪ 向外找：论文、开源代码、公开数据、市场结构、新假说"] -->|"新机制、新数据进出题"| gen
  subgraph M["Mac mini 研究机（无钥研究＋签发）"]
    direction TB
    data["① 数据：全市场点时K线、资金费、标记价"] --> gen["② 出题：机制×市场×周期×参数，去重登记"]
    gen --> coarse["③ 粗筛：整块批量，便宜的先验"]
    coarse --> fine["④ 细测：完整回放、防偷看未来、留出窗"]
    fine --> frozen["⑤ 冻结候选"]
    frozen --> paper["⑥ 同包模拟盘"]
    paper --> sign["⑦ 签名策略包"]
    frozen -.-> fwd["前向对照：挑战者与在役同窗比较"]
    ledger[("Mini 原账：全部尝试、失败与重开条件")]
    coarse --> ledger
    fine --> ledger
    fwd --> ledger
    ledger -->|"去重、存活率、实测成本，按结果调资源"| gen
    ledger -.->|"淘汰的不重走，条件变了再开"| gen
  end
  sign -->|"签名 HTTPS"| hub["⑧ Hub 中枢：只做执行——验签、规则下单、风控、对账"]
  hub -->|"⑨ 成交、费用、资金费"| fb["反馈消费"]
  fb --> ledger
  fwd -.->|"跑赢才替换在役"| sign
  subgraph R["谁做什么"]
    direction LR
    owner["明山：目标与授权"]
    main["Main（Codex）：施工、合入、装机采用"]
    rev["GPT＋云端Claude：向外探索、原型、原件互审"]
    local["本机Claude：代码审查、现场核证"]
  end
```
