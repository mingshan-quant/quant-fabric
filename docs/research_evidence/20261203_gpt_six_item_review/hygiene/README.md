# R52 第5/6项冻结后的对照增量

本稿只补对照证据，不覆盖 [独判原文](../independent/hygiene.md)。工程源为 main `35d7d264d68c827184eb39d2f78a59c6f2d30438`；#1040按所读head `eac13ba97f3898fd1ef92b1b67846de9de69e7f6`，发审前仍须核新head。已在初判冻结后读Claude 7354226205与#1040相应职责正文。

## 1. dot职责转移没有逐项承接

冻结main的ROLES dot行覆盖：每小时检查、08:00总览、周日Main清点；Main超过3.5小时、已派现场核证超过4小时未回、应发云审超期三类；先核实际进度、正常静默、异常去重。新#1040 ROLES第16行改成“每天一次总览、没有每小时检查；停工提醒由Claude定时审计”。

新CLAUDE_AUDIT的g只核Main无实际进展，未找到“已派现场核证>4小时”和“应发云审超期”的新承接者。云审任务停摆时，不能由它自己的下一轮充独立监测。现役云手册原来明确dot有实际运行原件并恢复每小时后才停用Main兜底；新稿删除该恢复条件，却未附dot实际配置/自然回执/迁移读回。本席无法读取dot或云Claude实际调度，不据无帖报停机。

时延只作理论边界：3.5小时判定线加最多近3小时巡检相位，可到约6.5小时后才被下一成功云审轮观察，另加调度、执行、投递延迟。若原dot确实每小时运行，相同相位上界约4.5小时。两者非同覆盖同延迟；这不是实际故障时长测量。

最小改法：在原PR逐项写清承接及证据；没有迁移原件前保现行dot义务，或将拟迁移状态写为待核，不把日总览已经运行或小时检查已经取消写成事实。实际调度仍由dot维护，不新建任务。

已有独立平台证据只覆盖GPT：Automation_7788830ab4ec8191b3de8339dc10d65d enabled/active，每3小时:09；12/03 02:09 JST这一轮scheduled_for=17:09Z、started=17:09:03.436934Z、completed=17:15:06.669967Z、recorded_status=completed、内容未截断、is_failure_message=false，但delivery_status=unknown。不能借此证明dot或云Claude正常。

