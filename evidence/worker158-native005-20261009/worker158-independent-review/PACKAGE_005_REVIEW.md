# Worker158包 / 单次005调用器 / Collector R2限定独核

2026-10-09 北京时间10:00后完成；准确UTC见机器结果。独立评审会话`01a11dda-3e0d-79a0-86c5-906f833733db`，不是Builder `01a11dea-f0ee-7b30-b370-23d916676a2e`。

## 裁决

**LIMITED_PACKAGE_PUBLISHER_AND_EXACT005_TECHNICAL_GO**。本次精确包、publisher以及单次005原bootstrap调用和R2结果收集的限定技术资格通过，未发现本次范围的阻断问题。catalog源码沿已有`REVIEW.md`的限定GO复用，没有重复源码测试。

这不是Windows原生通过、实际发布/领取/消费、Hermes/Registry签署、研究资源或资金授权。上述实际行为本轮全部未执行；Windows资格仍为 **NOT_RUN**。Main可以据本技术裁决办理后续实际发布和单次005，但必须通过原现场gates，不能把此GO当作已完成现场资格。

## 精确身份

| 对象 | SHA256 |
|---|---|
| 完整DELIVERY_INDEX | `9546c04eee0a9cff1f541c4866cb30044801abcebe8cca7ba1f975000a0ed8f7` |
| 158 ZIP | `69db32095b5ede5eff291e45ca87c9f33da9c80a86904cc97876b656f7696400` |
| 158 manifest | `3ecddbfecb4901608696f40fed636d190c1f7c9418b4ec413ef378236ff7ba3e` |
| publisher | `d0fef04f1128dfaf779cba51d589335815a0f5dd6ac69f71136b096368e14da4` |
| client | `ea728aaa94828d776b69158cd7cc44c3101121ff16637ff10d0f604b93eff164` |
| 实际005/v5 helper | `00457befae2c2dbcd595e23ccefb4c7e82d8d559f59cb0a0d93a6cfbcd9aa591` |
| 已核catalog custody | `daad8f24af2c8e6a30cd3d63616b29dde7d889402df5735cffa9c6825e82c076` |
| 唯一005 JSON input | `0a127d0568b3d0aa3141403571d94a3a8af7a8cfe582f3b84a9b59f6dc5afb31` |
| run_maintenance005.py | `56e774afe96c073e65cbef2ffd9462a123a01c2b852d420d78bd8574152aebcd` |
| maintenance005_common.py | `55125c87c846bbbba15d77e4c30f9d61ced942c918cf89690cfe581c5d5c3e46` |
| collect_maintenance005_r2.py | `4431437084b9ce03ad3ec962201675d460dcde6d87ac0505ffd88cc65f51020c` |

51项交付索引逐件bytes/hash核对，结束时再次核对，无固定输入漂移。ZIP直接解读72个唯一成员，并逐件核manifest；157对照包和manifest匹配原独核接受的`a3090a23…` / `f6d13a81…`身份。本轮只读本地前像，没有把本地前像冒充最新远端采样。

**69件完全相同，3件变化，无新增/移除：**client仅157→158、v4→v5；private helper严格为157实际004/v4原件改005/v5；custody严格等于已独核Cloud新源码。snapshot003原件不变。Cloud随附历史v3/003 helper与包内helper不同，**未用于部署候选**。实际route拒绝旧v3/v4；固定helper拒绝旧003/004 task，不能以保存历史模块为重派授权。

## 原入口、参数与防重复

固定task为`qf-ft-upgrade-capacity-20261007-windows-private-preflight-005`；contract `qf-windows-private-preflight-20261009-v5`；`worker_system_observability`、local-01、Worker1.1.23.158、priority整数30。params是contract加六个literal true保护；`research_only`只是禁止实盘标签，不授予经济执行。

原解释器`/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python -B`，原`research_consumer_bootstrap.py`，原root、scope、owner-scope、entry `safe_task_ingestion.py`不换通道。四项本地前像重新哈希：

- scope `f4e029c922dccd9ecda4c3bdf95d4ceef31d98ce07be7c77326fa9611f6b42d3`
- owner `0e8511608bc1e65c891c3ae4a9544dfe10223315180dd844ff286e15248aea97`
- bootstrap `38d1260c56f1e7b416d01d05d23b4380895f80f9445dd63d5cc93c001bec294b`
- CLI `da3a3e243ea74582085cdfa0052455d6a268715cb8f902d348cc0f514a60bb65`

