# Mini研究 → Hub接口

职责、交易权限与资格以[AGENTS](../../AGENTS.md)第〇、②章与[宪法](../../AGENTS.md#宪法)为准，研究站点的操作步骤暂见[流水线](../../PIPELINE.md)；业务状态沿[AGENTS入口](../../AGENTS.md)查原件。源码、安装、实际加载和业务后效分证，本文不维护动态发布索引。

## 运行与身份

Mac mini复用Core单一队列、[loop](../../qf/research/loop.py)与[runner](../../qf/research/runner/research_item.py)；Hub独立负责收件、行情、执行风控、对账及反馈，Hub不反连Mini。现役原生入口由[macOS宿主](../../qf/runtime/mini/resident_host.py)管理容器内的[node_runtime_v1.py](../../qf/runtime/mini/node_runtime_v1.py)，运行根为`/qf/runtime`，研究身份为`research-01`。官方Freqtrade版本、平台、解释器与镜像绑定见其`LOCAL_ENGINES`，按实际`engine_image`取对应配置；源码清单、输入与实际加载绑定见[runtime_context_v1.py](../../qf/research/runtime_context_v1.py)，不从旧安装声明推定现场状态。

身份登记与运行签名键须匹配原`handoff/HANDOFF.json`公钥；私钥不随源码或策略包交给Hub。原任务、去重、lease/outbox、研究账、反馈游标、真实交易和失败原件按SOP保全。

## 签名上行与反馈

| 业务 | 现有入口与实现 |
|---|---|
| 完整策略包 | 签名HTTPS `POST /api/research/package`；[pack_new.package](../../qf/runtime/mini/pack_new.py)生成包，[native_cycle](../../qf/runtime/mini/refresh_hub_status.py)负责原生收件查询和上行 |
| 逐候选轻量结果 | 签名HTTPS `POST /api/research/result`；[result_delivery](../../qf/runtime/mini/result_delivery.py)保原裁决、结果hash及Mini原件引用，重结果留Mini |
| 成交反馈 | 签名GET `/api/research/feedback/<after>/<limit>`；[consume_feedback](../../qf/research/consume_feedback.py)持久接收和处置后，签名POST `/api/research/feedback/ack`确认；请求与游标由[native_cycle](../../qf/runtime/mini/refresh_hub_status.py)管理 |

恢复先查原回执，再处理持久反馈/ACK与原outbox；未知保原件并有界退避，不重算研究替代原请求。接收、处置、ACK、后继决定与实跑分别记账；研究KEEP、验签或TEST不自动授予经济资格。

## 包、兼容与容量

完整ZIP为`strategy.py`、`params.json`、`config_fragment.json`、`evidence.json`、`manifest.json`五件；manifest绑定前四件的原字节bytes/hash。参数、币种、周期及引擎证据由冻结候选与[打包实现](../../qf/runtime/mini/pack_new.py)生成，执行规则归SOP。

[签名合同](../../qf/data/contracts/signed_wire_v1.py)及[固定向量](../../qf/data/contracts/contract_vectors_v1.json)保规范JSON子集和Ed25519语义：去`signature`后的规范manifest用于签名及幂等hash，evidence按原字节绑定。同身份重传返回原回执；旧包、REJECTED、ACK、版本及研究分母不倒改，内容变更另签前向版本。历史引擎值保原值，不改写成当前runner版本；兼容读取不等于重新采用。

轻量结果开关及容量取Mini已冻结的`freeze/result_delivery.json`，由[result_delivery._capacity/_budget](../../qf/runtime/mini/result_delivery.py)读取；Hub容量对象见[research_result_v1.Capacity](../../qf/ledger/research_result_v1.py)。核对`results`、`transports`、`logical_bytes`、`full_retained_bytes`、`physical_bytes`、`write_reserve_bytes`及`backup_paths`和两端采用回执；逻辑量、DB/索引/WAL与备份物理量分报。当前数值以已采用配置为准，兼容分支的回退常量不代现役容量，缺证写UNKNOWN。

## 历史边界

旧接口仅按[历史取证](../HISTORY.md)定位固定版本，不作为Mini原生运行前置，不恢复旧循环或守卫。
