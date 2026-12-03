# 有效期与更快接替：独立判断冻结
席位：云端 GPT 原件审查；未参与 #1064 施工；非 Mini 本机 Main。
冻结规则与源码：aba415319ming/quant-fabric @ bf49c2d0289faf9b133043571f0c9f0e344c8a52。
#1064 观察头：7f2d6eb156bd209ad3b5b56789a1e87f10df3c45，open / draft。
此文写入前未读取 Claude #949 的 7381709022、7381725347。已读 Main 2342/2345 原评论及 #1064 原现场评论 7379415766；这些是原件定位和现场声明，不是签包字节。#1064 PR 正文包含作者复述的独审状态，未将其作为我自己的证明。

## 独立结论与可推翻条件

1. “系统有效期就是固定72小时”不成立。72小时是空仓无成交换包时钟，30天是 Core 通用包生成默认；准入与模型各有自己的绝对截止。运行新开按有效截止停，签包或心跳不能自行延长截止。推翻条件：在实际加载版本中找到绕过 entry_deadline / MODEL_VALID_UNTIL 的有效新开链，或5143原件证明另一种期限。
2. 不能断言5143的具体期限、日内/隔夜入场时相、是否Ridge模型或是否可用RENEWAL。Git没有5143签包，读取的Main评论只列摘要/目录/事件哈希。推翻条件：获得完整manifest+strategy+params+config+evidence、受保护准入与binding原字节、注册与实际加载回读，独立核验后替换UNKNOWN。
3. #1064当前差额是受保护规则输入发布、原Root投影、Worker事务核对、订单边界校验。它尚未闭合实际策略求值→净目标→原订单与费用。不能用“Worker读到规则”当成“规则已接替下单”。推翻条件：同head或后继head给出完整消费者接线和隔离链测试，再给实际版本采用回证。
4. 更快短路应先用既有空仓接替/合法后继供给。若是同配方Ridge的HOLDOUT/RENEWAL血统，可走既有独立保管训练原件+新checkpoint续包；不得延长同一旧模型或把DEVELOPMENT/PROBE冒成RENEWAL。若是其他规则型候选，需要原包+同版费用/前视/递归证据发布新准入，不能假借模型续包。推翻条件：原件显示这个候选的真实类别与条件不同。
5. 找到一个比完整#1064小得多的可复现等待缺口：LIVE准入早于包截止时，EntryGuard按较早准入停止新开；native_test_rotation.consider仍把record.expires_at传给due，若未满三笔且未到72h，它不会仅因较早准入到期即触发空仓接替。主源码两处due调用均如此。最小改法候选是只把这两处LIVE到期参数统一到entry_deadline(record)，保现有空仓/无挂单/未决/候选准入/切换锁规则。推翻条件：实际加载入口另有准入到期强制接替分支，或5143准入截止等于包截止（该缺口即不影响5143）；因此不报现役已停摆。

## 三类期限原件定位

- 包结构：producer/manifest_v1.schema.json要求expires_at，无schema default。
- 包生成：producer/package_v1.py build直接消费metadata，不发明TTL；core/producer/pack_new.py publish_frozen约555行：generated + timedelta(days=30)，有not_after则min；恢复冻结包复核原generated/expires，不刷时间。
- 包验证：producer/contract_v1.py validate_manifest，expires>now且expires>generated，generated最多比now未来60秒；无全局寿命上限。我的synthetic十年有效manifest只在“结构/时钟验证函数”被接受，不代表有签名或LIVE准入。
- 准入：executor/freqtrade_consumer.py _publish_live_first普通HOLDOUT/DEVELOPMENT取manifest截止；PROBE再取min(plan.end)；_live_renewal_receipt取min(package expiry, checkpoints expiry)。executor/live_first_entry_v1.py protected_first_entry要求now<receipt.valid_until<=record.expires_at。
- 实际新开截止：executor/execution_environment.py entry_deadline=min(record.expires_at, LIVE admission.valid_until)；executor/freqtrade_bootstrap.py EntryGuard.allow在新鲜control仍要求该截止未到；执行后效不以TTL刷新control来绕过。
- 模型配置默认：producer/freqai_research.py render(train_days=14,retrain_hours=1)，live_retrain_hours=1，expiration_hours=max(2,retrain_hours*2)=2小时。不是所有策略通用TTL，也未证明5143采用这一配置。
- 模型冻结：core/producer/forward_paper_prepare.py _checkpoint读实际选中configuration_path内freqai.expiration_hours，要求configuration hash匹配导出，然后end=trained_timestamp+hours；checkpoint和validity随包冻结。renderer的valid_until参数本身可不传；正式forward prepare传实际配置算出的完整pair map。
- 模型消费：producer/freqai_frozen_strategy.py populate_indicators按已闭bar时刻<MODEL_VALID_UNTIL，populate_entry_trend同时核已闭bar与当前wall clock；custom_exit保原60分钟规则，不因模型过期停止退出。

