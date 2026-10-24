# 工蜂固定 Core（R41 候选）

Main 独写 Core；Harness 仅按认证 HTTPS 固定包在 `D:\qf_thin` 任务边界采用。本候选接已采用 `a3d32aab`，不是采用回执。214、Host、Guard、现役交易链与原任务保持。

先核 `CORE_MANIFEST.json` 的固定 commit、完整 hash、全部旧文件 CAS 和不变依赖，再核同 commit 的 `feedback_state_component_v1.zip`：仅 `producer/feedback_state.py` 与 `COMPONENT_MANIFEST.json`。helper 只在不存在时新增，或已有字节完全相同时保留；其他已有版本拒绝。先备可恢复原件并完成 helper hash 回读，再替换九件 Core；任一旧 hash 不符就停止本次采用，不覆盖现场差额。50KB 工件帽保持，取件不代安装。

原 `qfthin-research-loop` 单实例常驻；原15分钟任务只唤醒/恢复。确认无研究子进程在途，保旧 pending、游标、数据、keys、账与 outbox，短空档如实记录。VBS 等待 cmd，cmd 返回真实 Python 退出码；不由任务返回0推研究成功。新进程必须核 PID、出生、路径及实际源码 hash。

反馈根控制/单记录仍≤524288B、总预留≤4MiB；按 key 小记录留存，已接收处置与新增接收分开。源库≤4MiB，首完整 GET 只保一次，后续逐事件保有类型的不可变见证；有限预算耗尽不冒无限持续。sequence 仍为 trade_id，整流覆盖 UNKNOWN，原游标不跳缺口。无候选/队列满不能阻后续接收；拒绝原因有账，接收不代应用。

SideWork 显式协商 gzip；线字节≤50000，逻辑缓存≤262144、解压比≤64，单成员/CRC/双 hash/缓存代际核同。原始线字节与解码 JSON 分列，错误只阻新增 ACK，旧已接事件继续处置；不截断响应冒完成。

普通未晋级结果走有界轻量结果，同候选原判决不改；旧整包不重签，容量背压只退避上传。原新数据支路仍要求未用的两个完整 UTC 日；历史支路未包含在本候选，不把等待扩成全厂禁研。资源起试 CPU<70%、可用内存≥25%、盘至少5GiB且5%，一并发；温度/换页未知。

恢复只在任务安全边界前向或相容回退。新 journal 一旦写入，禁止旧 `a469` 消费者写该状态；保 helper、原件、账及去重，不回倒 root 或重算。错误退出 UNKNOWN 时先对账，不盲重启原任务。两次耗尽、自然触发、受控恢复、七件真实处置和下一任务后效另交回执；CI/构建不代现场采用或24h验收，TEST 不晋 LIVE。
