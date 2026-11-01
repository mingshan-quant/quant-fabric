# 旧本地只读合同 A（非 Mini 现役运行说明）

下文保留该模式的原边界。现役 Native TEST 源码见[Node入口](../../producer/node_runtime_v1.py)，实际采用与业务状态读[02](https://drive.google.com/file/d/1qsrLm6tpgKmN-vxbxAIKIu2fqib5U1bl/view)；不能用本合同的“未采用”描述当前 Mini。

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

B1仅提供loaded/engine/frozen-job/cache-only readiness；原runner及CL逐字保持Main，local_replenish仍无条件拒绝。新的读取接口不分配item/attempt、不发件。固定Host须先钉commit、r53-mini限定tag、manifest原字节SHA及ARM64镜像，核实际模块路径/源字节/函数体和实际引擎版本；当前38源安装政策未覆盖全部接口，缺件拒绝。

缓存只读原freeze、原下载ledger及exchangeInfo三文件，分别核完整SHA与固定元数据身份；无凭据读取、外网客户端、下载、cache-miss回退或账写者。监听入口默认关闭；只有经审固定Host专用内网可启动且不得发布端口，本轮未启动。缺缓存/错账明确背压，不循环补拉。

B2再以这些固定API一次接原runner/Loop/CL派生pin、阶段隔离/原ZIP、计数恢复和后继。17项惰性prototype及226592B超限原件保历史，未作为B1执行证据。实际研究、S6耗尽、分析签包、raw/wire hash与单槽交接仍待，SOURCE_ONLY不作业务恢复。

B1核caller globals、canonical/package同一对象及所列S/C/H/I/T关系；不覆盖全部非literal/导入绑定、runner引用或双名store，须B2闭合。安全单读核size/SHA并编译；普通函数核code/globals，仅S.lock允许已核stdlib contextlib一层wrapper；literal逐type/value核对，FIELDS仅固定初始化。cached pyc存在即拒只是时点检查；Host须dont_write_bytecode、新空专用pycacheprefix和resolved路径，-B不代证明。readiness核同快照唯一candidate、冻结fields及item/attempt/status，item不撞其他历史job；reservation_only要求调用方持原core-write锁，不自锁、不代claim。guardrails二读、可变literal活性、分配高水位仍待B2；引擎仅metadata，镜像与listener待Host回证。
