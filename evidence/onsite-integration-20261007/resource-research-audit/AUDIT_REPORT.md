# 限定只读资源与研究旁路核对

状态：READ_ONLY_AUDIT / NOT_FORMAL_ACCEPTANCE。不签发决定、不代表原 Mac/Hermes 接受。
取证时段：2026-10-07 BJT 10:00:53 至 10:10:58（原 UTC 保留在各 JSON）。
唯一输出目录：/Users/dengmingshan/Documents/阿里云分布式量化项目组/.codex-work/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/integration-20261007/resource-research-audit

## 结论

1. 本轮治理金额批准原件存在且与 t_9174d027 正文引用同 SHA；不是“Owner 尚未同意金额”。它只限一次 DeepSeek official/deepseek-flash 治理、总额不超过 3 CNY、2026-10-07 12:00 BJT 前，不能扩为研究派发、续费或交易权。
2. 10:09:47 BJT 原 board 的同批准受控事件为 0，同键仅 1 张 blocked 卡，task_runs 为 0。可说该受控入口未观察到领取/物理请求预约；不可说现金余额=3 元、费用已结清或可以启动。SDK R7 两次启动前拒绝保持停止，financial HELD / 旧费用 UNKNOWN 不变。
3. successor12 有真实独占研究分配原件，不只是一个有限 policy。登记资源已经独占消费，不能再分配一次；原 001 已占 1 个提案槽且真实调用 1 次。局部持久记录对应“2 个提案上限中占 1、1 个经济上限中未见发布”。算术未用上限为 1 提案 + 1 经济执行，按预约上限是 300+1800=2100 Worker 秒，但不是现金、可重新分配的资源池或已通过实时准入的余额。
4. 当前可立即合法派发的新研究为 0：两个准入开关均 false，runtime 资格未证明。不能因这个 0 说整个项目资源耗尽，也不能仅靠 2-1 放行 002。到期为今日 21:49:29 BJT，独立于 3 CNY 的 12:00 截止。
5. 原归档确有 futures/mark 各 9984 行和 funding 1248 行。本轮定点验证了字节 SHA、行数及连续时间轴，没有复制数据包、重跑策略或回测。缺口不是全局缺原行情。
6. 本轮实际读到的 basis/lagged-price 候选是缓存 Cloud commit 23da77090b40669d30d3cc01928e8a2b1ff8967a 内的原 48+48 行工程消费版本。该回证明确 full_history_9984_consumed=false、formal followup envelope 未构造；不能把全量归档存在写成这个候选已经全量消费。若另有全 9984 行候选回证，需其精确路径再作窄核，本报告不宣称它不存在。

## A. 一次 3 CNY 原件、消耗、期限

费用原件：
/Users/dengmingshan/Documents/Codex/2026-10-03/task/daily-r11-integration-20261007/original-sources/owner-fee-source.json
1422 B；SHA256 0840e58f43453cf7e47023d82f79a8589566cf69dbb3e3bd069d96ecfd0ca3e5。

- proposal_at=2026-10-06T17:59:15.032429Z；approval_at=2026-10-06T19:47:52Z。
- approval_message_id=Sentinel_0dd045ae9c8881918ef82bdeeb4eb9c2。
- 来源声明为原协调者转交 Owner 批准；native_transcript_independently_fetched=false。本轮核到此小型原件，不冒称独立读取原始 Owner 对话。
- payer=Original Hub/Hermes existing DeepSeek account balance；不充值、不订阅；maximum_physical_requests=1、retries=0、wait_seconds=150。
- expires_at=2026-10-07T04:00:00Z，即 BJT 12:00。到期不可继续启动，等待停止不取消远端账单；UNKNOWN 不退款、不复位。
- 文件中的账户来源不是本轮账户余额证明。未访问账号账单、密钥、SDK 或 Provider，不用定价公式推算实际现金扣款。

