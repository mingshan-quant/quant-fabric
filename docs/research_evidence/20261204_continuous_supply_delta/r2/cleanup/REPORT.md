# 固定规则池清退与带仓升级：R2 原码核查

## 结论

**支持新规则池采用后立即清掉失去消费者的旧触发器、旧执行副本与缓存；无依赖垃圾可与新引擎工作并行先清。当前冻结源码不支持先删除原单写者的运行/管仓/恢复闭包，也不支持把所有升级都宣传为零中断热升级。**

本轮找到一个新增持续供给缺口：**规则 A 已过期且仍需按原规则管仓时，更新池纳入 B 无法同时原样保留 A；从新 revision 删除 A 又会将其旧目标贡献归零。** 已用 #1064 冻结原函数复现，供原施工者处理；未声称现场已发生交易或强平。

源码冻结：main `9dccc67eb6a1c9c239f5603a0ecebe6059c5237e`；首轮 #1064 `94b25b822461b875253eb9ea39634a8f5d076861`；本轮最后一次有界续验固定到 `7f9bc6e49d530c0870bcef159f66b0466bb6771f`，不再追头。两版最小反例均实跑复现，7f9 还实际经过新增的 validation_weights 分支。本席未施工该候选、未连接 Hub/Mini、未读取密钥、未执行生产删除。源文件均经 Git blob 校同，列表见 `source_manifest.json`、`candidate_manifest.json`、`candidate_latest_manifest.json`。现场安装、加载、进程及资源数由 Main 原回证负责；本报告不把 Git 文件或 root 转述当成现场事实。独判次序及收到 root 摘要的边界见 `INDEPENDENT_FREEZE.md`。

## 1. “旧包”不等于旧 CPU/RAM

`LiveAccountRoot._stage_rule_sources/_stage_rule_input_file` 把策略、参数、配置写成内容寻址 blob，把 revision 写成 JSON；这些操作没有为每个包起进程。`WorkerPermit.iter_live_rule_payloads/verified_rule_members` 在原 Worker 中按成员流读这些 bytes；`LiveRuleEvaluator._signals` 在同一进程内临时构造策略并计算信号。因此包数、目录大小、MemoryMax 都不能当作 CPU/RSS 实测。

反面也不能过推：策略模块加载、数据帧、当前规则求值会消耗内存和 CPU，模块缓存是否残留、旧进程是否仍驻留要以实际 PID/出生标识、cgroup/映射、托管触发器和采样为证。只删磁盘副本未必释放 RSS；仍被挂载或打开的文件也未必立即释放同盘空间。

最小资源回报分四列即可：删除的逻辑字节、同一文件系统 df 变化、停掉的实际旧进程/触发器、相关 RSS/CPU 变化。没有采样就记 UNKNOWN，不把静态文件删减算作内存释放。

## 2. 实际消费者与可删边界

