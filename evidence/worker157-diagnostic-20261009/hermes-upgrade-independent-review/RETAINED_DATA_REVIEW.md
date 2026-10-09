# Retained R23 data qualification addendum

Review date: 2026-10-09, Asia/Shanghai. Recipient: Main.

## Scoped conclusion

**SCOPED_RETAINED_DATA_RECOVERY_SUPPORTED**。两份原件合并足以补齐本次已有R23保留数据夹具的检查、原生追加及旧版恢复资格；不是把历史 `passed:false` 改成成功，也不是R3原生driver或生产接受。

本独核只读取本地小型原件及其生成代码，未打开、扫描、复制或重跑数据库，未发起网络、模型、服务或生产动作。复核程序为 `verify_retained_receipts.py`，机器回证为 `RETAINED_DATA_RECEIPT_VERIFICATION.json`。

## Identity and completed coverage

- `terminal-result.json` SHA256 `f44f5d40b9ff5220818ed4f422835896c3eb7a6ad2810eab9ee0c5df9d3553af`。
- `append-restore-result.json` SHA256 `393db6990e4c63296aa1f8e8ea09b2c7db9ea6030da2dd4ed761882b1435fed8`，其 `prior_terminal_sha256` 精确绑定上一原件。
- 前件保留 `passed:false`。四项关系检查完成且为0；原生 `foreign_key_check` 完成且无错误行，14.234秒；`integrity_check(1)` 完成且结果为 `ok`，123.594秒。生成器明确比较实际结果，不只统计返回行数。`integrity_check(1)` 中1是报错上限，不是只检查一个页面。
- schema31下原列校验涵盖1423 sessions、93995 messages，与schema30 baseline及恢复后同列指纹完全一致。其他表获全库完整性/外键覆盖，但未据此宣称所有表都有逐行保留证明。
- 前次已完成候选原生reopen，随后原生延迟PM选择退出。生成器只捕获Exception而非SystemExit，finally仍保存失败原件；续接原件记录同一部分session存在。PM原因由续接记录及代码支持，未在本次重新复现私有stderr，不能冒称独立捕获完整旧异常栈。
- 续接为独立fixture HOME补PM绑定，复用原session，原生追加并读回恰好一条预期消息。没有重迁移、解压或复制数据库。
- 恢复前pristine字节哈希 `8480806267c1e9a7b4979fdccb1a1c1ac5c899d07464d9bc8eb403b35ec66c74` 与既有retained-custody源身份一致。仅重命名隔离代际，保留新代际；旧原生SDK恢复读取，schema30、追加消息不存在、原列行数及指纹仍一致。
- 安装记录绑定候选0.21.6 / `818c13be1dc4fd28987e1e881a9408224afd4535`、Python3.14.7与选定venv；旧读取使用固定3.11.15解释器和 `/baseline` 的0.21.5源码。两份launcher定义零网络bwrap及只读baseline，无live HOME挂载。这里依据现存运行原件和调用定义；这些结果本身没有逐进程 `__file__`/解释器哈希或namespace实测字段，不能扩成任意现场加载及OS隔离证明。

## R3 native driver still not established by these receipts

R3固定身份 `b45d73ba94c8ba3e1a31d29dee13d359e7ebc00d42dfb7bef657ec7c8c641d0d` 及七文件哈希本次再次相符。原14项独核技术GO不扩大。

1. 代表性数据续接脚本直接执行SessionDB及目录代际重命名，没有运行R3 main_transaction/store的完整snapshot→shadow迁移→postimage/CAS晋级→PM/wrapper/pointer切换→restore。因此不得把其成功填进R3 driver实际执行栏。
2. Ampere正在做的小fixture真SDK链仍须绑定固定R3源码/解释器、真正使用的PM/依赖路径、隔离状态位置和原生子进程结果。应核实际调用而非mock、仅argv或builder自述；本审阅没有等待或认可尚未交付结果。
3. 即使小fixture真SDK链通过，也不代当前生产冷写入fence、真实writer/服务停启、生产最新preimage身份和迁移后写入安全。Main按维护窗口办理这些现场资格，不应用旧R23覆盖后来的生产数据。
4. R3终态不撤销laterwrites、空restore初始化中断可恢复已有适用独立fixture证明，不因本次数据补证重新全量验收。真实driver若引出新直接反例，再复核该受影响路径。

## Main handoff

对应retained-data缺项可以限定收口；冻结R3 HANDOFF内早期“尚无FK/完整性/追加/旧恢复”的描述保留历史，以本补充及绑定原件更新活动资格，不改冻结文件。当前没有本范围新阻断反例或需Owner动作。

下一接收者为Main：接收Ampere真SDK小fixture结果，必要时交同一独验写面核其身份及未覆盖边界；生产资格、真实服务恢复和正式接受仍由原有权路径办理。本文件不签Hermes、不注册资源、不称已远端发布或已由Dots消费。