实时原生对象：
/opt/quant-fabric/09_configs/hermes/kanban.db
t_9174d027；同键 source24-policy-reference-r1-fa115249-owner-0dd045ae9c8881918ef82bdeeb4eb9c2。
body 6279 B；SHA256 7bec8a2c70dddd47fbffa9a16accc8212cce8d7b1be6a37c9081be856df27e7d。
target-manifest.unsigned.r2.json 的绑定 SHA256：
33db54277c81b9443e89a298f97ff1a58b2f4562b06c4dfba9dff412f70b3e92。

10:09:47 BJT 的查询结果见 owner-fee-consumption-readonly.json：
同键（含任何 status）1 张卡；status=blocked；started_at/current_run_id/worker_pid/claim_lock/result 均 null。
全部 task_events 只有原 created、blocked 两条。按 kind=source24_owner_call_v1 且 owner_approval=上述批准 ID 查询得到 0 条。
这一步同时检查受控调用预约，不能只凭 task_runs 空作结论。结果仅覆盖原 board/原受控合同，不证明任何其他账号/旁路账单不存在。

受控消费实现只读核到：
/Users/dengmingshan/Documents/Codex/2026-10-03/task/source24-zero-egress-compat-r7-onsite-20261007/frozen/controlled_once.py
SHA256 57dbb2529b33c78fb28789afca0eaef4ad3db8ed7f2a55201738da67ebd4702b。
NativeOnce.reserve_request 在最终发送边界通过原 task_events 写 CONTROLLED_CLAIMED/WIRE_RESERVED；卡保持 blocked。
因此 max_retries=1、blocked、进程级计数器都不是全局物理请求=1的独立证明。本轮只读源码和对应事件，未实例化该类。

## B. successor12 原件和可分配边界

下面的 S 为具体目录：
/opt/quant-fabric/11_packages/research_supply/economic-loop-c01-finite-governed-successor-12

R 为具体目录：
/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1/expression-r17/successor-intake-r34/grammar-propagation-r4/future-receiver-r7/freeze/successor11-terminal-r7-20261001/reports/a284815558cd9332687d4768a24e03e67a9e2ff2693027e95b3f227d49d686be

10:05:27 BJT 读到并保存完整无秘密小型原件：
- R/intake/native/decision.json：c19d0d9ee0dd6667d57ab5a6f5642fb508fd5db006f56e7401c95a717b1ded43。
- R/intake/native/resource.json：8e562bffeb753239d75546a79cb0a914a4d5fe5fb8fc147393adac9231388c27。
- R/intake/native/receiving.json：87564b789ce77e83987af9e4d3f1b2ebe3da59ada95e3d32c839bf65e2527688。
- S/registration-intent.json：641f88fbdec331d2a150b0797b8928d1a4d5ee548f0f5e78803cbb92eeb1f403。
- S/publication.json：729e38edaa8c7bbf4b4b55280200a32b40c0f27f2b0e819bd4a5eddef8cf82f7。
- S/policy.json：cd29b64e4d4f4a1831650bc809f5407481ae3dfc70c61ef1e37a1600ee43821c（文件 SHA）。
- policy 对象摘要为 40e00622f184e0feb7d524114b761400c15afccbc929d3d6ba6c8adae675489c；与文件 SHA 编码不同，不是漂移。

decision_id=receiver-epoch-terminal-r7-successor12-finite-decision-01；
resource_id=economic-loop-c01-finite-successor12-reservation-20261001T134929Z。
verdict=ALLOCATE_EXCLUSIVE_FINITE_RESEARCH，basis=NEW_EXCLUSIVE_RESERVATION_NOT_PREDECESSOR_BALANCE。
资源限定 2 提案/2 模型调用、1 经济执行、每模型 300 秒/8192 输出 token、每经济任务 1800 秒、并发 1、最大预约 2400 Worker 秒；no_refund/no_refill/no_carryover 均 true。