| 对象 | 冻结源码中的实际消费者 | 本项判断 |
|---|---|---|
| 当前 writer 的 `input/`、prepared record、执行 release、bootstrap、配置和状态挂载 | `Consumer._authoritative → _check_prepared` 检查策略/参数/配置；`NativeSupervisor.plan/start_or_resume` 检查发布闭包、挂载与源码 pin | 新规则池沿用同一 writer，采用后也不能整目录删除。只有相应消费者迁出后退旧副本 |
| 当前 `trades.live.sqlite`、`entry_attempts.sqlite3`、consumer 订单/预留账 | `LiveAccountRoot.full_scope` 对原挂单和原请求对账；`WireJournal.create_once/recover` 使用原 client ID、wire、seed、返回状态 | 持仓、部分成交和 UNKNOWN 的唯一原件保留；重启也不换新 ID 补发。盘上 STOPPED 标签不消除这些职责 |
| 历史 TEST 同账户执行账及 `state.ext4` | `account_state_packages` 包含同账户非 PREPARED 的旧 run；`native_recovery_v1.verify_restored_mounts` 读其 image/挂载；TEST `NativeAccountRoot.full_scope` 读旧账累积权益 | 这是一个具体历史恢复消费者，不能据“旧/STOPPED”整删。此结论不扩大为每个历史 LIVE 目录永远必留；逐对象核实际分支 |
| 已发布 `rule-revisions/*.json` | `WorkerPermit.live_rule_inputs` 从当前 revision 回溯到持久 cursor，逐个读 `previous_revision_sha256` | 保留当前及实际未追平 cursor 所需链；若上一恢复件可能从更旧 cursor 恢复，也保该恢复闭包。追平且无恢复消费者的旧 JSON 可退出，不要求全库永留 |
| `rule-sources/*.blob` | 当前有效成员经 `verified_rule_members` 读；已过期但有贡献的 `live_rule_exit_only_packages` 仍由 evaluator 读原退出信号 | 活跃规则、旧仓退出规则和已选恢复件需要的 blob 保留；无此消费者的重复/孤立 blob 可清。删成员改变策略目标，不能以磁盘 GC 代替退役决定 |
| 未选中的静态 PREPARED/暂存目录 | 仅被后续选择、重试或计划引用时才是现消费者；`_verified_live_selection` 会校验 prepared input | 从当前候选/重试/恢复引用迁出即可按件退旧；不必等全部旧包或全部反馈 ACK。若残留自动选择仍会指向它，先同步撤该引用 |
| intake `packages.archive` 与 `payload_retirements` 对应 recovery ZIP | `_verified_package` 在 archive 为空时调用 `read_retired_payload`；`retention_usage` 还校每一条登记 recovery 文件 | 当前被登记的归档 ZIP 不是任意缓存；裸删会触发 `retention_backup_missing/hash`。仅对应有消费者的原件保留，清理无关对象可并行；若需退此记录，消费者/元数据迁移一起完成 |
| 反馈待发原件、source/event/ACK 身份 | `persist_feedback_snapshot` 失败时保当前 run 的 `control/feedback_pending_v1.json` 并续传；`Feedback.page/round_execution` 读已持久 source、原手续费/资金费和成交证据 | 未交付源要能续传；ACK 不代表原真实账可以删。已独立持久化且读回的源允许清无消费者副本，不把单个未 ACK 变成全目录禁删 |
| 历史公钥与 producer 登记 | `_verified_package → intake.key → verify`；反馈认证/ACK 的 `Feedback.key` 读 producers 表 | 保存仍用于历史验签和当前协议的公钥及归属，不触碰私钥。无消费者的文件副本可删，不删除仍被查询的登记 |
| 已完成研究 stage 的空脚手架 | main 原 `_prune_finished_stage_dirs` 用 `rmdir` 与 `O_NOFOLLOW` 只清列明空叶，保非空原证；实际入口成功验证后调用 | 已有可用清理路径，无须等待固定执行器；不扩写成递归删生产目录 |
| 上一可运行恢复件 | SOP S28/S11；运行配置/安装闭包/状态兼容仍是恢复依赖 | 停放一份，不再作为并行常驻运行者；不因清场层层新打包。恢复源码/配置可退，不能倒回真实账、去重或成交 |

