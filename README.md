# quant-fabric

## 系统做什么

Mac mini研究、评价并签包，Hub按规则执行币安U本位合约并回传成交与费用；反馈驱动后继研究的贯通程度以施工队列和节点回执为准。目标与授权读[GOALS](GOALS.md)，执行沿[SOP](SOP.md)。

## 查状态与发起工作

事实读节点原账并带观测时刻；实际运行读节点加载的tag与配置；工程源与拟采用规则在Git；当前任务看[施工队列#233](https://github.com/quant-fabric-labs/quant-fabric/issues/233)，互督由该队列顶部的现役入口定位。目标与现行授权读[GOALS](GOALS.md)，新增指令核对应来源；历史原因沿[历史取证](docs/HISTORY.md)与对应原项定位。缺证写UNKNOWN，修改、测试、采用与业务后效分开。

明山可用自然话说明要的结果；有期限、授权变更或人工暂停时明确指出。报异常时附现象、设备、发生时刻、已做动作与是否恢复，截图按需。技术建议依[总则](SOP.md#总则)检验；AI按[AGENTS](AGENTS.md)接续原项并直接协作，进度回原队列，确需本人时写明具体操作。

明山按[启动提示](agents/OPERATIONS.md#启动提示)唤起任一席位，也可直接描述本次目标。

## 谁做什么

![系统总图：Mac mini 研究到 Hub 实盘再回到研究的闭环，以及各席分工](docs/overview.svg)

图源与修改方法见 [docs/overview.md](docs/overview.md)。

实际接线由节点回执和 [#233](https://github.com/quant-fabric-labs/quant-fabric/issues/233) 逐段核验。首次最小额、前向对照和加码条件见[执行细则](SOP.md)的 S24/S25，研究供给和验证顺序见[流水线](PIPELINE.md)。

## 目录边界

[席位、领取和独立复核](agents/OPERATIONS.md)归 `agents/`，[目标与量法](GOALS.md)归根目录。受保护 base 定义 `gate/` 的测试入口及审查分级。业务收敛按实际消费者进行，目标目录的职责如下。

| 目标目录 | 边界与当前入口 |
| --- | --- |
| `research/` | 发现、出题、粗筛、细筛、核验。当前由 [producer](producer/INTERFACE.md) 和 [core](core/README.md) 接续。 |
| `portfolio/` | 组合、风险分配、目标仓位、资金管理。当前随已加载策略与分配入口生效。 |
| `execution/` | 下单、管仓、对账和恢复。当前入口在 `executor/` 和 `runtime/hub/`。 |
| `feedback/` | 实际费用、成交及研究迭代。当前由 `runtime/hub/` 发布并由 `producer/`、`core/` 持久处置。 |
| `contracts/` | 跨部件接口和版本契约。现有文件在 `schemas/` 与各实际协议入口。 |
| `ops/` | 部署与运维。当前参见 [部署](deploy/README.md) 和 [恢复](docs/REBUILD.md)。 |
| `tests/` | 跨部件联调及当前实现的验证。 |

现行工程说明、运行入口和恢复方法从 [docs](docs/ENGINEERING_CORE.md)、[部署](deploy/README.md)及[工程工具](tools/cloud/README.md)取。仓库文件预算在 `governance/`，Freqtrade 依赖与补丁在 `third_party/`。
