本包是原 Source24 Cloud 任务的两个具体增量，不创建另一工程任务、控制器或调度器。

`governance-request.json` 绑定 policy-reference-r1 的 `research_supply_migration.py` SHA `fa115249b75138f82eafc6d19864c4c1bb6c60b296535d23a6afcef01f8ab72d`、原 payload `3de8b2fcacb2e008895768da3f9c45486c646ec8`、metadata `1a917ce00f1ee6c75b7a7a8745543df16bae5e97`，以及原已接受 wrapper `f65722a48ae71b72d3877adb2e7a15c2262ea57532f2ebbf2f176985af000cb9`。它不是此前269a检查CLI的接受请求。`target-manifest.unsigned.json` 列原10成员、24源、scope、三descriptor、资格迁移及唯一已接受loader；历史正文不重复导出。十成员和24-source pin在本地逐项核对，历史远端回证复用；此检查不是对已接受wrapper的新签署/HMAC验证。

旧 scope 绑定旧4732迁移源，新候选是fa115且改变引用它的descriptor身份，所以工程判断是“需要适用于新hash/scope的接受”，不是新Hermes裁决。原accepted wrapper正式正文/Registry由原角色消费；我们不复用旧签名、不构造未来receipt，不把资格判断变成放行。建设审阅无需目标未来签名；实际采用仍须独验、Root/Registry、锁/CAS、恢复、全部四launcher新scope绑定及runtime资格。unsigned review清单完整；尚未发生的signed adoption工件明确为空，不称最终可部署包。

原生持久路径已核到官方固定f97608f：`kanban create --initial-status blocked --workspace scratch --max-retries 1 --max-runtime 150s --idempotency-key ... --body-file ... --json`。原create在同事务写blocked状态和blocked事件；原recompute_ready保留sticky block；claim只允许ready CAS；原show读task/events/runs/result。四个选定原函数反例在合成内存SQLite通过，非安装CLI实跑。默认dispatcher会用chat启动模型，goal完成也可能调用judge；不选这些路径。原delegate_task直接构造并执行子AIAgent，completion claim仅投递完成事件，不能伪装治理领取。

`native-entry-contract.json` 和 `native-task-body.md` 可由原Hub协调在现有board、当前角色和已核安装源下消费。Cloud没有Hub/Hermes原生提交工具或SSH，本轮只在获准私有Git交付；实际业务任务登记/领取/裁决均未发生。不得为“已提交”在Cloud创建假生产DB。原协调所需最小现场资格：原entry/home及已有board/schema身份、四个kanban安装源码身份、同key无冲突及现役原结果消费者。原CLI connect能迁移schema，create的key查找在写事务前，故需原有单写者接入；UNKNOWN写先回读同key，不盲重发，也不新建board。

Owner费用来源已绑定19:47:52Z的Sentinel_0dd045…和17:59:15Z的具体提案。金额已批准，2026-10-07T04:00:00Z截止、现有余额、官方deepseek-flash、最多1实际请求、最多3CNY、零重试/充值/订阅，150秒只停止等待不取消计费。原952ae706 BudgetGuard在最终HTTPX层核完整body≤131072B/route/model/tools/marker及输出≤8192；它只有进程内计数，不能单独证明原Owner批准跨进程累计只耗一次。原两已耗探针/旧研究库存均不复用。原协调须验证独占持久intent和全局消耗、现役executor/完整输入以及输出含reasoning的计费帽，随后才可启动可选治理调用。当前后者文档fetch超时，未假填通过。费用UNKNOWN不写0；本轮Provider调用0不代表历史或未来费用0。旧generic engineering资源适配是候选，不当已安装后端，不要求这次新目标未来自身签名来构造/登记请求。

`execution-contract.json` 是一个实际候选：关闭后的期货/mark基差正在向零收敛，且lag1期货价格方向确认该收敛，才在fresh conjunction上进入；对称反向条件退出。五个feature都参与信号。相对旧basis-z family增加“收敛与期货方向一致”的可反驳关系；不靠重命名或修改window报独立机制，不宣称历史去重已通过。原context无canonical parent_trial，因此不伪造MECHANISM_IMPROVEMENT接收envelope；原consumer需合法绑定parent或明确采用关系，候选合同本身已可审。

实际以原task96a119、manifestbb1dc2、policycd29及原request451428为输入，调用完整原strict_validate/_validate_dsl、feature_scope、原保守feasibility、renderer，再执行原生成的六个dataframe方法。48 OHLCV+48 mark逐行保留，无fill；5个long/0个short原始触发，所有五个特征有有限值。counterexamples：未用feature拒绝、std<0不可能条件拒绝、当前/未来价不改当时及过去信号、missing mark和zero denominator不填充不进入。正式startup240，当前preview正式可用行0；原9984全历史、真实Freqtrade informative merge、Worker/回测/PnL/OOS/实际funding均未运行。切片触发不是收益或正式经济资格。

实际命令/身份/首次失败在local-execution-receipt.json；四个native状态反例在native-mechanism-verification.json；生成结果在consumption-result.json和preview-execution.json。不会重跑旧材料R2/R7或旧source24套件。工程旧R7现场闭环继续保留，不由本包重开。

实际运行脚本位于原Cloud隔离工作空间。复现时按source-map指向已有固定Git原件，native四文件从官方f97608f读取并核native-source-index，不需要复制大环境、生产秘密或新Provider。测试不导入dispatcher/AIAgent/生产loader/Registry，不建立runtime marker。

交付：原分支 codex/source24-loader-offline-20261003。manifest为engineering_custody_only；payload和metadata提交分别记录并逐件远端读回，生产execution=false。没有合并、部署、queue写、签署、001再生成、002释放、Worker或新经济执行。