runner先检技术收据、包收据、单input与四pin、实际canonical包；fresh158需<120秒、包/source/启动owner一致、task及claim均空、generation一致。原bootstrap source为`codex-factory-maintenance-20261009`。先不带`--ingest`完成同身份dryrun，后续同review加`--ingest`；generation变更或dryrun不完整则不调用。timeout120秒，不自动重试。每mode使用独占锁、O_EXCL intent、文件/目录fsync，intent先于调用；进程中断、timeout、skip、nonzero、commit未越过intent水位均不能擦掉intent补票。

caller与collector相比157已验版本，除004→005及157→158身份替换外AST一致。原准入/去重/容量循环既有独核有效范围复用，不重新总审、不执行bootstrap。原生产审批、能力、资源、claim和Registry门仍由实际入口判断。

## 相称行为验证

- publisher逻辑作明确身份归一后与157 AST一致；12个本地隔离场景通过：正例、busy、双锁占用、generation变化、canonical/staged漂移、未合格review、zip已换但manifest未换的中断恢复、已发布重放、命名/最终回执写失败。已发布重放不再次替换包/manifest；原始前像保留。
- 11个route/helper断言通过：005精确分发仅mock、旧v3/v4和003/004拒绝、六个数字1不能代literal true。
- 固定caller 15项、collector R2 13项重放通过；新增7项独立负例通过：持久intent后KeyboardInterrupt、不完整dryrun、同调用锁竞争、旧input改字节、旧commit响应、旧003/004混入及capture重放、错contract intent在读DB前拒绝。
- collector仍先预留16件/4MiB、单件≤2MiB，失败hash/解析不退额度。17×256KiB实际只读16次/4194304B；第17件未读。保留原始UTF-8、LONG、projection hash与declared hash差异，不重构不可逆旧metadata。
- 原测试fixture作为适配层复用，新增断言独立；所有写入限独核目录，socket、子进程、额外DLL及越目录写被audit阻断。没有真实Publisher/SSH/Hub/Windows/模型调用。

## 非阻断观察和实际使用边界

1. manifest的`zip_sha256=adf9a597…`是157沿袭的陈旧字段，不等于158 ZIP。当前client读取`package_hash`，publisher/common也绑定真实ZIP完整hash，故本次不作为新阻断；但不能把该旧别名当新包证明。更正需另固定manifest及全部绑定，勿在本固定交付上静默修字节。
2. publisher用assert实施若干门，Main须使用非优化Python（不带`-O`，不启用`PYTHONOPTIMIZE`）。双锁属于合作式控制，不承诺抵抗无锁竞争写入或断电原子性。
3. 命名包/最终receipt写失败时，本实现会拒绝盲重跑，需对账原事务。中断不等于可删除receipt、重置已耗状态或换身份继续。
4. Main发布前fresh核真实157基线、idle及generation、双锁/无竞争写者；发布后必须实际确认158加载及canonical包/source，再走005原gates。此处无远端readback，不能预报已激活。
5. 005结果可能仍为PREFLIGHT_HELD。须从真实原件区分WinTrust/catalog资格、Job终态、内部诊断、结果消费。失败不是自动重派许可。UNKNOWN只用原collector的`--reconcile-unknown`只读对账。

## 可供Main使用的分段机器原件

- `package158-results.json`：`3ba470d622f7577a48c8b8a490841153594c4f9adf709766e188476c84654dd9`。可按原流程保持字节复制至候选`review/results.json`，供publisher读取；本评审未复制到候选。
- `maintenance-ingestion-158.json`：`9c7528095a784a997103aadfc1d9b21818dd6c9582556f70cd5cde096241b9ab`。绑定上述包review、单005及四pin；Main可按原路径放入`review/maintenance-ingestion-158.json`。已用固定common.validate_review纯函数核字段兼容，不伪造Hermes/Registry/grant。
- `PACKAGE_005_RESULTS.json`汇总两段身份；`PACKAGE005_INPUT_VERIFICATION.json`、`PUBLISHER005_CASES.json`、`PUBLISHER005_RESULTS.json`及`package005-inputs/worker158/*-tests/`保存复现原件。

review harness先前把旧`zip_sha256`误当活动字段的断言失败、ctypes标准库初始化触发审阅guard的失败均保留在`PACKAGE005_HARNESS_CORRECTIONS.json`，修的是独审测试环境/假设，未修改候选来造通过。

Main为下一实际接收者；本轮未向远端或Google发布，也未声称Cloud/Hermes/Dots已经消费。新Windows资格、真实005结果及后续接受须由Main执行后另留证。
