# 系统总图（图源）

首页 [README](../README.md) 显示的是由下面图源生成的 [overview.svg](overview.svg)，手机 App 也能看。改图只改本文件，再用 `mmdc -i <图源> -o docs/overview.svg`（`htmlLabels:false`）重出 SVG，两者同一 PR 提交。图只画规则链路，不代表各段已经接线；现在卡在哪看 [#233](https://github.com/aba415319ming/quant-fabric/issues/233) 顶部。

```mermaid
flowchart TB
  subgraph M["Mac mini 研究机（无钥研究＋签发）"]
    direction TB
    data["① 数据：点时K线、资金费、标记价"] --> gen["② 出题：按块生成、去重"]
    gen --> coarse["③ 粗筛：整块批量回放"]
    coarse --> fine["④ 细测：完整回放与留出窗"]
    fine --> frozen["⑤ 冻结候选"]
    frozen --> paper["⑥ 同包模拟盘"]
    paper --> sign["⑦ 签名策略包"]
    frozen -.-> fwd["前向对照：与在役同窗比较"]
    ledger[("Mini 原账：每题结果、失败保留")]
    coarse --> ledger
    fine --> ledger
    fwd --> ledger
    ledger -->|"去重、存活率、实测成本"| gen
  end
  sign -->|"签名 HTTPS"| hub["⑧ Hub 中枢：验签、规则实盘、风控对账"]
  hub -->|"⑨ 成交、费用、资金费"| fb["反馈消费"]
  fb --> ledger
  subgraph R["谁做什么"]
    direction LR
    owner["明山：目标与授权"]
    main["Main（Codex）：施工、合入、装机"]
    rev["GPT＋云端Claude：原件互审"]
    local["本机Claude：代码审查、现场核证"]
  end
```
