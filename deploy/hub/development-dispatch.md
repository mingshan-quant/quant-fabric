# 前向开发收据的自动衔接（#1239）

这个候选服务只负责从已验签提名到开发最小额收据。原独立入口继续负责登记与手动核验。准备、修订、Worker 采纳及交易各按原程序取证。收到文件不能推断这些阶段通过，经济资格保持 `NOT_GRANTED`。

## 采用边界

1. Main 核对仓内合入、另一家族对完整组合及实际发布器制品和依赖的 GO、必要 CI 及现役授权。沿 [原发布器约定](../README.md) 读回实际 `check`、清单、执行源和金融源。自动路径依赖 #1302 的签包提名绑定。旧发布器、单个模块的复核和临时配置均不足以启用。核已装 `/usr/local/sbin/qf-live-development` 的摘要和原选择锁。发布器目录和准备器目录分开核。
2. 复核 `runtime/hub/qf_development_dispatch.py` 和同目录下的 [服务定义](qf-development-dispatch.service)。脚本安装目标为 `/usr/local/sbin/qf-development-dispatch`，解释器沿用 Hub API 虚拟环境。定义以 root 身份运行独立短进程，120 秒后重启，最长运行 45 秒。只部署一份。不得另加 cron 或在账户进程中运行。安装前确认实际命令路径、systemd 隔离、TLS 保管隔离、原告警消费者及现役选择锁均可用，保全旧件、在途及失败账。
3. 由 Main 在受保护的 `09_configs/research_executor_v1/live_development_dispatch.json` 写入已审策略，三个字段均必填。文件和父目录须由 root 保管，组及其他人不可写。配置变更与发布选择须共用原选择锁。未复核不得启用，仓库不提供已启用配置。

| 字段 | 取值 |
|---|---|
| `schema` | `qf.forward-development-dispatch.v1` |
| `publisher_manifest_sha256` | 本次已审发布器完整清单的 SHA-256，必须与实际选中清单一致 |
| `denied` | 已核的额外否决摘要数组，覆盖包、提名、冻结、登记或评估。原 [#1167 否决](https://github.com/quant-fabric-labs/quant-fabric/issues/1167#issuecomment-7605137900) 固定保留 |

## 运行与核回

- 只看 `VERIFIED`、未到期、`test=true` 的 `development-` 提名和 `QFForward` 前向全池策略。要求 2026.11 原冻结及同毫秒已实现回撤对照。存在原请求时按摘要读取。缺请求时，仅当原登记、评估、策略、四文件和签包截止组成的规范字节精确命中提名时才继续。签包缩短有效期时不能猜原截止。
- 每次最多调用一次原保管发布器。受保护原件、TLS 隔离、状态、否决和原运行均在发布前核对，原程序复验签包、诊断、经济判据与配置。已存在的收据只比对，出现冲突、已知收据丢失或已有运行时保留原身份。
- `/var/lib/qf-development-dispatch/dispatch.sqlite3` 由 root 独占。`progress` 保存各包重试时刻，首轮失败后等 120 秒，逐次加倍，上限 3600 秒。`events` 按状态变化追加，保留失败与恢复。读服务 journal 及原事件账，分别核失败、恢复、投递和接收。写 journal 不证明外部送达。服务自身启动失败查 systemd 单元日志。
- 验收要读回同一包的首次自动发布事件、收据摘要及原件、唯一 PREPARED、实际修订、首个 Worker 消费和原资格。另核监督与对账节奏。没有合格候选时不造收据。
- 回退先停被采用的这个独立服务并核进程已退。核对原文件及 `events`，保留已发布的原件和重试账。未确认结果时先查原身份。不得重派、删除或替换收据，也不得用回退脚本改变实盘开关、仓位或旧发布入口。已被下游消费的状态沿其已审恢复路径处理。
