# 系统总图（图源）

首页 [README](../README.md) 显示的 [overview.svg](overview.svg) 由下面的图源生成。改图只改本文件：把代码块存成 `.mmd` 文件，用 `mmdc -i <该文件> -o docs/overview.svg -c <配置>` 重出，配置写 `{"htmlLabels": false}`；图源与 SVG 同一 PR 提交。

图画的是规则规定的链路，不表示每一段都已接通；现在卡在哪一段看 [#233](https://github.com/aba415319ming/quant-fabric/issues/233)。圈号对应[流水线](../PIPELINE.md#生产链)的段号；各席职责以[职责](../ROLES_SCOREBOARD.md)为准。

```mermaid
flowchart TB
  %% ①写在最前，排版才从①往下排
  s1["①找机制与数据<br/>论文、交易所数据<br/>别人被迫交易之处"]
  subgraph M["Mini：研究与签包"]
    s1
    s2["②点时数据整理"]
    s3["③假说登记与去重"]
    s4["④粗筛<br/>宿主原生，只排名"]
    s5["⑤细筛：官方Freqtrade回测<br/>两档费用、前视与递归检查"]
    s6["⑥最小额取数资格<br/>开发验证通过即可<br/>真实成交在Hub，不计经济资格"]
    s7["⑦未见数据确认<br/>与经济资格"]
    s8["⑧入包选择与签包<br/>逐个成员判断"]
    ledger[("试验账<br/>全部尝试、失败与亏损<br/>只增不改")]
    s11["⑪保留、调整、退役<br/>逐个成员判断"]
  end
  subgraph H["Hub：实盘执行，唯一下单者"]
    s9["⑨验签、规则下单、对账"]
    s10["⑩成交、手续费<br/>资金费、滑点回流"]
  end
  s1 --> s2 --> s3 --> s4 --> s5
  s5 --> s6 --> s8
  s5 --> s7 --> s8
  s4 --> ledger
  s5 --> ledger
  s8 -->|"签名策略包"| s9
  s9 --> s10
  s10 -->|"按成员归因"| s11
  s11 -->|"下一版包"| s8
  s11 -->|"⑫回到研究"| s1
  s11 --> ledger
  ledger -->|"去重，已淘汰的不重走"| s3
  subgraph R["谁做什么"]
    owner["明山<br/>定目标与授权"]
    main["Main（Mini上的Codex）<br/>唯一现场施工、集成、采用"]
    gpt["GPT（云端）<br/>审查与研究"]
    audit["Claude·独立审计（云端）<br/>反方审计、写域内修复"]
    local["Mini上的Claude命令行<br/>代码审查、现场核证"]
    hermes["Hermes（Hub上）<br/>只读诊断与日报"]
    owner ~~~ main ~~~ local
    gpt ~~~ audit ~~~ hermes
  end
  %% 两条不显示的连线，只为把分工框排到闭环下方
  ledger ~~~ owner
  ledger ~~~ gpt
```
