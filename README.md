# quant-fabric

## 系统做什么

Mac mini研究、评价并签包，Hub按规则执行币安U本位合约并回传成交与费用；反馈驱动后继研究的贯通程度以施工队列和节点回执为准。目标与共同边界读[总则](SOP.md#总则)。

## 查当前状态

事实读节点原账并带观测时刻；实际运行读节点加载的tag与配置；工程源与拟采用规则在Git；当前任务看[施工队列#233](https://github.com/aba415319ming/quant-fabric/issues/233)，互督由该队列顶部的现役入口定位。目标与现行授权读[根SOP](SOP.md)，新增指令核对应来源；历史原因看[项目精要](https://drive.google.com/file/d/1VYAe6GUlAPjjma-3LfloA9OFZyt1HxuB/view)及[经验与沿革](https://drive.google.com/file/d/1ywzmGtVeIOKkNcM9x5lkdovsGlawJF_j/view)。缺证写UNKNOWN，修改、测试、采用与业务后效分开。

## 谁做什么

```mermaid
flowchart LR
  mini[Mini研究程序] -->|签名HTTPS结果与策略| hub[Hub规则执行与对账]
  mini -->|签名GET游标及持久处置后ACK| hub
  hub -->|持久反馈页| mini
  codex[施工Codex] -.维护.-> mini
  codex -.维护.-> hub
  claude[审计Claude] -.代码与现场核证.-> mini
  claude -.代码与现场核证.-> hub
  gpt[独立审议GPT] -.原件互审.-> codex
  hermes[见证Hermes] -.巡查与日报.-> hub
  dot[守望dot] -.活性守望.-> codex
```

工程从[AGENTS](AGENTS.md)续接；规则读[根SOP](SOP.md)，分工见[职责](ROLES_SCOREBOARD.md)，运行关系见[流水线](PIPELINE.md)。各席互审具体改动与结论，范围以职责为准；不增GPT放行或现场权限。

| 文件夹 | 用途 | 谁在用 |
| --- | --- | --- |
| `core` | 研究循环、结果账与反馈决定的公共能力 | Mini研究程序、研究工具 |
| `deploy` | 依赖来源、systemd入口与部署恢复定义 | 安装、服务启动与恢复工具 |
| `docs` | 工程、历史与重建导航 | 工程入口、维护与审查人员 |
| `executor` | Hub策略执行、风控、对账与恢复 | Hub执行、API与反馈程序 |
| `governance` | 仓库预算、发布约束与历史基线 | 维护人员、仓库检查与发布工具 |
| `producer` | Mini节点入口、研究配置与反馈传输 | Mini研究、模拟交易与备份程序 |
| `runtime` | Hub API、报告及工程运行源 | Hub API、日报与巡查程序 |
| `schemas` | Hub任务、交付与研究身份数据合同 | 配置、协议检查程序与测试 |
| `tests` | 与现役功能相对应的验证 | 本机验证与代码审查 |
| `third_party` | Freqtrade许可、依赖与项目补丁 | 引擎准备与构建工具 |
| `tools` | 构建、检查、研究与维护工具 | 安装、构建、检查与维护流程 |
