# quant-fabric

## 系统做什么

Mini研究候选，Hub按冻结规则执行、风控、对账并保存成交反馈；Mini主动取回反馈，决定并实跑后继。目标是持续积累可信的成本后经济优势，按净结果、改进后效和实际自治分别评价。

## 现在状态

业务事实与首断点看[02当前](https://drive.google.com/file/d/1qsrLm6tpgKmN-vxbxAIKIu2fqib5U1bl/view)，施工进度看[Main施工队列#233](https://github.com/aba415319ming/quant-fabric/issues/233)，互督原件看[#228](https://github.com/aba415319ming/quant-fabric/issues/228)。缺证写UNKNOWN，源码合入、现场加载与业务结果分开记录。

## 谁做什么

```mermaid
flowchart LR
  mini[Mini研究程序] -->|签名HTTPS结果与策略| hub[Hub规则执行与对账]
  mini -->|签名GET游标及持久处置后ACK| hub
  hub -->|持久反馈页| mini
  codex[施工Codex] -.维护.-> mini
  codex -.维护.-> hub
  claude[审计Claude] -.只读审计.-> codex
  hermes[见证Hermes] -.巡查与日报.-> hub
  dot[守望dot] -.活性守望.-> codex
```

工程从[AGENTS](AGENTS.md)续接；规则读[根SOP](SOP.md)，分工见[职责](ROLES_SCOREBOARD.md)，运行关系见[流水线](PIPELINE.md)。[明山的世界观与项目治理原文](SOP.md#sop)。

| 文件夹 | 用途 |
| --- | --- |
| `.github` | 本机检查对应的GitHub工作流和协作设置 |
| `core` | 研究循环、结果账与反馈决定的公共能力 |
| `deploy` | 固定发布清单和节点安装定义 |
| `docs` | 工程导航、规则解释与可复用手册 |
| `executor` | Hub策略执行、风控、对账与恢复 |
| `fixtures` | 必要的最小合同样例 |
| `governance` | 合入和规则检查的配置 |
| `producer` | Mini研究节点配置和研究模板 |
| `runtime` | 节点启动、报告和安装所需运行源 |
| `schemas` | 结果、策略、反馈等数据合同 |
| `tests` | 与现役功能相对应的验证 |
| `third_party` | 发布所需的固定第三方依赖材料 |
| `tools` | 构建、检查、研究与维护工具 |
