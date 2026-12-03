# R56 候选入口核证结果

## 结论

当前新候选 c845d913 已由 Main 报告取得正式 LIVE 首次入场保护回执并达到 PREPARED；它不是仅有粗筛晋级。到 12/03 16:32 JST，尚未选用、尚未启动。因此不能把“16:00 无自然信号”说成新候选 c845 的等待理由：那是旧回合的信号记录。新候选首先被整包选择/加载边界挡在运行集合之外。

本席直接核到了 Git 工程原件及 GitHub Main 原帖；**未直接取得 Hub 保护回执 JSON、消费库原行、实载策略与参数字节**。现场状态应表述为“Main 原帖报告并指向原账2325”，不可冒成云端直接读盘核证。

## 独立输入及冻结

独判见 candidate_independent.md，SHA256 1db3422d627879a8ae6e333a2e6b44e7ea3099e21f1bbcebee302b0c22a657cb。冻结前未读本轮现场或别席意见。
工程基线 b603b7bd79ad27c782199856fa50341de6b62607；19份 Git 原文件已逐件核 Git blob SHA 和原字节数，详 source_manifest.json。未重跑 R55 的 39/20 用例。

## 各段真实状态

|段|当前可支持的状态|原件与限制|
|---|---|---|
|粗筛/细测|不能以“晋级”统称执行资格|PIPELINE 明定粗筛只分流；S24 单列开发最小额路径|
|开发最小额评价|Main 报告已登记后原生复算58笔、双倍佣金及资金费净+79.57，前视/递归原合同通过|Main2318/2324/2325；冻结评价与诊断本体未在 GitHub 可复取，不能独立重算其资格|
|Mini 签发|Main2321报告现役 publisher 自然签发|完整包hash c845d91389245b720f9595ab678fee0c6b6e5310db21c9dc9c5ef6d513caaa6f；原签包字节未取得|
|Hub 收件|Main2321报告15:57:45唯一 RECEIVED/VERIFIED|签名/文件摘要/配置 PASS 是 Main 原读回报告，非本席重验签|
|Hub LIVE准入|Main2325报告16:32正式回执109f3c9b|只披露短hash，缺该receipt完整JSON/full SHA；不是仍在等待准入的旧状态|
|Hub准备|Main2325报告消费库 PREPARED、ext4状态盘、30币可交易且最小额|缺 runs 原行与 binding.json 本体，完整 prepared run_id未披露|
|选择/加载|Main2325明确“新候选还未启动”，三份排序5143、d420、c845|不能承诺下一包就是 c845；排序不是单纯最新优先|
|自然信号|16:00原回合30币0信号/请求/订单|属于旧 live-499299f7ea72b20d8719a2a3234fca55，不属于未启动 c845|
|新候选订单|尚无 c845 真实运行/订单原件|不得把旧回合3仓充作新候选成交或实盘资格后效|

## 已执行的最小源码判别

运行：见本目录 README.md 中的可移植命令；脚本位于 tests/source_fixtures/r56_candidate_entry/run_probe.py，必填 --main-root 指向冻结 main 检出。
输出：probe_result.json。

- 原函数来自 executor/native_test_rotation.py，原Git blob 1de3dd5a9bc8b69f07dd3d4b5f17f66e55a29555，文件 SHA256 0a1a9607c7e48cc4b82a5906747ac54a34a6ca70573e398a1871bd679b3bd0e3。
- 执行 unchanged AST 的 due、consider、_consider_held_test、rank_evidence；导入使用无副作用占位，状态明确是合成，不接网络、不下单、不冒实际候选回放。
- LIVE 3持仓、未过期：consider 返回 None，候选扫描 _candidate 调用0。
- LIVE 3持仓、已过期且完成3轮：仍 None，_candidate 调用0。
- LIVE 30币已空仓、无到期/3轮/72h触发：仍 None，_candidate 调用0。
- 原 ranking 的正折数优先于绝对双费利润及发布日期；合成“较新但较少正折”的包仍排后。现场顺序5143/d420/c845须读各原包评价才能独立复算。

这把首断定位到**选用之前**。不是缺机器扫描代码：NativeSupervisor.serve 在原循环调用 consider；而是 LIVE 现有仓位使 consider 早退，已有 held 分支只接受 DRYRUN/OFFICIAL_SIDECAR 等严格范围。17:00 是 Main 的观测验点；当前源码不把“等17:00人工回帖”作为候选准入门。没有发现必须再找明山授权的等待。

## 资格与立即下单的准确区别

- S24 开发最小额：冻结开发窗2倍佣金+资金费净正、前视/递归PASS，可在留出前受保护签包；formal/economic资格仍NOT_GRANTED，真实滑点/未成交等待最小额采样。
- ≥14天净正影子、经济胜出等不能加成首次最小额额外等待。
- 粗筛KEEP/细测READY不够；但 c845 当前已经走到正式准入/PREPARED，不能再用“还只是粗筛晋级”解释其等待。
- 具备资格应进入可运行规则集合；订单仍由该规则自然信号、共同仓位政策、真实账户/行情/对账及原唯一写者产生。
- “新策略一晋级直接实盘”的合理落点是自动进入执行候选/运行集合并处理自然有效信号，而非签发动作本身强造买卖。现役实现尚未完成带仓加入该集合。

