# 清理独立判断：49a1aa26 → 5143f12b

冻结时刻：2026-12-03 14:46 UTC / 23:46 JST。冻结工程：`bf49c2d0289faf9b133043571f0c9f0e344c8a52`。

本判断先读 AGENTS、SOP、ROLES_SCOREBOARD、docs/GPT_REVIEW、源代码和 Main 指向原账的现场摘要，尚未读取 Claude #949 的 7381709022、7381725347。根席转来上轮 GPT 的「轮换忽略 PENDING_RETRY」线索；本席用实际源码与 SQLite 重做，不将上轮二态模型当实证。没有 Hub/Mini 现场权限，不把 Git 结论冒充实际加载或生产丢失。

## 独立结论

1. **不是所有旧件一律等 Mini ACK 才可退，也不是 ACK 一到就全部可删。** SOP 总则5 / S28 按实际消费者区分：独有真实账、失败分母、必要原证、运行件与上一可运行恢复件保留；无消费者的冗余包副本可先退。ACK 仅证明传输前缀获得持久处置，处置可以是 `REPLAY_PENDING`；Mini 后续回放仍会读冻结旧包源码、manifest、params、配置、evidence 与 prepared 原件。因此 ACK 不是 Mini 旧研究包删除充分条件。
2. **没有观察到当前自动清理器会仅因旧回合 STOPPED/三次 ROUND_CLOSED 就删除这只 LIVE 包。** `retire_one_unreferenced` 只对 VERIFIED 且 TEST verdict 的未引用包运行，历史 `runs` 任意状态、旧包目录、选中或恢复引用均保护；只是把内联 archive 移到校验过的 recovery 后置空，保身份与原记录，声明物理回收0。`Feedback` 明确无删除路径，ACK 后仍保 events/sources/ACK transport。49a1aa26 是否有现场脚本另行删，未取到，UNKNOWN。
3. **存在可复现的交接缺口：最终反馈投递真实落库失败，轮换仍可退休原观察者。** `native_test_rotation.consider` 在停止旧 Worker、最终对账后调用 `persist_feedback_snapshot`，但不检查返回；投递函数将异常转成 `PENDING_RETRY` 并把快照留在旧包 `control/feedback_pending_v1.json`。默认重试只读取本次 `record.package_sha256` 目录。后继的正常投递不扫旧 pending。缺口是“失败后无人自动重试的可能性”，本席未证今晚三条实际丢失，也未证明所有别处恢复入口不存在。
4. **立即必要的现场核验只有这三条旧事件的链条，不必冻结无关清理或等待所有历史结清。** Main 取 full package/run/trade identities；查 Hub 原 outbox 三条事件与 source body；查旧 pending 与 `.error.json`；查 Mini 原 page、每条 reception/disposition 和 ACK request/receipt。若 Hub 已持久保存完整 source，反馈投递本身不再依赖旧 archive；但原账和可能的恢复/回放仍各有独立保留理由。

## 可复跑实证

命令：`python cleanup/repro_pending_rotation.py`。产物：`cleanup/repro_pending_rotation_results.json`。

它直接调用冻结 `Consumer._authoritative`、`collect_native`、`Feedback.publish`、`persist_feedback_snapshot` 和 `native_test_rotation.consider`；用临时 SQLite 原表构造3笔平仓，以真实 `BEGIN IMMEDIATE` 锁住 intake。

| 实验点 | 实测 |
|---|---|
| 原 final publish | `SQLITE_BUSY`，返回 `PENDING_RETRY`，原快照 retained=true |
| 同一 `consider` 后 | 原 runs=STOPPED、phase=SELECTED、后继配置已选择；event表0条 |
| 释放锁后仅投递后继 | PERSISTED，但 persisted=0；旧 pending 原字节未改；event表仍0条 |
| 显式调用原 record 重试 | event表3条，旧 pending 删除 |
| 原 record 再重试 | duplicates=3，总条数仍3 |

