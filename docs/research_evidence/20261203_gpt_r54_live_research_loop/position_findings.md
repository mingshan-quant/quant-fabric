# R54：现役仓位与请求生命周期核证

身份：GPT 云端隔离核证子席，非 Main、未参与本候选施工。只取 Git 与评论原件，只做离线合成状态复跑。未接 Hub/Mini、未读密钥、未下单、未改 GitHub。

独判先冻：`position_independent.md`，SHA256 `21498ae44604a8b11696a85df862c8e739913c8ca2ad163365203caf4fe8b729`。独判先于 Main 评论/源码深入；后续取到 Main 原帖。根席允许进入比较后，另见一条 Claude 现场帖，仅作定位，不把其结论用于以下事实。

## 一、可对用户直接说明的结果

1. **现在三仓由同一个实盘回合的规则化程序管理。** 原帖指向 BCH 多仓、1000PEPE 空仓、ARB 空仓；不能把三个仓位说成三个不同策略。最新已取原件是 Main 12/03 14:27 JST 的采样：三仓、零挂单、对账 PASS、准新开；这是现场采样，不覆盖全天。
2. **九个过期请求不补做。** 它们在原 60 秒有效期内未提交，已经进入到期/提交前终止状态；重启、继续轮询、改旧时间戳不能恢复同一请求。
3. **以后独立新信号可以重新申请，但当前包没有下一个有效周频入场窗口。** Main 已核现役每周四 09:00 JST 决策；现包 12/09 20:07 JST 到期，下一决策是 12/10 09:00。新信号仍须由有效、实际选中的包产生，不能把九个旧请求改名补齐。
4. **有仓时可以继续原策略的管理与研究新候选，但当前 LIVE 不支持把不同策略新包直接带仓接替。** 已有仓的同币拒绝叠加；其他币在原有效包及当前条件全部合格时可申请。不同策略后继当前仍等空仓、无未结单及有效后继条件；普通 TEST 的同配方带仓路径不能当成 LIVE 能力。
5. **现有实现不能称为已完成“固定执行器只热换签名数据、持仓中任意加策略”。** 当前合同仍携带 `strategy.py`、参数、配置片段、证据与签名 manifest；prepare 实际写入策略源码并绑定哈希。签名包到达/准备成功不等于运行中的 LIVE 已消费它。
6. **三仓具体平仓阈值仍 UNKNOWN。** 已确认“沿原策略退出，包到期停新开而不停管仓”；尚未取得同包实际加载的退出源码和有效参数，不能声称固定止盈%、固定止损%、最长持仓一周、某小时必平或某指标触发。

## 二、现役绑定与持仓原件

### 实载身份