## PR1056真状态与别席对碰

工具原元数据：open、merged=false、head 98eb5c83fcd4f76e87ebf7025cb030ad885529f0、merged_at=null。返回 merge_commit_sha 只是测试合并信息，不能当已合并。

- PR正文明确只有两个纯模块，未改既有生产调用者；因此源码算法不是实际带仓采用。
- Claude16:34提出逐仓故障导致整张退出视图失败；Main16:49扩成4类。该差额由父席分派其它写域处理，本席不重复复跑R55或改其文件。
- Main16:49已报告用实际冻结策略、SDK和三仓原身份核到期关新开、周频退出、非周频止损、可核减仓仍可达。这反驳“到期就只剩止损”的排他论断；但此帖没有源码/参数本体或可复取测试文件，云端不能据此给迁移生产GO。
- Claude指出旧仓币与不同币应该分开推进方向成立；是否必须改变旧仓退出/收口政策是另外实质差额，不能把接线不足变成先强平条件。

## 尚缺的确切原件

1. c845原签包 manifest + strategy.py + params.json + config_fragment.json + evidence.json 的非秘密原字节、full hashes，以及 request9b1f4484完整内容身份。
2. c845正式 admission receipt109f3c9b完整内容/hash，freeze/registration/evaluation/native_cost/diagnostics 的可复取原件，Hub runs PREPARED原行与input/binding.json。
3. 现役 QFCausalMomentum13 实载 strategy.py/params/config的非秘密内容、manifest/loaded_runtime绑定和三笔trade→原rule/package/run映射；Main原件现已具备，但尚未在本轮取到。
4. selector当前 selected_package与三份rank输入/拒因，以及新规则加载后的独立实际信号/订单记录。没有实际加载就不能用新候选0订单诊断自然信号。
5. Main16:49现役退出回放原fixture与完整输出；合成12/10行情必须继续标离线，不当未来实盘后效。

本席已经查当前main树、相关源码、GitHub code search（QFCausalMomentum13/c845d913）、#233当前正文及最新评论页、#949现役最新增量、PR1056最新评论。未发现可复取的上述策略本体，搜索无结果不等于全库不存在，缺口限定本次可读原入口。

## 可复取链接

- 当前任务原文：https://github.com/aba415319ming/quant-fabric/issues/233
- Main2318开发登记：https://github.com/aba415319ming/quant-fabric/issues/949#issuecomment-7369680356
- Main2321自然签发/验签：https://github.com/aba415319ming/quant-fabric/issues/949#issuecomment-7370502429
- Main2322–2323隔离加载与只读准入：https://github.com/aba415319ming/quant-fabric/issues/949#issuecomment-7370713845
- Main2324配置误拒修复：https://github.com/aba415319ming/quant-fabric/issues/949#issuecomment-7370977430
- Main2325正式准入/PREPARED：https://github.com/aba415319ming/quant-fabric/issues/949#issuecomment-7371143665
- PR1056：https://github.com/aba415319ming/quant-fabric/pull/1056
- Claude16:34：https://github.com/aba415319ming/quant-fabric/pull/1056#issuecomment-7371161830
- Main16:49：https://github.com/aba415319ming/quant-fabric/pull/1056#issuecomment-7371465392
- selector工程原文：https://github.com/aba415319ming/quant-fabric/blob/b603b7bd79ad27c782199856fa50341de6b62607/executor/native_test_rotation.py
- publisher原文：https://github.com/aba415319ming/quant-fabric/blob/b603b7bd79ad27c782199856fa50341de6b62607/core/producer/pack_new.py
- receipt/prepare原文：https://github.com/aba415319ming/quant-fabric/blob/b603b7bd79ad27c782199856fa50341de6b62607/executor/freqtrade_consumer.py
- 信号/实际回调原文：https://github.com/aba415319ming/quant-fabric/blob/b603b7bd79ad27c782199856fa50341de6b62607/executor/freqtrade_bootstrap.py



## 17:02 JST 路线增量（不回写上述现场截面）

已读 [Claude16:57独判](https://github.com/aba415319ming/quant-fabric/issues/949#issuecomment-7371649337) 和 [16:58原审4切片](https://github.com/aba415319ming/quant-fabric/issues/233#issuecomment-7371670538)。根席现采用稳定策略类读取已验签规则数据、每币净目标与原单写者为主路；按出生owner保完整双退出栈改为备用。

该主路是待接线、待原生验证的工程方案，不是当前 b603b7 已具能力；本报告原源码判别与 PREPARED/未启动结论不因此改变。稳定类不能消除旧类三仓的身份迁移、订单恢复、费用归因、完整止损和持久账消费者义务；切换归因记录应追加，不改原成交和实付费用。上面实验只定位现有 selector 早退，未验证新主路，也不把“有持仓”推成永久不可换包。