这是实际函数/SQLite集成反例，不是现场或真实 Freqtrade 引擎实验。策略选择、OS/systemd停止、运行准备、账户刷新和行情用隔离替身；未向网络发单，未触碰生产。错误路径和持久边界未 mock。结果恰好表明原件保全允许恢复，不能说已丢不可恢复。

## 实际依赖与清退表

| 对象 | 当前消费者或保留义务 | 最早可退条件 / 必须保留 |
|---|---|---|
| Hub 已收旧 ZIP / `packages.archive` 的额外副本 | 再准备/恢复/验签可能读 archive；当前 feedback publish 从已准备 run+snapshot 输入 | 实际下游均迁出且有上一可运行恢复件/必要独有原证。不要把 archive 清理扩大成删 `packages` 身份行。现自动 TEST 周转不适用旧 LIVE run |
| Hub 旧 `input/` / `binding.json` | `_authoritative` 每次回放都会 `_check_prepared` 复核策略/配置/原输入；`collect_native` 绑定实际 writer | 旧 pending 已实际落 Hub durable source 或等价原路径恢复已证，所有采用/恢复消费者迁出；若属唯一上一可运行恢复件仍保留 |
| Hub 旧 `state/`、交易 SQLite及 WAL、账户账、订单/成交/费用原件 | 原 final snapshot 重建，真实交易审计、对账、必要恢复 | 真实账不是垃圾。可迁保管位置并读回、更新引用，不能以 ACK 为删除许可；不能删当前账户权益历史高点/原订单身份 |
| Hub `control/feedback_pending_v1.json` 与 error | 未入库原件、原record重试，定位失败 | 确认对应event/source已完整入库并幂等回读后由原投递路径清掉 pending；错误原件按事件必要性保留。留 pending 不等于已有常驻消费者 |
| Hub `research_feedback_{sources,events,ack,ack_transports}_v1` | 签名 GET、详情投影、幂等 ACK、回执重试 | 当前实现无删路径；ACK仅推进游标。不要把这些表当“旧包缓存”删除 |
| Mini 原 page / `feedback_records_v1` / 处置 / 签名ACK请求回执 | 本地持久去重、ACK恢复、后继回放、反馈→决定→子任务链 | 保持现持久结构；迁移须完整引用读回；NO_CHANGE也需保处置 |
| Mini旧研究 `packages/<...>`、冻结 replay rule、prepared/config/data | `_nr_replay_source`、普通 bar replay、诊断后继；可能 ACK 后仍 `REPLAY_PENDING` | 要核这只包实际 rule/status/子任务的文件引用；回放与后继未完不能仅凭 ACK 删。无实际消费者的压缩副本可单退 |
| Mini 原 package/result outbox与回执 | UNKNOWN发送先按原 digest查 receipt；原请求重传；`_archive_identity`校包 | 待发送/UNKNOWN/恢复引用保留。已确认且无消费者的冗余 archive 可退；包身份/失败分母/必要证明保留 |
| 历史公钥 | `Feedback.key` 验 ACK，`package_receipt` 重验旧 manifest；历史验签消费者 | 按仍有消费者保留，不随过期包一并撤删。换钥依S13，不复活旧授权 |
| 旧服务/触发器、无用日志/拷贝 | 先查真实进程、unit/cgroup、引用 | 新件已采用且消费者迁出后停旧触发器，移除冗余。23:42原Worker/cgroup退出已被 Main 摘要报告；摘要不覆盖整个旧目录用途 |

## 清退顺序、责任与核对

