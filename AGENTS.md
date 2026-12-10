# Fabric 工程入口

按AGENTS.md续接quant-fabric。**每次唤醒先读[路线图](docs/ROADMAP.md)：角色、常设规则与工作顺序只在那里，按其“三、目标指标”取属于自己、预期影响最大的未完成项（第 1–4 项优先），先查 open 的议题与 PR，在该项议题认领（一事一议题）再施工，做完在同一提交里更新状态；聊天指令只能通过修改它生效。**先读[目标和授权](GOALS.md)；[#233](https://github.com/quant-fabric-labs/quant-fabric/issues/233) 是讨论区，工作顺序与状态只以路线图为准。从当前项取责任席、原件和下一验点。仅本机 Main 负责 Mini/Hub 现场及实盘开关。核保护主线、实际写者、在途及未知回执，按真实席位接续。本机 Main 从Hub原账 `/var/lib/quant-fabric-r51-engineering/OPERATING_LEDGER.json` 取现场事实，核节点实际加载版本和配置。有效在途沿原身份，云端缺现场原件写 UNKNOWN。

- [③ 必要保护与验证](agents/OPERATIONS.md#保护与验证)。规则全貌在 [SOP](SOP.md)，研究和业务职责在 [流水线](PIPELINE.md)。
- [⑦ 席位与审查](agents/OPERATIONS.md#席位与审查)。[职责](ROLES_SCOREBOARD.md)链接各席实际正文，钱路改动由未参与施工者在原 PR 复核；普通改动测试通过后合入。
- [⑨ 领取、证伪和验收](agents/OPERATIONS.md#领取证伪和验收)。一件一主，同域有主就把反例交原项。保护原账、失败与恢复件，Main唯一现场采用。
- [⑩ 回执、调度和换卷](agents/OPERATIONS.md#回执调度和换卷)。按事件施工，定时补漏。历史从[原件索引](docs/HISTORY.md)查取。