两个既有已消费标记：
/opt/quant-fabric/11_packages/research_supply/.finite-consumed/decision-803b7e36d623d8c5750a4dda66791716cecf3bb48d2197debb31cc4b742e43a5.json
/opt/quant-fabric/11_packages/research_supply/.finite-consumed/resource-789c709f1a886e45f40099c999ee5888e70758083567102aab34a9d0ab8854a0.json
两者 727 B，同 SHA256 a7587a7d4797db2dbc1a3539f8432e1e2943906b6c0792042339c3f6d3ab5985。
它们代表独占登记资源已绑定到此 policy，不代表两个提案都已调用；同时禁止拿同资源另立分配。

001 原件：
S/requests/001/request.json，SHA256 45142891ad6e5064e51749d1ce1b6f8157c914521c93e96990dd02787cae0aba；
budget_reservation=counts_even_if_never_executed，created_at=2026-10-01T14:05:29.744060+00:00。
S/requests/001/decision.json，SHA256 375e132c7b54192d7309ee0eed203978c53ba740539e42b4b736b855e4132ae7；
PROPOSAL_REJECTED，proposal_interface:declared_features_not_executed:basis_mean,basis_std。
claim 0495c1eb490442c29f33373c67c17e54；返回原件 SHA 4acbf3494ff177fff56f306cea8cd2a8855f312ab46adcd3a583d3517ec6cf2a；
1 次模型/wire 请求、8897 prompt + 1558 completion = 10455 tokens（cache read 256 已是使用明细，不另加总）。
费用 UNKNOWN，不重跑、不退款；不是 basis 全族经济否证。
10:08:14 BJT 只用 outbox 的 commit_seq 索引查询 5463，核到原 evidence_index 行和 idea-01，未扫描 400 MB DB。
10:08:50 BJT S/requests 只有 001 的 request/decision；002 目录不存在。没有全系统未登记旁路执行的证明。

现役登记 /opt/quant-fabric/09_configs/research_programs_v1.json：
SHA256 dbf9b7f29e7bd6911d91442dee22d8ef3ab5a61183a382f2b67c689b6dce5774；
initial_transport_admission_enabled=false，material_reopen_admission_enabled=false。
读到的是当前文件，供给状态文件仍为 10月1日事件，不用重新读取时间把旧事件刷新成新消费。

旧 development_governance 指向：
/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/economic-loop-ascent-20260919/continuation-01/r48-continuation/parent-allocation/envelope.json
SHA256 e1f03c8fdd33eebd057263f415bcc93b0ed26a903203b699de5d0328aa4044f1；
已在 2026-09-27 04:41:29 BJT 到期。它不能供新的上级分配；也不能因此宣布独立 successor12 票失效。
没有以研究秒数/模型次数代治理 CNY，也没有查账户 key 当余额。当前可任意新分配的上级资源未证。

## C. 完整材料、候选与实际消费者

固定归档：
/opt/quant-fabric/11_packages/research_artifacts/qf_research_artifact_economic-loop-btc-turnover-20260919-throttle12_v1.zip
458020 B；SHA256 382d91bee752b346c177807f99294f1829f24c4064bd55ae8826f9ae81022284。
同名 manifest JSON：bb1dc25042422a169d36f1b15268e5a0fbb200785a97350e0ceb1765e1c647d0。
原 task 全路径在 SOURCE_INDEX.json，SHA256 96a119fd3c6220fd7e3962782ebf5d59510464a8603ce8a1325a84b4821220ff。