1. **Main 本机**沿原账2342/2343/2345取精确身份、已加载版本与唯一新写者；复用已证平仓/停止结果，变动字段动态读。云审不碰生产、不发起第二个写者。
2. **Main 核 Hub**三条事件→source完整字节及hash→旧 pending/error。若缺，沿旧 authoritative record + 原输入/DB恢复，确认三条入库一次且无冲突；保原run身份，不能用新run冒旧反馈。
3. **Mini 原常驻消费者，Main核读回**三条原 page→per-key DURABLY_DISPOSED→具体decision（含NO_CHANGE或REPLAY_PENDING）→已持久签名ACK→Hub回执→Mini confirm。分报已入库、已处置、已ACK、回放/后继已完成；不把三笔成交计为研究效果。
4. **Main按对象清单退旧**：先迁需要保留的独有原证/上一恢复件并读回；逐对象检查选择引用、run记录、正在/待跑子任务、安装清单、挂载、outbox/重试路径；停旧触发器，再删已无消费者的冗余副本。不要为了让清理器放行先删历史runs行。
5. **非施工者**绑定实际采用版本，核迁移后原三条可读、幂等与回执可核、当前写者不受影响。分别报逻辑字节、同盘df、进程/RAM；不新增通用审批、不要求双机核同或历史全部结清。

## 推翻条件

- 若能给出冻结版本实际加载入口在后继运行时自动枚举并重放退休旧run pending的代码与同样SQL锁实验，本“后继不自动恢复”结论缩限或撤回。
- 若旧三条 Hub event/source、Mini per-key处置和精确ACK request/receipt齐全，撤销“此三条当前缺证”，但不撤销通用失败路径反例。
- 若现场待删旧 archive 是唯一可运行恢复件、唯一冻结研究源或原证，撤销该副本可清资格；若消费者已移出且必要原证另存读回，则不因未ACK或旧历史未结清继续拦它。
- 若 Main 提供当前其他清理实现会在STOPPED/ACK后删交易库、outbox、pending、必要公钥或唯一恢复件，应将“未观察到自动提前删”重开为具体缺陷。
- 若 Mini ACK 的实际已加载协议比本冻结版本更强，强制回放/子任务完成才ACK，需绑定该加载版本重核；本冻结源码允许REPLAY_PENDING通过持久检查。

## 引用

- [规则S7/S17/S28/S31/S32](https://github.com/aba415319ming/quant-fabric/blob/bf49c2d0289faf9b133043571f0c9f0e344c8a52/SOP.md)
- [轮换 final投递与selection提交](https://github.com/aba415319ming/quant-fabric/blob/bf49c2d0289faf9b133043571f0c9f0e344c8a52/executor/native_test_rotation.py#L909-L961)
- [同包pending重试与PENDING_RETRY](https://github.com/aba415319ming/quant-fabric/blob/bf49c2d0289faf9b133043571f0c9f0e344c8a52/executor/read_delivery_v1.py#L173-L264)
- [Hub durable source/events与ACK](https://github.com/aba415319ming/quant-fabric/blob/bf49c2d0289faf9b133043571f0c9f0e344c8a52/executor/feedback_v1.py#L547-L967)
- [包周转保护所有run引用](https://github.com/aba415319ming/quant-fabric/blob/bf49c2d0289faf9b133043571f0c9f0e344c8a52/executor/rejected_retention_v1.py#L733-L850)
- [Mini持久处置和ACK](https://github.com/aba415319ming/quant-fabric/blob/bf49c2d0289faf9b133043571f0c9f0e344c8a52/core/producer/consume_feedback.py#L1383-L1596)
- [Mini旧包原文回放消费者](https://github.com/aba415319ming/quant-fabric/blob/bf49c2d0289faf9b133043571f0c9f0e344c8a52/core/producer/consume_feedback.py#L1734-L1782)
- [Main原账2342摘要](https://github.com/aba415319ming/quant-fabric/issues/949#issuecomment-7380189981)、[2343摘要](https://github.com/aba415319ming/quant-fabric/issues/949#issuecomment-7380457310)、[2345摘要](https://github.com/aba415319ming/quant-fabric/issues/949#issuecomment-7381487902)：只指向原账，不是本席直接读取现场原件；本席未获三条反馈与ACK原件。