原件：[ROLES候选](https://github.com/aba415319ming/quant-fabric/blob/eac13ba97f3898fd1ef92b1b67846de9de69e7f6/ROLES_SCOREBOARD.md)、[Claude候选](https://github.com/aba415319ming/quant-fabric/blob/eac13ba97f3898fd1ef92b1b67846de9de69e7f6/docs/CLAUDE_AUDIT.md)；平台实际运行投影见[gpt_task_run_metadata.json](gpt_task_run_metadata.json)，不冒完整API原始字节。

## 2. 旧编号模板存在真实动态消费者，不能按字面当旧入口

冻结main `tools/macos_claude_launch.py`：
- 361–371：从#233首行解析唯一现役issue。
- 872–900：field_command按该issue重写权限模板/issues/228及issue view 228，并按本轮JST日期绑定日报路径。
- 775–795、961–974：发布结果必须带本轮标记且由读取的真实评论核对；读游标和发布回执分验。

已在隔离目录只调用field_command构造argv，没有启动Claude、SSH、GitHub发布或机器程序。给issue=949后，旧228权限0条，现役949权限7条，模型为claude-sonnet-5-5/medium。原件：[field_permission_render.json](field_permission_render.json)。

这证明冻结源码转换机制；实际机器加载和自然回执仍需Main/现场席按原项核，不冒已采用。现场LaunchAgent无周期触发、RunAtLoad=false，远控KeepAlive/每日重启不代业务巡检。

## 3. runtime/hub统计属实，运行含义不能由目录推断

完整Git树计算116文件、2,748,233字节，与2.75MB近似一致。未独立核101个末改10月；即使时间属实也不能证明当前实际加载或可删。

至少两个精确非研究消费者反例：
- `deploy/README.md:3`指定`runtime/hub/qf_live.sh`为实际`/usr/local/sbin/qf-live`发布模板。模板按固定发布渲染release path，用API解释器和live_deployment.json执行实际live_ctl。它属于Hub控制入口定义，并非研究调度。
- `tools/r55_current_report_assemble.py:16,808`实际读取`runtime/hub/report_build.json`。冻结清单的source_update为`child_executable_identity_v1`，取addon、child identity并固定输出hash。装配器`build:596–604`核外部captured五件的字节/hash，而不是直接把Git中同名operating_report当现场源；`main:828–829`还保有development_registry_paths_v1条件下读取Git reporting_snapshot的路径。

因此不能用“runtime/hub中有研究名”推成“Hub正在研究”，也不能用Git同名文件代机器实际版本。没有服务加载也不充分证明可删：仍须核构建、安装、条件分支、日报闭包、输出消费者及上一恢复件。逐件若全部消费者已退出，按S28退旧；这不要求永久保留整个旧目录。

原件：[冻结runtime目录](https://github.com/aba415319ming/quant-fabric/tree/35d7d264d68c827184eb39d2f78a59c6f2d30438/runtime/hub)、[装配器](https://github.com/aba415319ming/quant-fabric/blob/35d7d264d68c827184eb39d2f78a59c6f2d30438/tools/r55_current_report_assemble.py)。本席只读码，未运行报告装配或生产入口。

## 4. DRAFT命名可澄清，但当前固定路径/hash就是合同

树上deploy/owner_r187共8文件，名字含DRAFT的只有2件：
- OWNER_R187_R166_SPLIT_DRAFT.py
- R187_MINI_OWNER_SWITCH_DRAFT.py

源码调用反例：
- `R187_OWNER_HUB_COORDINATE.py:11,27–33`以同目录固定文件名读取前者，校验OPERATOR_SHA256后以`__name__='r187_frozen_operator'`执行定义。前者1273行的NOT_RUNNABLE只守直接`__main__`调用，不阻这个受控加载；它是禁止未绑定前直接采用的入口保护，不能据它说该文件无消费者。
- `OWNER_R187_COORDINATED_ADOPT.py:13,177,242`按固定名/PINS读取后者；`R187_MINI_SOURCE_REPAIR.py:30–40`同时有原保管路径和同目录路径的hash核验与runpy消费者。

可修误导的文件头/文档；若改名迁目录，必须同步以上消费者、实际安装闭包、固定路径/hash及有效在途原件的对应关系，并核实际采用。不能把改名视作纯文字低风险；不倒改历史原件。

## 5. 旧引擎字符串有必要兼容用途

`executor/freqtrade_bootstrap.py:128–174` 的live_maintenance_binding明确保持原订单身份：原绑定必须是2026.10，所载维护profile必须是2026.11，绑定原input、switch、source和hash。统一把旧串替成新串会改变这个原身份合同。

`producer/macos_backup_v1.py:22–25`同时保2026.10和2026.11镜像摘要，后文按图像版本核实际卷/恢复布局。恢复读者、旧包身份与当前引擎分别认。对旧串逐条分类合理，但“仍出现”不等于遗漏升级；不全局替换、不连测试按名称删除。

## 6. 六条Claude请求代删分支都有main不可达提交

下表是GitHub比较精确远端head与冻结main的返回；ahead仅表示提交可达性，不自动证明代码功能尚未由其他提交等价覆盖。关闭PR也可能有替代实现，但必须指出去向。

|分支|精确head|ahead|behind|状态|
|---|---|---:|---:|---|
|claude/alpha-fields|af80b714f6aed170648f3590d442c9774870e7be|1|288|diverged|
|claude/alpha-grammar|5cbba7babdb64128694600d551f30ce4b0303393|1|305|diverged|
|claude/audit-program-durations|cce641bc469ce55edd0233626457eb9b535396ff|1|700|diverged|
|claude/journal-index-prototype|1ce03e20af8b31a5f017a6dc867299cac408e079|1|526|diverged|
|claude/panel-screen-prototype|996f0980a01f15a17482e4f96697f5016218ede7|7|574|diverged|
|claude/vec-coarse-screen|05163a32fd6d01fb2a7f2eaee8c5781a67863bed|1|574|diverged|

alpha-grammar最直接：已合#946的head和本次merge-base均为eabfff828becf8180b817512877bc4168f96ee1f，当前head又有一个后续提交，涉及tools/alpha_grammar.py和测试。不能因同名分支“曾合PR”就称当前head已合。

对照：codex/r1997-959-verified-settlement-marks的精确head b13528f1ec552bb9b2ecf5b5853c3fe15a4d6975为ahead=0/behind=268，确在冻结main可达。可列清理候选，但还须核有效认领、必要原证及保管用途，最终由Main清理，不由本云席删除。

#867精确head 406c5fc60a5fc416d880fb86fb220fe70f3b2e55实测ahead=4/behind=488，差额是core/producer/research_allocation.py、producer/generated_history_supply.py及对应测试。落后四百余个提交属实；是否关闭/变基还需核原任务是否已有等价实现和实际消费者，不能以提交距离裁决需求。

比较端点、精确head/merge-base/ahead/behind与文件差额的原响应字段投影见[cleanup_branches_compare.json](cleanup_branches_compare.json)；这是字段保真的JSON投影，不冒完整HTTP响应。

## 本轮收束

已交给根席的可执行增量：原PR补齐dot三类监测承接；纠正“目录/日期即运行”推断；以具体固定消费者约束源码改名；按精确分支head核独有提交及替代去向后交Main退旧。没有新增任务、删生产/旧账/分支或重叠施工PR。剩余现场配置、实际加载、自然告警、旧机容器消费者仍按#233原审5/6/7/8承接，云端不冒已核。


发布说明：上述源码消费者结论继续绑定35d7；最新main6633693的#1041改变了协调器准备件复用，不把旧协调器字节冒最新身份。两机加载仍缺直接原件。本交付只改引用定位，原冻结独判未改。