本轮直接读成员摘要，未落盘行情：
- data/futures/BTC_USDT_USDT-1h-futures.json：9984 行；0bf3b00e2905db4db6e3060b1ab77901194974acf4d24d75350bd2ee2af6e57f。
- data/futures/BTC_USDT_USDT-1h-mark.json：9984 行；45607443897aadc7a5c98f28e831c25ab2584d98517fc4c0d86c9c037c389091。
- 两者 first_ms=1747872000000、last_ms=1783810800000、3600000 ms 连续且同轴。研究区间为 20250601-20260712，原包包含 240 小时 warmup。
- data/futures/BTC_USDT_USDT-1h-funding_rate.json：1248 行；b7f6471034fe145bada1b1220739ad7602d597217b93a9897488b9d964ae43a8；本轮核到 8 小时连续。

这些是 DEVELOPMENT_EXPOSED_NOT_INDEPENDENT_OOS 的保留数据。哈希/完整性/时间轴不代历史当时可得性、未来有效性、全量数值质量独验或新候选的实际交易现金流。
funding 数据存在，不应再索要同一归档；新候选的实际持仓/notional/成交、手续费、滑点及按持仓归属的 funding 消费仍须合法经济执行证明。

本轮读到的具体候选：
git commit 23da77090b40669d30d3cc01928e8a2b1ff8967a；
evidence/source24-native-request-r1-20261007/execution-contract.json：
28eed4d8054702d74d55c54309a198825b25257c248ba3641cffc41ec84d6cc6。
mechanism-question.json：96bd56e5e5067f8c793e4438a8b4eb3e67a8986a44ef691862a8ee5b62ba762a；
consumption-result.json：62a37f5559c5aed6eaac2fa2aad0be69a63adc7bfb764c57d5c09e626d870b83。

该版本确实记录了 strict_validate -> _validate_dsl -> validate_proposal_feature_scope -> reject_provably_impossible_entries -> render_strategy_source 及生成的六个 dataframe 方法。
但只有 48+48 行，5 long/0 short 原始触发；startup240 后正式可用行 0；full_history_9984_consumed=false、worker_backtest=false、pnl=null。
候选为 basis 收敛配合 lagged futures-price 方向确认，不是新独立机制；原 parent trial 未构造，formal followup envelope=NOT_CONSTRUCTED。
本轮没有确认新候选进入原 Hub 正式 proposal/Worker 消费。数据 manifest 写 consumer_nodes=[local-01] 也不是此候选的实际 claim。

最小下一消费者：原 Mac/Dot 将本证据交给已存在的 Hermes 责任链作当前 scope/输入适用性裁定；技术消费面仍是原 proposal_interface/normalize_proposal、materializer/DSL，随后原 publication -> Worker/Harness/Freqtrade -> development_economic_interpretation。
本审计不发送消息或新任务；候选名称、代码函数存在、托管或通知不能代实际领取。

## D. 无新增付费的确定性办理方式

1. 既有研究登记核验：原 /opt/quant-fabric/10_scripts/research_development_finite_allocation.py 的 verify_policy(...for_admission=False)，源 SHA faea522e5393ae78e0b8eb7d8b0fd577bce411063dcef6cd588c48259a78238c。
它验证原 plan/decision/resource、两个 consumed 标记、policy/publication；不需要为同登记再生成模型决定。不运行 register 作为读取入口，register 有写入分支。
2. 既有接受适用性：原 research_supply_migration.resolve / signed_receipt 按当前 Root、精确 scope、原签署、Registry 事件和源码 pin 判断。它们是确定性核验，不是新签署器；不能制造新 fa115249 接受。
3. 当前确有工程错配：现役 research_supply_migration.py SHA 4732b76090c0abd08818ce9397d81905ba4cc1b004957e95d92ea1048cdd40eb，第264-268行要求 scope.policy == {path,sha256}；f65722 已接受 wrapper 的 scope.policy 还含 bytes=5261。纯字典比较不等，符合既有 policy_and_effects 反例。
4. 新目标 fa115249b75138f82eafc6d19864c4c1bb6c60b296535d23a6afcef01f8ab72d 与已接受 replacement pin 4732b760 不同。修正工程解释不等于旧签署已接受新源码；原有权独验者须裁定精确新 scope，Builder 不自签。
5. 正式新研究须用 for_admission=True 的实际原 consumer，进一步核当前 Root/Registry、源码/迁移/材料、canonical floor、历史占用和 admission_authority；当前两个 false 门阻断。不能把纯历史核验成功当 002 放行。
6. 上述仅从源码与原件核对，没有调用这些函数：它们会导入更多现役模块，签署校验可能访问受控密钥/账本。本轮禁止读密钥且不扫大账本，故不伪称已完成 HMAC、全链 runtime verifier 或正式独验。

