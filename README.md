# quant-fabric

## 系统做什么

Mac mini研究、评价并签包，Hub按规则执行币安U本位合约并回传成交与费用；反馈驱动后继研究的贯通程度以施工队列和节点回执为准。目标与共同边界读[总则](SOP.md#总则)。

## 查当前状态

事实读节点原账并带观测时刻；实际运行读节点加载的tag与配置；工程源与拟采用规则在Git；当前任务看[施工队列#233](https://github.com/aba415319ming/quant-fabric/issues/233)，互督由该队列顶部的现役入口定位。目标与现行授权读[根SOP](SOP.md)，新增指令核对应来源；历史原因看[项目精要](https://drive.google.com/file/d/1VYAe6GUlAPjjma-3LfloA9OFZyt1HxuB/view)及[经验与沿革](https://drive.google.com/file/d/1ywzmGtVeIOKkNcM9x5lkdovsGlawJF_j/view)。缺证写UNKNOWN，修改、测试、采用与业务后效分开。

## 谁做什么

```mermaid
flowchart LR
  owner[明山：目标与授权] -.-> main
  subgraph M[Mac mini 研究机]
    data[数据：点时K线、资金费、标记价] --> gen[出题：按块生成、去重，块READY绑定成员清单] --> coarse[粗筛：整块批量] --> fine[细测：完整回放与留出窗] --> frozen[冻结未签包] --> paper[同包纸盘就绪] --> sign[签名策略包]
    ledger[(Mini原账：按块登记、逐题结果、失败保留)]
    coarse -->|结果| ledger
    fine -->|结果| ledger
    ledger -->|去重、存活率、实测成本| gen
    frozen -->|合格冻结候选，与首次最小额并行| fwd[前向对照：与在役同窗比较]
    fwd -->|加码、替换、退役的证据| ledger
    fb[反馈消费] -->|持久处置| ledger
  end
  sign -->|签名HTTPS| hub[Hub：验签、规则实盘、风控对账]
  fb -->|签名GET游标| hub
  hub -->|原反馈页：成交、费用、资金费| fb
  fb -->|持久处置后ACK| hub
  main[Main：Mini上Codex，施工、合入、现场采用] -.维护.-> M
  main -.维护.-> hub
  local[本机Claude：Main按需调用] -.代码审查.-> main
  local -.只读现场核证.-> M
  local -.只读现场核证.-> hub
  gpt[GPT：复核、供题、写域内PR] -.原件互审.-> main
  cloud[云端Claude：独立审计，每3小时] -.原件互审.-> main
  hermes[Hermes：Hub巡查与日报] -.-> hub
  dot[dot：各席活性守望] -.-> main
```

上图画的是规则链路，不代表各段已经接线。各层放行规则与中筛何时启用见[流水线](PIPELINE.md)；首次最小额与前向并行，加码和替换看前向对照（SOP S24/S25）；产量目标见[流水线第5节](PIPELINE.md#5-变更与每轮验收)，现在卡在哪一层看[#233](https://github.com/aba415319ming/quant-fabric/issues/233)顶部。工程从[AGENTS](AGENTS.md)续接；规则读[根SOP](SOP.md)，分工见[职责](ROLES_SCOREBOARD.md)。各席互审具体改动与结论，范围以职责为准；不增GPT放行或现场权限。

| 文件夹 | 用途 | 谁在用 |
| --- | --- | --- |
| `core` | 研究循环、结果账与反馈决定的公共能力 | Mini研究程序、研究工具 |
| `deploy` | 依赖来源、systemd入口与部署恢复定义 | 安装、服务启动与恢复工具 |
| `docs` | 工程、历史与重建导航 | 工程入口、维护与审查人员 |
| `executor` | Hub策略执行、风控、对账与恢复 | Hub执行、API与反馈程序 |
| `governance` | 仓库文件预算策略 | 维护人员与仓库检查工具 |
| `producer` | Mini节点入口、研究配置与反馈传输 | Mini研究、模拟交易与备份程序 |
| `runtime` | Hub API、报告及工程运行源 | Hub API、日报与巡查程序 |
| `schemas` | Hub任务、交付与研究身份数据合同 | 配置、协议检查程序与测试 |
| `tests` | 与现役功能相对应的验证 | 本机验证与代码审查 |
| `third_party` | Freqtrade许可、依赖与项目补丁 | 引擎准备与构建工具 |
| `tools` | 构建、检查、研究与维护工具 | 安装、构建、检查与维护流程 |
