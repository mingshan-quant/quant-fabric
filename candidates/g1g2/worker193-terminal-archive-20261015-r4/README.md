# R4 精确终态归档限定候选

原 R3 的 HOLD 保留；不改生产配置，也不推断原 cwd。R4 保留原更强路径，另加固定原件的限定资格与归档模式。

先仅运行：`python recover_original_terminal_state.py --qualify-terminal-original`。

只有 Main 核真实资格与独立裁决后，才可请求同一原件一次：`python recover_original_terminal_state.py --archive-terminal-original`。

限定分支仅适用原配置缺少 outbox_dir 的固定事故；已存在但无效的键仍拒绝。两个已知 C 盘候选根只作保守反例检查，不冒充实际 outbox 身份或穷尽性。存在的同任务未决/冲突及读取拒绝仍 HOLD；未知 outbox 保持 UNLOCATED_UNSETTLED_PRESERVED。

原 canonical 完成与释放、claim/gen/result/details、完整 state SHA、无 retained 预留、原 byte0 锁、原指针/193 源码、D 副本、原生 handle/fileID/无覆盖归档、最后 CAS、PREPARED/COMMITTED 与未知结果语义全部保留。没有普通本地 release/settle、flush、费用、重启、claim、send 或 runtime 接受。

原 Task 查询 ACCESS_DENIED 保持停止，不经替代查询/身份绕过。R4 本身不读取该 Task。新 Worker195 的失败回退 NO_GO 独立处理；本候选不改变它。

测试为隔离模拟，不是 Windows 实测。实际资格、原件归档、原 Host 后续行为、30 分钟稳定与 Hub 消费分别取证。不得把源码通过或归档回执当运行/研究接受。
