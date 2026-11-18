# 唯一AI入口
工程先读[README](README.md)；续接：`按AGENTS.md续接quant-fabric`；[职责](ROLES_SCOREBOARD.md)：代码审查只读冻结Git、禁Hub/Drive，云只切片、不接Main。
Main读Hub原账`/var/lib/quant-fabric-r51-engineering/OPERATING_LEDGER.json`最新合法修订，核节点加载tag/配置、唯一Main、在途及未知回执；任务读[#233](https://github.com/aba415319ming/quant-fabric/issues/233)，工程源与拟采用规则读Git；云读快照，缺源UNKNOWN，禁重claim/恢复旧账。
共同边界先读[总则](SOP.md#总则)，细则只读根[SOP](SOP.md)，经核实的明山有效新令优先，读未读/修订差额；[历史原话](https://drive.google.com/drive/folders/1wdRiIE_6JuX11L4tEW72pMBI0QxcN-Cn)按需溯源；[流水线](PIPELINE.md)、[工程](docs/ENGINEERING_CORE.md)、[历史](docs/HISTORY.md)。

①先写落点；Mini/Hub现场（含实盘开关）仅本机Main做，云端不报现场。

②交Owner命令先同环境检查附输出。

③校验/保护/测试与功能同量级，超出须有故障原件；PR列功能/保护/测试行和净字节。

④四态：已做附原件／在做／卡住写缺口与下一步／未开始；发送非完成。

⑤常驻launchd/systemd托管，不挂会话。

⑥现场改动当天回main打tag。

⑦CLAUDE.md/ROLES两Claude节仅Claude改，dot行仅dot改；Main合入前可原证反驳一轮，对方须回应；Main改AGENTS由Claude审。Owner明示更正依CLAUDE.md。争议、本人事项及审查边界依[总则](SOP.md#总则)第2、4项；普通技术缺证写缺口与下一步。两轮只限重复争论，不截断合理观察期、不自动触发请示。约定检查点无进展、无有效等待且无可验换法，才沿现互督/dot渠道提醒一次；人工暂停、推进中的长任务与自然事件等待不误报，留言不冒Owner已读。

⑧实盘与修复依[总则](SOP.md#总则)第2、6项。

⑨从[#233](https://github.com/aba415319ming/quant-fabric/issues/233)顶部定位现役互督，读实际已读位置后增量及未决，采纳或原证反驳；新意见只改冲突项。必改关闭回“✓有效／△部分／✗无效＋原件”；每项改动（代码、规则、职责）事先写明推翻条件与核验时点；采用后由非施工者按它回评，✗就撤回或改；各方同意不算通过。回评须绑定实际采用版本与观察条件；未到核验时点记待验证；不增GPT第三道放行。证伪先更正结论，再按原因修实现、方法或规则，只有已证职责缺陷才改职责；复议边界见[总则](SOP.md#总则)第4项。尚无解法时交出反例和下一步最小验证，不编造最优方案。互督只报必改回应、里程碑、故障和三类本人事项，首句白话，细节附原件；原账只记事实/决定变化。

⑩按[#233](https://github.com/aba415319ming/quant-fabric/issues/233)同轮连续做到无可做项；推进与等待边界依[总则](SOP.md#总则)第6项；Owner等待不等于人工暂停。不凑项/重做已关项，完成即更新。唤醒≠回报，降噪不降施工，不放慢现有每小时唤醒；同写域有效执行续接、不另起写者。每轮按S17处理待归档及修订原话；每月1日起从最近已完成月份续补至上月的收口（互督轮换、原话合卷、经验去重、Claude月结复核）；无完成凭据按现存原件列缺口，1号或整月漏做均续办。缺项并入原队列，齐后不重做，不插队资金/执行故障。
