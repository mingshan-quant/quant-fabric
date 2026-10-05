# 日报缺指针窄修 r7

同一 Source24 任务、原分支，基于 r6 metadata `9e5c908ebc2fc3c9c0bf40d6d8939d55f98f9033` / payload `f2feafb730328bb9801bc04dbc5e79de8b66f3ea`。原包不改，不重跑作者11项/旧59项。

真实接口复现 Root 反例：旧 seal、revision1 JSON/MD、MAIN 存在，删除 current.json 后 r6 收集一次，生成 revision2，标 INITIAL_AS_KNOWN_AT_SEAL，无 supersedes，read_ready 返回 READY；旧字节仍原样。该反例在隔离临时目录、旧固定原件及明确合成 collector 中复现，不称现场已丢指针。

最小修法选明确 HELD，不自动猜历史最新版。仅改 generate 的原守卫：read_ready 无法绑定时，若 current（含断链symlink）、任何旧revision成员或实际原 MAIN/正文/revision_delivery 已存在，报 EXISTING_REPORT_IDENTITY_NOT_READY，先于封口、采集及新revision写入。此 guard 在原 generation.lock 内运行。只剩初次 seal、没有任何旧报/正文时仍允许首次生成；正常绑定指针上的合法 material correction 保持 supersedes、LATE_CORRECTION 及原 revision_delivery 请求链。没有放宽读/投递身份 guard，没有新增恢复器或scheduler。

5项窄测通过：r6反例、4入口缺指针HELD、7类残件/断链指针HELD、空目录及seal-only首次生成＋合法补正、generate以外函数AST全相同。collector/sender/子进程受禁，持久操作仅临时目录。初次fixture把原补正目录误写成别名导致一项失败，原输出保留；随后按原真实 revision_delivery 路径修正。Shell首次因尚不存在的工作目录未创建进程，也在回证记录，无未知写入。

当前晨报 MD4279B/current397B/seal415B 已从 Root 有界补件按原哈希恢复核对，原文不重复入本交付。delivery只有去敏投影，完整JSON和原delivery/message尚缺；不称20261006全量复放。原MD已有中文/UNKNOWN与费用估计限定，本修复不增加经济信息。

运行闭包：本次 operating_report.py ＋ source-index.json 引用的原 r6 reporting_front.py 与 r2 三模块，正文不重复导出。仓库路径不是实际 runtime；Mac核实解析加载身份并办理原适用独验/现场接续。缺指针恢复需要当前真实链、原件、排他/CAS与原治理；候选仅HELD，不能用旧指针转述冒完整恢复。不得发送、部署、模型/费用调用或放 request002；financial HELD 保留。

限定命令：`PYTHONDONTWRITEBYTECODE=1 python -m unittest -v test_missing_pointer`。QF_REPORT_R6 指原r6目录；继承原 QF_REPORT_R3/QF_REPORT_R5/QF_R2_REPORT_CODE/QF_LIVE_INPUTS 绑定，详见 source-index.json。