## 有效期防的具体故障，不冒经济寿命证明

- 迟到/重复投递旧包、离线后补下过期机会：manifest_expired_or_future。
- 新鲜心跳掩盖已过期资格：EntryGuard.allow取独立entry_deadline，即使control.valid_until更晚仍拒开。
- 同一checkpoint改名、改trained时间、改valid_until伪装新训练：is_forward_checkpoint要求至少一对真实fit_sha改变、trained向前且模型寿命不变；独立native registry/export/metadata保管再核训练原件。
- 模型绝对截止过后继续发信号：同时检查candle close与wall clock。
- 停新开误变成停管仓：旧run可prepare/resume但new_entries_allowed=False；原退出规则仍走，已有仓/挂单阻自动换写者。
- 这些控制防版本/资格/时效混淆，不证明“2h/30d参数是经济最优”。参数若要延长应有同口径前向效果比较，不能把协议默认直接视作最优。

## 已实跑的最小实验

脚本：expiry/expiry_probe.py；输出：expiry/expiry_probe_results.json。云Linux/Python，冻结Git字节逐一核Git blob SHA；AST仅抽取原函数，synthetic输入；无签包、无交易所、无生产。
17/17断言通过，含：
- manifest无全局最大TTL，但等于expiry即拒；
- 新鲜control在准入前1秒放行、等于准入截止拒；
- 同条件空仓rotation仅给包expiry返回None，改传effective entry deadline即EXPIRED_PACKAGE_FLAT；有仓/有挂单仍None；
- 真新fit同寿命可续，旧fit改名、延寿、过期均拒；
- 模型时钟或闭bar越界不读费用也不发entry，原horizon exit仍返回。
原仓已有回归指向：tests/test_live_first_entry_v1.py::test_selected_receipt_ends_first_entry_before_package_expiry；
tests/test_r55_ordinary_test_rotation.py::test_expired_flat_package_can_refresh_before_72h_but_never_forces_open_position；
tests/test_freqai_frozen_strategy.py::test_absolute_model_expiry_suppresses_new_signals_but_keeps_original_exit；
tests/test_forward_paper_prepare.py::test_model_config_and_absolute_age_do_not_reset_on_prepare_retry。
上述原回归本轮只读，没有把它们标为已跑。

## 需Main提供的最小原件（非向Owner要权限）

5143完整摘要；intake原manifest/zip；runs.record/input binding；live_entry_receipts/<fullsha>.json；其decision引用的独立freeze/evaluation/注册原件（若模型则实际注册表+配置+export+metadata）；loaded_runtime与动态control的源时刻。Main2342给的保全定位ledger2341-2342-retirement-and-research-originals/OWNER_EVENT.json及SHA256 28043a...是索引，尚不能从此云工具取得它引用的原件。
Main2345在23:26 JST的“准新开/0仓/0挂单/PASS”只用于描述该时刻作者回报，不替代此刻现场或信号触发原证。

## 更快最小执行顺序（建议，未动生产）

A. 读回5143三类期限与下游实际门禁deadline，判断有没有真实截止缺口；同时读取当前已经PREPARED的后继，按原准入取可用集合。
B. 若准入截止早于包截止，给原施工者一个两处调用参数的expiry修正候选，先用原snapshot整链回归核空仓接替、未知订单恢复、期限跨越和不强平；此项可独立于#1064完成。
C. 同时按候选真实类别走现有新包/新准入，复用未变同版评价原证；不对旧包/旧准入续写时间。
D. #1064继续完成净目标/订单/费用，待其解决带仓并行规则迁移问题；不把其未完作为空仓合法后继的前置。

