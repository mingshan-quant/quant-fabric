# quant-fabric

## 系统做什么

Mini研究候选，Hub按冻结规则执行、风控、对账并保存成交反馈；Mini主动取回反馈，决定并实跑后继。目标是持续积累可信的成本后经济优势，按净结果、改进后效和实际自治分别评价。

## 现在状态

事实读节点原账并带观测时刻；实际运行读节点加载的tag与配置；工程源与拟采用规则在Git；当前任务看[施工队列#233](https://github.com/aba415319ming/quant-fabric/issues/233)，互督由该队列顶部的现役入口定位。授权查[明山最新原话](https://drive.google.com/drive/folders/1wdRiIE_6JuX11L4tEW72pMBI0QxcN-Cn)；历史原因看[项目精要](https://drive.google.com/file/d/1VYAe6GUlAPjjma-3LfloA9OFZyt1HxuB/view)及[经验与沿革](https://drive.google.com/file/d/1ywzmGtVeIOKkNcM9x5lkdovsGlawJF_j/view)。缺证写UNKNOWN，修改、测试、采用与业务后效分开。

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

| 文件夹 | 用途 | 谁在用 |
| --- | --- | --- |
| `core` | 研究循环、结果账与反馈决定的公共能力 | Mini研究程序、研究工具 |
| `deploy` | 依赖来源、systemd入口与部署恢复定义 | 安装、服务启动与恢复工具 |
| `docs` | 工程、历史与重建导航 | 工程入口、维护与审查人员 |
| `executor` | Hub策略执行、风控、对账与恢复 | Hub执行、API与反馈程序 |
| `fixtures` | 历史源码路径负例 | 合同检查与测试 |
| `governance` | 仓库预算、发布约束与历史基线 | 维护人员、仓库检查与发布工具 |
| `producer` | Mini节点入口、研究配置与反馈传输 | Mini研究、模拟交易与备份程序 |
| `runtime` | Hub API、报告及工程运行源 | Hub API、日报与巡查程序 |
| `schemas` | Hub任务、交付与研究身份数据合同 | 配置、协议检查程序与测试 |
| `tests` | 与现役功能相对应的验证 | 本机验证与代码审查 |
| `third_party` | Freqtrade许可、依赖与项目补丁 | 引擎准备与构建工具 |
| `tools` | 构建、检查、研究与维护工具 | 安装、构建、检查与维护流程 |