## E. 分型与最低后继

| 分类 | 可继续或准确缺口 | 最低处理 |
| --- | --- | --- |
| 既有资源可继续 | 不付费的定点账证核验、静态 scope 对比、现成完整行情和候选合同的离线准备；不动冻结001 | 原责任者复用现有原件与实际消费者，不再付费生成同一001 |
| 工程/材料缺口 | policy-reference bytes 兼容与新 scope 接受；原运行加载/当前 runtime pin；新候选完整父系/材料合同；实际全量消费和 Freqtrade informative merge/执行现金流 | 原 Cloud 保持实现写面；原 Mac/Hermes 负责相称现场/接受，不把这些改称余额问题 |
| 尚未证明是资源不足 | 3 CNY 金额批准存在；successor12 有独占分配和局部算术余量；但真实现金余额与完整可准入余额未证 | 保持 UNKNOWN/HELD；不请求盲目充值，不把可用 key 当可花金额 |
| 确需有权资源决定的情形 | 3 CNY/一次/用途/12:00 之外的新治理调用；successor12 超槽、超时、21:49:29后或新政策分配；现有研究票挪作治理费 | 有权者沿原治理作新的有限、独占、可消费决定；不得续写旧票、倒改期限或返还001 |
| 平台动作级拒绝 | 原 R7 凭据加载零外发 SDK 资格动作两次 CreateProcess 拒绝 | 同动作停止；本旁路不重试、不改Actor/入口、不代启动；仅原主线程处理真实信任/许可条件 |

## F. 拒绝、未做与证据

两份原拒绝均实际读取并保存在 local-owner-and-refusals.json：
- 01:50:45Z，onsite-blocked-receipt.json，SHA 8c6991cc381203fb83ee6c27c5a82a7190c08dee1ab1d7c7f5327d824e632d30。
- 01:53:51Z，onsite-second-blocked-receipt.json，SHA 71296e89046bdbbf7f0abf3625a7ca19ec496fca9618505bd39de0b352fe3389。
具体目标是原 Hub 固定 R7、会加载凭据的 zero-egress SDK 资格动作；两次均在 CreateProcess 前拒绝，没有 SSH/prepare/unit/SDK/Provider/claim/reserve。原协调身份采用用户本轮校正的 01a101b9；不是本审计发起的两次尝试。

本轮未遇到新的平台权限拒绝。早期探测远端 integration-20261007 目录返回 ENOENT；未创建远端目录。两次本地命令语法/平台兼容错误未产生写入，也未借此更换权限路线。
未执行 SDK、Hermes CLI/服务、模型、Worker/策略/交易，未读 .env、密钥、进程环境或大日志，未 fetch/checkout/commit/push，未触碰原 Cloud 分支。
所有本轮文件写入仅在本目录；SSH 使用既有别名与严格主机验证。数据库仅只读 immutable、WAL 空/缺席前后检查和限定结果查询；canonical 查询有索引计划，未整读或复制 DB。
库状态观察不等于全系统或未来排他保证。正式启动前由原唯一责任者重核事件/期限；本报告不能作为启动授权。

SOURCE_INDEX.json 列每个实际读取对象的完整路径、完整 SHA、字节及采样时点。含 raw_utf8 的 JSON 保存完整小型原件字符串，其原 SHA 按字符串 UTF-8 还原验证；不是解析重排后冒充原始字节。

