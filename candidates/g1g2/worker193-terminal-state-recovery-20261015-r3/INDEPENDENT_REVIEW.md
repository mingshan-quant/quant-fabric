# 冻结 r3 affected-delta 独核

结论：**LIMITED_SOURCE_GO**。原两个outbox漏检在当前r3已关闭，未发现本次affected delta的新阻断。不是Windows原生接受、恢复完成、已发送或执行许可；原报告/失败链保留，不追改旧hash结论。

## 精确受审身份

- 执行器20695B，SHA256 `d9ab1c71a011c082d041f1c5a1cb2db36f2b91abcc07774ecb4ac36f952c9232`。
- test7685B，SHA256 `31aa28c802518171c6d16da59efed09f564b31314599c85628796a623ef5a5b9`。
- MANIFEST SHA256 `8c31b18cd21a6fbdb8fcf854312aa82938eb3fccdebdd0671339fd1598668401`；七件文件实际bytes/SHA均核同。
- zip21743B，SHA256 `587db55fd5771f0814a865b2e7392d8a3ac561cd6c315114cb74950a9ee38afe`；manifest及七个成员与当前实物逐字节核同。检查末尾源码/七件未变。

## 两反例关闭

1. 执行器第259—270行同时查conflict slot内hold.json和original.json。缺hold的同任务original.json抛 `SAME_TASK_PARTIAL_OR_CONFLICT_ORIGINAL_RETAINED`；原文件未改、未补造hold。
2. 第246—252行分别核顶层、payload及identity的task_id；空或冲突payload不能遮蔽顶层同任务。原反例抛 `ORIGINAL_TASK_OUTBOX_STILL_PENDING`。

受影响核对：只读实际outbox_dir派生的两根、一级conflict slot，保留4096项/32MiB/10秒界；无关old7953/UNKNOWN原件不需结清且不修改。普通空outbox无写入。原scope、旧票、费用、任务或7953不因本修正改变。

## 验证与限定

冻结r3作者11项离线测试通过；本Reviewer只导入冻结副本定义，独立6项delta测试全过（两原反例、冲突payload、nested identity、无关UNKNOWN保留、空目录无写入）。详细日志与sourcehash在CHECKS.json。测试仅写本review目录夹具，不调用executor main、Native构造或Windows API，不导入Worker、不碰实现。

Main关于V1安全投影缺release_dir的疑点已撤回，本轮不复开；Main报告冻结lifecycle保留pending release_dir且作者另核三种实际ABI，本Reviewer不冒称亲自重验。r3继续在qualification读取真实原config/pointer/source；未猜字段、未生成r4。源码与包交接保持当前冻结字节。

运行状态来源是 **Main工具/委派报告**，不是人类Owner直接测量。Main报告Mac锁屏阻QQ实际发送仍未解除；这里只记录包可保留待同原通道发送，不声称Harness已收/执行，不把锁屏变代码阻断或新权限门。其余Hub/Cloud继续与本源码结论不冲突。

Windows实际MSVCRT实例锁竞争、ACL/共享与句柄rename、固定原state/hash/保存件、真实config/pointer/details/outbox及rename前后读回，仍由原Main在现有权限下做现场资格/结果验证；mock不代原生接受。未执行生产、未SSH/QQ/Hub外发、未改实现/账本、未添全历史或未来费用前置。此GO仅覆盖上述受影响范围和精确hash，不扩成全系统新验收。