[Main 原账2214，12/02 21:17 JST](https://github.com/aba415319ming/quant-fabric/issues/949#issuecomment-7345135396)：

- run：`live-499299f7ea72b20d8719a2a3234fca55`
- package SHA256：`49a1aa265192ab6464417e8bf0735bc8e4acbc7fa9ee41ed2a2c05f036e45daf`
- 执行源：`8d53c348d40bd2547d2f8f6e1867e2d14e3cddf9`
- Freqtrade：2026.11；30 币；开发取数最小额；当时 `RUNNING`、实际加载、准新开、对账 PASS。经济资格不由启用成立。

[Main 原账2284，12/03 07:31 JST](https://github.com/aba415319ming/quant-fabric/issues/949#issuecomment-7359935723)：自动换包监督实际采用 `5a79d08b22696a7ae68132ce6ec787e93e27151d`，交易子进程保持；两后继仍 PREPARED。本文已直接复取此原帖，而非只引用队列摘要。

### 三仓与首批请求

[Main 原账2293](https://github.com/aba415319ming/quant-fabric/issues/949#issuecomment-7362746444)：12/03 09:00 自然决策覆盖 30/30，Mini 事前登记复算方向 30/30；12 个唯一请求，3 真成交，9 在 60 秒内未提交并到期终止。三笔开仓手续费合计 **0.02255440 USDT**。

[Main 原账2296，12/03 09:34:51 JST](https://github.com/aba415319ming/quant-fabric/issues/949#issuecomment-7363467096) 将三仓明确绑定同一现役 run：

| 仓位 | 方向 | 原帖可确认的名义金额 |
| --- | --- | --- |
| BCH | 多 | 30.0936 USDT |
| 1000PEPE | 空 | 与 ARB 合计 15.0152 USDT；未给单币拆分 |
| ARB | 空 | 与 1000PEPE 合计 15.0152 USDT；未给单币拆分 |

合计净多名义 **15.0784 USDT**。这些金额是原帖源时刻的暴露数据，不应写成当前实时盯市估值。尚缺每笔 trade_id、开仓价、杠杆、数量和真实止损价。

[Main 原账2314，14:27 JST](https://github.com/aba415319ming/quant-fabric/issues/949#issuecomment-7368784199)：现役三仓、零挂，8 次样本覆盖 5 份源观察均准开；14:00 的 30 币分析准入通过但没有入场信号；#1054 尚未合入/部署，原交易进程未改。

## 三、九个请求为何不再做、何种“以后可做”成立

### 源码中的明确边界

- [`account_native_ordinary.py` 的 `entry_identity` / `expire_precreate` / `begin_entry`](https://github.com/aba415319ming/quant-fabric/blob/25b0892a8f83fc2995da01687f7d5190e7de3a33/executor/account_native_ordinary.py)：身份由 `run_id | pair | signal_at | direction` 决定；同一请求在提交前过期便写提交前终止；非 REQUESTED 原身份直接拒绝再次尝试。
- [`account_native_client.py` 220–277](https://github.com/aba415319ming/quant-fabric/blob/8d53c348d40bd2547d2f8f6e1867e2d14e3cddf9/executor/account_native_client.py#L220-L277)：冻结原请求正文，非 REQUESTED 返回 `account_dispatch_already_consumed_no_retry`；到期写 `ABORTED_BEFORE_CREATE`。该文件与冻结 main 完全同 blob `c1a980b1e9ab15881690b50388a48638ef914bb9`。
- [`account_gate_v1.py` 111–118、235–247、366–376](https://github.com/aba415319ming/quant-fabric/blob/8d53c348d40bd2547d2f8f6e1867e2d14e3cddf9/executor/account_gate_v1.py)：Root 仅让已证未提交的 RESERVED 过期；同 intent 永远返回原记录；同 signal 或 client ID 不能取得第二个身份；过期状态不会得到 `submit_once=true`。该文件与冻结 main 同 blob `8cbd3b3fb8cae574f66fb3fa3c5ca469eee7fb74`。
- 同文件 272–329：有效期、实际所选包与 run、策略/币对绑定、当前观察、对账、回撤、执行槽仍各自核验；同币真实敞口或原未结预留返回 `SAME_PAIR_ALREADY_OWNED`。

“下一独立信号”需要新的真实 signal_at/信号事件，而不是刷新旧请求的时钟。只有独立事件与有效所选包共同成立，才重新申请执行资格。申请/预留不等于已经成交。

### 当前包为什么不能期待下一小时或下一周补齐

[Main 原账2303](https://github.com/aba415319ming/quant-fabric/issues/949#issuecomment-7365886712) 直接读原源码后报告：

- 现役每周四 **09:00 JST** 决策；现包 **12/09 20:07 JST** 到期，早于下一次决策。
- d42066be 备选有 12/10 10:00 入场点；5143f12b 备选有 12/03 12:00 及 12/10 10:00、11:00、12:00；两备选 12/10 13:00 到期，但当时都未采用。

后继是否还有有效窗口须在真实接替时再核；它们的窗口不能迁给现役包，也不能延长现役包寿命。

## 四、有仓换策略及签名热换的实际边界

[`native_test_rotation.py` 42–60](https://github.com/aba415319ming/quant-fabric/blob/5a79d08b22696a7ae68132ce6ec787e93e27151d/executor/native_test_rotation.py#L42-L60) 的 `due()` 首先检查任何未平仓或挂单，存在即无换包理由；空仓后才判断到期、3 笔已平或 72 小时无成交。

同文件 567–579 的带仓分支首先要求 `mode == DRYRUN`，且同配方路径另查参数、组件及源；684–709 对 LIVE 有仓无换包理由即保持原 run，784–788 在锁内再次检查空仓/无挂单。此文件与冻结 main 完全同 blob `1de3dd5a9bc8b69f07dd3d4b5f17f66e55a29555`，现场采用绑定来自原账2284。

因此当前有三仓并不停止研究新候选、验签或准备备用；但不能跳到“新不同策略已经与三仓并存执行”。Main 原账2296 也明确 #1027 换类有仓路径未现场采用。

签名包的实际合同见 [`producer/contract_v1.py`](https://github.com/aba415319ming/quant-fabric/blob/25b0892a8f83fc2995da01687f7d5190e7de3a33/producer/contract_v1.py)：4 份 payload 为 `strategy.py`、`params.json`、`config_fragment.json`、`evidence.json`，另加含签名的 manifest。[`freqtrade_consumer.py` 1018–1051](https://github.com/aba415319ming/quant-fabric/blob/25b0892a8f83fc2995da01687f7d5190e7de3a33/executor/freqtrade_consumer.py#L1018-L1051) 实际写入策略/参数/配置并持久绑定各自摘要。这个生命周期与用户设想的持仓中稳定执行器消费任意新策略数据并不等同。

## 五、退出已经知道什么、具体还缺什么

已知规范：冻结 SOP S25/S26/S31 要求停新开继续原规则管理、包到期不强平、原单对账恢复。[`freqtrade_bootstrap.py` 1193–1202](https://github.com/aba415319ming/quant-fabric/blob/25b0892a8f83fc2995da01687f7d5190e7de3a33/executor/freqtrade_bootstrap.py#L1193-L1202) 关闭新开时仍调用原 process 管理订单和退出；[`freqtrade_supervisor.py` 253–271](https://github.com/aba415319ming/quant-fabric/blob/25b0892a8f83fc2995da01687f7d5190e7de3a33/executor/freqtrade_supervisor.py#L253-L271) 将包到期作用于 LIVE 入场资格。云端未直接读取实际进程或交易库。

已复取 [R2063](https://github.com/aba415319ming/quant-fabric/issues/228#issuecomment-7307361640)，其内容只证 8199bd3d 便携候选的开发回放和周相位，当时尚未签发/采用。它未给当前包的完整规则字节，不能补成现役退出卡。

**给 Main 的最小原件请求（不需明山动手）：**

1. 同一实际包 `49a1aa265192ab6464417e8bf0735bc8e4acbc7fa9ee41ed2a2c05f036e45daf` 的 manifest、`strategy.py` 与 `params.json` 原字节和 SHA256，并给 `loaded_runtime` 中实际 strategy_class/摘要对应。只取策略和允许字段，不取交易钥或完整敏感配置。
2. 实际生效 `timeframe`、`minimal_roi`、`stoploss`、`use_custom_stoploss`、trailing 参数、`use_exit_signal`、`exit_profit_only`、`ignore_roi_if_entry_signal`，及可能的配置覆盖。完整退出函数 `populate_exit_trend`、`custom_exit`、`custom_stoploss`、最大持仓/周相位条件、`confirm_trade_exit`，包括阈值常量和依赖函数。
3. 三仓每笔 trade_id、pair、方向、open_date_utc、open_rate、amount、leverage、enter_tag、initial/current stop_loss；若已触发退出，给 exit_reason 和原委托状态。
4. 包到期后的真实管理控制字段及唯一写者身份读回，绑定同 run，说明退出函数是否继续执行；只读观察不等待到期才能查代码。

以上任一缺项仍标 UNKNOWN；不借旧 `QFHistoricalPanel`、最新 #1054 TEST 源 SHA `4d14ec55…` 或其他备用策略推当前三仓的平仓条件。

## 六、最小复跑与可信范围

运行：`python r54/position_replay.py`；输出：`position_replay_output.txt`；**8/8 PASS**。

| 场景 | 结果 |
| --- | --- |
| Worker 59.999999 秒/60 秒边界与重启 | 前者仍 REQUESTED；后者 ABORTED；重启不重发 |
| 旧 identity 刷新时钟、新独立信号 | 旧正文变更被拒；新信号可独立 REQUESTED |
| Root 已预留请求过期后重试 | 原 EXPIRED 保持；submit_once=false；新信号可预留 |
| 同 signal 换 client ID | `signal_or_client_id_already_attempted` |
| 现仓同币/异币新信号 | 同币 REJECTED；异币在其余条件合格时 RESERVED |
| 新信号但所选包已到期 | `RUN_BINDING_OR_EXPIRY_CHANGED` |
| 原提交 UNKNOWN 超 TTL | UNKNOWN 不释放；新请求 WAIT 执行槽 |
| 原 due 函数到期且有仓/挂单 | 不轮换；空仓无挂单才 EXPIRED_PACKAGE_FLAT |

WorkerPermit 和 AccountGate 为直接导入的冻结原源码；due 为从原文件抽出的原函数 AST（未改算法）。夹具为合成 LIVE 元数据和本地 SQLite，没有交易所客户端、凭证或下单方法，不冒真实成交和全引擎验证。

源码校验：17 份下载源码均按 Git blob 哈希核过字节。实载 `8d53c348…` 的 WorkerPermit、AccountGate、position_policy、daily_probe_ctl、execution_environment 与冻结 main 全文件相同；OrdinaryAccount 只差 `frozen_request` 的 SQLite 关闭方式，身份、过期、开始入场函数 AST 相同。已采用监督 `5a79d08b…` 的 native_test_rotation 也与冻结 main 全文件相同。

## 本地交付清单

- `position_independent.md`：最初独判与推翻条件。
- `position_findings.md`：本核证报告。
- `position_replay.py` / `position_replay_output.txt`：最小复跑与原输出。
- `position_main_originals.json`：本文主要 Main 评论原正文、URL、创建/修订时刻；Hub机器原 JSON 未直接读取。
- `position_all_sources.json`、`position_source_manifest.json`、`position_source_comparison.json`：冻结源码及实际源版本对应。
- `position_src/`、`position_loaded_src/`：只读来源切片；未改现役仓库或 Main 文件。
