# Fabric 工程入口

按AGENTS.md续接quant-fabric。先读[目标和授权](GOALS.md)及唯一任务总表 [#233](https://github.com/quant-fabric-labs/quant-fabric/issues/233)。从当前项取责任席、原件和下一验点。仅本机 Main 负责 Mini/Hub 现场及实盘开关。核保护主线、实际写者、在途及未知回执，按真实席位接续。本机 Main 从Hub原账 `/var/lib/quant-fabric-r51-engineering/OPERATING_LEDGER.json` 取现场事实，核节点实际加载版本和配置。有效在途沿原身份，云端缺现场原件写 UNKNOWN。

- [③ 必要保护与验证](agents/OPERATIONS.md#保护与验证)。规则全貌在 [SOP](SOP.md)，研究和业务职责在 [流水线](PIPELINE.md)。
- [⑦ 席位与审查](agents/OPERATIONS.md#席位与审查)。[职责](ROLES_SCOREBOARD.md)链接各席实际正文，钱路改动由未参与施工者在原 PR 复核；普通改动测试通过后合入。
- [⑨ 领取、证伪和验收](agents/OPERATIONS.md#领取证伪和验收)。一件一主，同域有主就把反例交原项。保护原账、失败与恢复件，Main唯一现场采用。
- [⑩ 回执、调度和换卷](agents/OPERATIONS.md#回执调度和换卷)。按事件施工，定时补漏。历史从[原件索引](docs/HISTORY.md)查取。

## 硬规矩（审核与施工共用，2026-12-10 起生效）

**一、架构关。** 目录结构、Hub、仓位管理、策略流水线、自驱唤醒、CI，每个环节在审核时先回答两件事：
1. 全球顶级团队与成熟开源量化项目（Freqtrade、NautilusTrader、QuantConnect Lean 等）怎么做这一环？
2. 我们为什么这样选？差异点要有证据（实测、回放、事故记录），不接受“我们习惯如此”。

答不上来的，**NO-GO**。作者必须在 PR 描述里先给出这两段，再谈实现。

**二、背靠背互审。**
- 审核方先独立写出自己的对标与方案，再看作者的；不能先看作者结论再补。
- GO 必须附一个**在旧代码上失败、在新代码上通过**的测试（或回放）。只跑绿灯不算证据。
- 作者与审核轮换：同一件事由 A 写，B 审；下一件反过来。同一对作者审核不超过两轮。

**三、目标布局（待过审，本 PR 不搬迁任何旧目录）。**
根目录改为按模块分，而不是按文件类型：
- `trade/` 交易执行（Hub 执行器、下单、对账）
- `strategy/` 策略
- `risk/` 风控与仓位
- `data/` 数据采集与裁判账本
- `research/` 研究（出题、回测、前向）
- `infra/` 基础设施（CI、自驱唤醒、部署）
- `docs/` 文档
- 配套：`CODEOWNERS` 标明每个模块的负责席与审核席；本文件保留为入口。

旧目录（`executor/`、`runtime/`、`producer/`、`core/`、`tools/`、`deploy/`、`schemas/`、`third_party/` 等）**先不搬**，待新布局过审、消费者读回通过后按批迁移，每批一个 PR。

**四、执行的顺序。** 架构关未过的环节不得开始施工；已合入的环节，按本规矩回头重审，结论写在原 PR。
