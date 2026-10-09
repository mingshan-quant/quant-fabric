# 恢复1124限定独立观察回证

时间：2026-10-09北京时间11:24:50、11:26:55、11:27:36（UTC分别03:24:50、03:26:55、03:27:36）。
结论：OLD_0215_RUNTIME_RECOVERY_OBSERVED；原R4恢复终态有效、旧gateway与QQ连接恢复得到限定独立旁证。不是0.21.6升级接受、Hermes业务签署或Registry消费。

## 原失败与影响范围

- W3窗口1791515217538322631，原件SHA256 7a72eabcad278976b3d908ec25619d82298f10562674b6684c9d621cc8204fd6。600.258415秒总上界触发PHASE_DEADLINE_KEEP_STOPPED；completed_phases仅snapshot，phase_sequence_passed=false。returncode=0是已完成snapshot遗留，不能覆盖cutover失败。
- 原子进程260676收到SIGTERM并reaped，原生returncode=-15。descendants_proven_absent=false如实保留，不能仅reaped推断全子树证明；Main新恢复的DRAINED另有空holder/inflight和停止态依据。
- 原失败处SHADOW_MIGRATION及76973bac...身份来自Main原回证/recover_actual.py固定约束。本独核第一次小文件reader以256KiB拒绝实际840017B journal，保留RuntimeError读取缺口，不冒作任务失败。后续仅对已stat确认的840017B事务元数据作一次1MiB有界读取，未读取DB正文。
- 已绑定R4源码3950817e7abfcb5a05d5b1f56c021ac47fa2207f88f7127bf421aaaddb04269a表明SHADOW_MIGRATION在shadow restore/migration，随后才生成target、PROMOTING_KNOWN_GENERATION并写live。新恢复journal仍target_present=false、实际pointer/wrapper为旧版、candidate PM binding不存在，与未promotion相符。不能据阶段名进一步断言耗时发生于SQLite迁移的哪一条语句。
- 初次11:24:50观察gateway PID0/failed；dashboard和oauth receiver原inactive；API82228和daemon6959均active、NRestarts0。维护期间gateway/两个cron与发布入口暂停是受影响范围，不把健康API/daemon一并写停。

## 恢复原件与实际进程

- restore窗口1791516199718792832原件SHA256 506728965260e00164cf2d496d6483b81e909c673f94bf5cc2c18a22d9bcf225；102.5957117秒、phase_sequence_passed=true、returncode0、completed_phases=[restore]。
- journal完整SHA256 e15d6dbd00fff67a55d04b9cd36e8deb51a44ccb5e432f2022ef64d0266f97d3；事务70083899197b4972a9f5db9f8989c30d，RESTORED_SERVICE_STILL_STOPPED。读取前后inode/大小/mtime稳定。
- SERVICE_RESTART.actual.json SHA256 a50c327494ab54654b1e474bb4f9ae74900932e52ca15cf7244343e0b12a5a04：Main11:25:21启动原gateway，独核没有执行start/stop。
- 11:26:55及11:27:36：gateway PID264235 active/running、NRestarts0，start_ticks=16161479保持。旧source pointer与git HEAD f97608f178d1ffeca59860195ab7da295f7c8e5f相符，旧0.21.5 launcher和QQ adapter精确hash相符。
- /proc exe及设备/inode对应原CPython3.11.15-sqlite3.53.1解释器；cmdline实际含旧venv/bin/python与相邻gateway/run，cwd实际为旧source。未导出其他argv或env；没有把这些外部观察扩大为全部已加载Python模块的内存证明。
- wrapper与原baseline c8a99f87c404b090a9063fa1ce84e1bcd388205e4d7e7ab65d4a2e6e522ef6dd一致，candidate PM binding已不存在。

## C1、QQ与旁证

- CONSUMERS-S1的7个固定生产对象全部hash匹配：dispatcher、双代bindings、v2 guard、guard wrapper、dashboard unit、canonical notification dispatcher、knowledge consumer。双代selector数据实际选旧source，其launcher/adapter身份相符。只校身份/绑定，不执行业务consumer或外发。
- gateway_state.json 774B、SHA256 42f09a0947d88be35a0c9521e39c571b08bb45e9f0b5efba85f616f64bcbfa35，PID264235、gateway running、QQ connected；mtime约11:26:33，晚于本次启动，非旧PID残留。
- API82228、daemon6959 active/running、NRestarts0；dashboard/oauth继续原inactive，没有无故启用。无HTTP探测，故仅服务级健康旁证。
- **guard摘要仍陈旧**：hermes_qq_patch_guard_latest.json SHA256 07668d65f9f1208ed4eec6adfedde722b7193e28b5d3858249b527e1f27fb0ff，mtime北京时间06:01:11.951523，status FAIL、official_version=false，早于11:25:21恢复。不可据此认定本次旧版失败，也不可声称恢复后guard已PASS。本独核不执行会写状态的guard；由Main沿已适用原guard入口刷新/核对后，再按原职责决定解除keeper/cron。

## 不扩范围与下一接收

Main恢复已执行完整字节验证，本独核复用匹配源码与真实终态凭据，不重复hash大DB、不复制库、不改原窗口/候选/生产。两cron保持暂停由Main控制；11:26:55 keeper263159仍存在，未由本独核释放。观察器原COMMITTED gate和hash 9a03629187c894a629e6cdfe61b2fee096846a611b9afc85ef52f1c54a386503完整保留，本次另用RESTORED限定读取，不套新代资格。

下一接收者为Main：旧版运行/QQ恢复已有实证；剩余是当前guard原链刷新及Main维护退出记录。无Owner新增操作、无付费模型、无业务网络、无Registry代签、无后台新任务。费用原HELD不变。0.21.6升级失败与后续工程返修仍保留，不因恢复成功改写升级通过。