代码锚点：main [Consumer](https://github.com/aba415319ming/quant-fabric/blob/9dccc67eb6a1c9c239f5603a0ecebe6059c5237e/executor/freqtrade_consumer.py)、[NativeAccountRoot](https://github.com/aba415319ming/quant-fabric/blob/9dccc67eb6a1c9c239f5603a0ecebe6059c5237e/executor/account_native_root.py)、[recovery](https://github.com/aba415319ming/quant-fabric/blob/9dccc67eb6a1c9c239f5603a0ecebe6059c5237e/executor/native_recovery_v1.py)、[retention](https://github.com/aba415319ming/quant-fabric/blob/9dccc67eb6a1c9c239f5603a0ecebe6059c5237e/executor/rejected_retention_v1.py)、[feedback delivery](https://github.com/aba415319ming/quant-fabric/blob/9dccc67eb6a1c9c239f5603a0ecebe6059c5237e/executor/read_delivery_v1.py)、[feedback](https://github.com/aba415319ming/quant-fabric/blob/9dccc67eb6a1c9c239f5603a0ecebe6059c5237e/executor/feedback_v1.py)、[空 stage 清理](https://github.com/aba415319ming/quant-fabric/blob/9dccc67eb6a1c9c239f5603a0ecebe6059c5237e/producer/node_runtime_v1.py)。候选 [WorkerPermit](https://github.com/aba415319ming/quant-fabric/blob/94b25b822461b875253eb9ea39634a8f5d076861/executor/account_native_client.py)、[LiveAccountRoot](https://github.com/aba415319ming/quant-fabric/blob/94b25b822461b875253eb9ea39634a8f5d076861/executor/live_account_v1.py)、[WireJournal](https://github.com/aba415319ming/quant-fabric/blob/94b25b822461b875253eb9ea39634a8f5d076861/executor/live_orders_v1.py)。

## 3. 新反例：过期旧仓规则与新池修订冲突

实际链是 `LiveController.publish_rules → LiveAccountRoot.stage_rule_revision → _rule_member`。`stage_rule_revision` 为新 revision 的每个成员重取资格；`_rule_member` 尾部无条件要求 `generated_at <= now < entry_deadline(record)`。非 writer 成员先走 `Consumer._verified_live_selection`，它以原 prepared_at 重验签包，并以 now 检查 admission；不能误写成直接用 now 调 manifest 校验。**即使先前资格全部成功，尾部的当前截止时间条件仍会拒过期成员。** 在所读原函数中未发现承接前一 revision 已验的过期 exit-only 成员的分支。

最小实验复用未修改 AST 原函数、原 UTC/截止时间、原内容 hash 与原受保护文件读写，SQLite/文件均在临时目录。仅将不属于本反例的 writer-slot、已验资格/账户政策接缝设为成功；因此结果是“最宽前置条件下仍被当前原门槛拒绝”，不构成签名、权限或实盘采用验收。

| 操作 | 原函数结果 |
|---|---|
| 00:00 建 revision 1，A 于 00:01 到期，原目标贡献为 10 | 成功 |
| 00:02 发 `[过期 A, 有效 B]`，expected_previous 指向 revision 1 | 精确抛 `live_rule_signed_member_binding`，库仍只有 revision 1 |
| 00:02 保留原 revision 1、不生成 A 退出信号 | 原 `apply_rule_decision` 保留 A 的贡献 10，retired 为空 |
| 00:02 发 `[有效 B]`，B 本周期无入场，仍不生成 A 退出信号 | staging 成功为 revision 2；原 `apply_rule_decision` 把 A 列 retired、A 贡献移除，目标 10→0 |

`probe_expired_revision.py` 的 94b 输出是 `probe_expired_revision.result.json`；7f9 输出是 `probe_expired_revision.7f9bc6e.result.json`。**raw desired target 归零不等于已成交、已强平，也不等于所有实际仓位一定归零；本轮没有重复旧 expiry projection 反例。** 反例精确指出发布模型目前无法表示“继续原 A 退出职责，同时将 B 加入新池”。

7f9 差额核对：`stage_rule_revision` 增加按成员推导的等份验证权重；`_rule_member` 增加 minimum validation authority 标签，但拒绝过期成员的同一条件未变；`apply_rule_decision` 增加 envelope-derived sizes 和 sizes 留存，缺席成员移除/retired 语义未变；`account_gate_v1` 新增账户真实费用暂不可取时的等待原因，未改变本次成员发布时效条件。因此不是把旧反例无验证挪到新 head。新原件：[LiveAccountRoot](https://github.com/aba415319ming/quant-fabric/blob/7f9bc6e49d530c0870bcef159f66b0466bb6771f/executor/live_account_v1.py)、[live_net_targets](https://github.com/aba415319ming/quant-fabric/blob/7f9bc6e49d530c0870bcef159f66b0466bb6771f/executor/live_net_targets.py)、[account_gate](https://github.com/aba415319ming/quant-fabric/blob/7f9bc6e49d530c0870bcef159f66b0466bb6771f/executor/account_gate_v1.py)。

**这个迁移场景不必阻挡经 Main 原证确认没有待承接旧仓的首装，但应阻止把“可持续带仓供给/后续修订全部完成”记成已证。** 它也不阻挡无关清理。首装仍沿原既有审查处理其自身实质差额。

脚本支持指定冻结 checkout，并在编译原函数之前锁定八个实际依赖 Git blob；任一不匹配即拒跑。源码锁负例已实测：给 live_account 原件多加一个换行，退出码 2，`FROZEN_SOURCE_MISMATCH`，不写结果。结果见 `probe_source_lock.result.json`。

```bash
python probe_expired_revision.py --source-root /path/to/checkout --source-ref 7f9bc6e49d530c0870bcef159f66b0466bb6771f --output /tmp/expired-7f9.json
```

最小修复方向：新 revision 的新开资格与已验旧仓退出职责分别表达；只从上一已发布且持久已验的原成员承接所需 exit-only 源，绑定原 package/source/params/规则身份，禁止把过期成员重新授予新开。需要退役改变旧仓目标时，明确走原规则允许的退役语义。验证只覆盖本次差额：带有过期 A 的存量，发布 B 可成功、A 新开仍拒、A 原退出仍可执行；无关清理不等待此反例修复。

## 4. 能在线变什么，哪些需有仓受控重启

| 变化 | 现有证据支持的做法 | 尚不能声称的部分 |
|---|---|---|
| Mini 优化器、独立研究和前向影子实现 | 在原研究写域迭代；输出仍走签名/冻结规则输入，与 Hub 管仓分离 | 研究结果自动证明收益；影子结果可倒改原样本 |
| 签名规则源码/参数、兼容的池成员 | #1064 发布同 writer 的 revision，Worker 每轮重新读；不要求为了数据发布先空仓 | 该能力已在生产采用；上述过期成员续供缺口已解决 |
| 调权 | 7f9 已加固定等份 validation envelope 权重；当前执行器理解、可核验且保历史贡献语义的输入可作为数据更新 | 这一固定方法等于任意优化器权重接口，或新的分配算法/订单含义都可直接热换 |
| Freqtrade、Root/Worker 适配器、持仓归因、订单逻辑 | 准备兼容版本，在原单写者与原账约束下受控替换/重启；先核原在途、再恢复原身份 | 通用任意版本带仓升级已经被本候选证明；运行中覆盖文件等于新代码已加载 |
| maker/限价执行 | 已提交订单保原 client ID/wire/seed；未知先查询原单；保部分成交与剩余量状态后更换软件 | 升级可以丢弃旧限价单/UNKNOWN，另起 ID 重发；新 maker 算法天然与旧订单恢复兼容 |

main `NativeSupervisor._existing_live_management` 支持一种窄例外：原 LIVE writer 的 loaded 身份/源/配置一致，原 unit 明确 failed 且已 quiet，manage_existing 已开启，原账证明有待管理的持仓或订单，才沿同 run 恢复。`start_or_resume` 还绑定 bootstrap、release、plan/start-attempt pin。它证明存在不强平的原单恢复能力，不能据此推成任意新代码在线热替换。

最快升级语义应是：**持仓保留，原账与订单身份保留；必要时暂停新开并短暂重启原写者，恢复后先对账再放新开。** “不停仓”与“无处理空档”分别记录。当前真实持仓、挂单和中断时长只有 Main 现场能报。

## 5. 最快顺序与本项完成条件

1. **现在并行清无依赖项。** Main 沿已在做的清理任务，删无消费者的空 stage、重复临时件、失效触发器与副本。只受相应对象依赖影响，不新增总验收表、全 ACK 门槛或新清理守护进程。
2. **原候选继续修持续供给差额。** 将本反例归 #1064 持续供给/旧仓退出语义；无待承接旧仓的首装不必等待本迁移修复，其他已验同版证据复用，不重审无差额范围。
3. **固定执行器/规则池按当前现场条件采用。** 如果必须更换运行代码，只由 Main 在原单写者约束内执行；保存当前持仓/挂单/未知单及恢复必需原身份，不预设必须把仓位归零。具体当前是否已空仓由原现场回证决定，云端不猜。
4. **读实际消费者后立即退旧。** 取已加载版本、原 writer 身份、实际 revision/cursor 和必要管仓/恢复结果；迁出哪个旧触发器就停哪个，能清哪条路径就清哪条，不等全厂所有旧件齐全结案。
5. **以资源实数收口。** 留现役和上一可运行恢复件；真实账、失败分母、必要原证照用途保留。报告 df/进程/RSS/CPU 的对应变化，没有变化或无测量照实写。

若某待删路径只剩唯一必要原证，最小保管记录附在原清理项即可：`路径 + 原消费者/用途 + 当前消费者已迁出的原回证 + 唯一必要原证保留位置与内容 pin + 删除/暂留结论`。已有 Git/原账可复取只留定位；没有新消费者不要为了清理创建一套常驻 manifest 服务。这是逐对象的可复核解释，不是新的全局放行层。

### 最低删前清单（只适用该路径）

- 对象明确：精确路径和用途；是无依赖垃圾，还是已经被实际采用的新件替代。空脚手架只需沿已验的原 `rmdir/O_NOFOLLOW` 路径，不套完整迁移清单。
- 若原来会执行：该路径对应旧触发器已停；无原 PID/映射/挂载或当前配置继续引用。别的在役进程不阻它退旧。
- 若含交易/反馈/原规则：相应持仓、未决/UNKNOWN 原单、费用/资金费、待发源与 cursor 的实际读者已迁出，或必要原件本身保留；有一项只拦相关文件。
- 若含唯一必要原证/上一恢复件：必要部分在原保管处已读回，当前恢复件闭包仍可读；备份失败只拦对应删除。旧源码能从冻结 Git 复取，不重复搬存。

清退后以实际消费者读回和原错误是否新增收口；无需全包 ACK、全历史结清、双机核同或新增常驻审计。

## 6. 下一验点与推翻边界

- 施工者用当前原发布入口复取“过期 A＋新 B”场景；若已有可运行 retained/exit-only 承接分支，给冻结调用链与实跑原件即可推翻本缺口。
- Main 给实际 adoption/load/cursor 和旧进程/路径消费者迁出回证；任何已证无消费者且不属于必要原证/唯一恢复件的对象，直接改判可删，不等待其他旧包 ACK。
- 新的通用带仓升级只验证本次更换影响：原持仓继续按应有规则管理、未知单不重发、旧 client ID/费用/反馈连续、原账户历史不重置。无新证不扩测。

本轮没有生产动作、没有新授权请求、没有额外放行层；只交原件反例和最小顺序。
