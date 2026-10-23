# 工蜂固定 Core

本版从已采用的9018402c前向更新：九件固定代码，四件CAS替换，仅`input_versions.py`首次新增，其余核同。原八件版仅作为尚无新输入任务时的恢复版本。新增下载入口保全原下载字节，另按预先声明的完整UTC日区间冻结研究快照；两者完整hash与占用同账，2GB仅为下载数据上限，不是研究产量目标。

原范围耗尽且资源允许时，原循环自动补充新输入。初段20260901至最近完整UTC日，此后只用未使用的至少两个完整日，仍按原三族冻结参数研究；上传与反馈线程继续。两次下载失败后仅停下载支路并给原证。新输入或任务已发布后禁止直接回旧runner/pack；先pause_new保在途、数据、账与outbox，保留输入兼容解析再前向修复。

Main从已收47件源码核出最小运行闭包；Harness按认证HTTPS固定工件现场采用。`release_template.json`记录收到的旧hash、替换hash和原不变依赖；构建时从不可变Git commit取字节并生成`CORE_MANIFEST.json`，候选不冒采用。

运行仍为原`qfthin-research-loop`任务：VBS等待cmd，cmd以原FT2026.9解释器启动`producer/loop.py --resident`并返回真实退出码。原15分钟触发只唤醒/恢复；不新增任务，单实例锁保原研究。现场先核原任务MultipleInstancesPolicy、ExecutionTimeLimit、电源与身份，不能由Task返回0推研究成功。

安装：新D盘暂存目录核认证index/commit/zip及全部文件hash；核当前进程出生时刻、锁与在途，确认任务边界。九件按清单逐件核旧hash：`keep_verified`只核同不写，`replace_cas`先备原字节再完整替换，`create_if_absent`仅用于清单明确的首次新增；任一不符停止采用并保现场。不得将已采用的`supply_core.py`当首次新增覆盖。`research_control.json`只允许schema_version=1和布尔pause_new/pause_upload，已有异物不覆盖。数据、keys、items、账、B8/B9、outbox原样保留。私钥内容不出本机。替换磁盘文件不代常驻进程加载；原任务安全边界重载后核PID/出生及加载源码，短空档如实记录。

依赖已实测FT2026.9/Python3.11.15/psutil7.2.2/cryptography50.0.1；部署仍须现场核相同解释器。启动前CPU<70%、内存余量≥25%、磁盘至少5GiB且5%，一并发。温度/换页未知；commit采样不是Job硬帽，不冒长期资源验收。

验收：同一原任务自然运行、原进程路径/源码hash、程序自动B10/B11父子链与真实回测/Hub回执；两次耗尽、长作业控制轮询及一次在途恢复分证。RUNNING不是结果，完整ROUND_CLOSED反馈才幂等消费。上传失败仅退避上传；缺研究证据不以CI充数。

恢复：新批次生成前可在安全边界还原该版本精确备份。已有新账/子进程时先pause_new、保当前结果与所有账，对账到安全边界；不得盲启旧loop覆盖新continuation或重算。止点只停producer新增工作，214/Host/Guard/Hub及原持仓退出不动。未知子进程退出标RECONCILE_REQUIRED，不复算。源码回退不倒账。

研究仅冻结三族既有IS坐标/窗口；按原规则判KEEP的完整结果可一次进入同参数、同成本的冻结OOS验证，不据OOS调参。实际ROUND_CLOSED未有合法后继时保留原事件和待办责任；历史错误消费与游标保留，前向followup关联新后继。两折和UNKNOWN只作TEST。范围耗尽给有据等待与下一自动检查，不以重复组合凑字节。签名器沿本机受保护原件；不重签旧outbox，不自动晋LIVE。容量拒绝仅有界退避上传；旧未分类422按单件CAS取诊断，不批量清状态或重试。
