# 系统总图（图源）

首页 [README](../README.md) 显示的是由下面图源生成的 [overview.svg](overview.svg)，手机 App 也能看。改图只改本文件，再用 `mmdc -i <图源> -o docs/overview.svg`（`htmlLabels:false`）重出 SVG，两者同一 PR 提交。图只画规则链路，不代表各段已经接线；现在卡在哪看 [#233](https://github.com/aba415319ming/quant-fabric/issues/233) 顶部。

```mermaid
flowchart TB
  ext["⓪向外找：论文、开源代码<br/>公开数据、市场结构<br/>新假说"] -->|"新机制、新数据进出题"| gen
  subgraph M["Mac mini 研究机（无钥研究＋签发）"]
    direction TB
    data["①数据：全市场点时K线<br/>资金费、标记价"] --> gen["②出题：机制×市场×周期<br/>×参数，去重登记"]
    gen --> coarse["③粗筛：整块批量<br/>便宜的先验"]
    coarse --> fine["④开发窗回放<br/>前视、递归检查"]
    fine --> frozen["⑤冻结候选<br/>开发窗双费及资金费后净正<br/>前视、递归通过"]
    frozen --> sign["⑦签名策略包<br/>最小额实盘取数<br/>不加码、不计经济资格"]
    frozen -.-> paper["⑥留出确认、同包模拟盘<br/>与最小额取数并行<br/>经济晋级、加码另验"]
    paper -.-> fwd["前向对照<br/>挑战者与在役同窗比较"]
    ledger[("Mini原账<br/>全部尝试、失败与重开条件")]
    coarse --> ledger
    fine --> ledger
    fwd --> ledger
    ledger -->|"去重、存活率、实测成本<br/>按结果调资源"| gen
    ledger -.->|"淘汰的不重走<br/>条件变了再开"| gen
  end
  sign -->|"签名 HTTPS"| hub["⑧Hub中枢：只做执行<br/>验签、规则下单<br/>风控、对账"]
  hub -->|"⑨成交、费用、资金费"| fb["反馈消费"]
  fb --> ledger
  fwd -.->|"跑赢才替换在役"| sign
  subgraph R["谁做什么"]
    direction LR
    owner["明山：目标与授权"]
    main["Main（Codex）<br/>施工、合入、装机采用"]
    rev["GPT＋云端Claude<br/>向外探索、原型、原件互审"]
    local["本机Claude<br/>代码审查、现场核证"]
  end
```
