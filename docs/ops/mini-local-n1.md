# Mini 本地合同 A（无执行入口，未采用）

同一候选按合同 A → 原 Loop/runner 执行 B → 固定 Host 串行审查，中间不采用。A 只冻结 DEVELOPMENT_ONLY 预登记并保留原95。local_replenish 在任何写入前拒绝：不分配编号，不发布 source/batch，不向 supply.jobs 发件。RESERVED 会被旧 Loop 领取，新 LOCAL_RESERVED 又不兼容旧 C/L0/槽位读者，不能用新状态冒隔离。无 run/recover/outbox 执行接口。

完整链同版高审、CI、固定 Host 采用通过后，Main 才能调用显式预登记入口（现在不执行）：

```sh
QF_LOCAL_RESEARCH_ONLY=1 QF_RESEARCH_CONCURRENCY=1 /FROZEN_HOST_PYTHON -B /qf/runtime/producer/runtime_context_v1.py --root /qf/runtime --preregister-local FROZEN_INPUT_VERSION
```

FROZEN_HOST_PYTHON 必须由后继 Host 冻结实际绝对路径；当前未采用，不能照占位符执行。原安装目录 producer 是正常导入来源；不能直接加会移除脚本目录的 -I。Host 还须核进程实际加载的 C/S/I/H/semantic/closed_jobs/adapter 与固定 manifest、期望 commit/tag，当前自洽门不作身份或采用证据。

固定24h收益符号、long-only、1x、最多持有24h、止损-3%、无ROI；留出NOT_DECLARED、正式资格NOT_EVALUATED、资金证据UNKNOWN入冻结身份。至少两整日且预热严格晚于旧stop；官方2026.9裁剪含stop。递归配置白名单拒未知非空字段，经济投影不含路径、传输或凭据。身份排除提交、注释、时钟和nonce；别名返回原绑定输入，不另计试验。丢pointer有不同计划或孤儿source即拒；同freeze-only恢复须除binding外逐项同当前期望，保原文件字节。

Host 须把 adapter/package init 纳固定 manifest，并封原95完整原件。freeze/local_trial_base.json 为 schema_version=2、kind=PRESERVED_ORIGINAL95、original_jobs=95，jobs_sha256 保原95 canonical SHA，identity_sha256=historical_identity(原95) 的 digest，initial_statuses 为原95状态。仅包生命周期字段可变，原结果/退出/输入/经济身份不变。原core锁下以独立≤16384B state/local_original95_status.json 记录已观察状态高水位，不写研究账；LOCAL_RESULT_READY 可到 PACKAGED，HISTORY_RETEST 可到 LOCAL_RESULT_READY/FAILED/PACKAGED，FAILED/PACKAGED 不回退。未知暂态须等原写者处理；丢高水位拒绝，不重置。备份/恢复必须同保原标记、原95原件、高水位和所有本地冻结件，不能恢复后清除这些证据另造计划。

A 无编号分配函数。B 发件前必须在原锁取全部 job.batch/last_batch/freeze、job.item/目录/RESEARCH_ITEM item 最大值，不能只数当前目录。continuing_plan_id/DEVELOPMENT_ONLY 与 input_version 排除旧 KEEP→OOS；旧 Loop/P 没有完整本地禁签门，因此 A 不发件。B 须关闭实际路由、签传、SideWork、旧OOS和Windows fallback 后经同版高审CI/Host采用，A不代替。

jobs_sha256仅记原95原件指纹，Host采用前须对照原件，不作当前生命周期digest。原light打包可能改result_sha256，B须分清原结果与传输hash后另审，A不放宽原结果身份。local_dev_trials由B定义唯一写者；A无新执行所以当前为0，历史95及global UNKNOWN不重置、不与Hub3363相加。L1短窗和跳过分析不算经济资格；无新合同则WAIT，自动下一输入和实际任务仍待后继，源码通过不称业务恢复。

B1只增加原runner的本地执行合同，local_replenish仍无条件拒绝。固定Host须先绑定source_commit、r53-mini限定tag、NODE_SOURCE_MANIFEST原字节SHA及固定ARM64镜像；执行前和每阶段核真实已加载模块路径、原字节和函数体，实际Linux/aarch64/Python/FT等版本核同。当前38源安装政策尚未含全部新接口，缺件拒绝，不作中间采用。

公共代理仅重放已冻结exchangeInfo缓存，原freeze及下载ledger分别钉完整SHA；无外网客户端、下载、miss回退或账写者。服务只能在Host固定内网、不发布端口；本轮不启动服务。每阶段独享userdir/产物目录，仅一份新ZIP可提供指标；stdout表和mtime不能证明新执行，已存在/未知/篡改产物须对账，不盲重算。子环境去除代理、Freqtrade环境配置和Python路径注入。四阶段惰性夹具不算实际FT或经济证据。

B2仍须实现原Loop唯一领件/编号/计数/恢复和后继；B1不签包、不上传、不调旧OOS，不开放LOCAL job落legacy。same-input LA/recursive、S6自然耗尽、原light/raw hash映射、单槽平仓交接和Host实际隔离/固定采用仍未完成。
