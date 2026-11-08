# 唯一AI工程入口
续接口令：`按AGENTS.md续接quant-fabric`；按[职责](ROLES_SCOREBOARD.md)分流，Main执行、代码审查不读Hub/Drive且只读冻结Git、云端仅获派切片，不接Main。
Main读Hub原账 `/var/lib/quant-fabric-r51-engineering/OPERATING_LEDGER.json` 最新合法修订及唯一[02当前](https://drive.google.com/file/d/1qsrLm6tpgKmN-vxbxAIKIu2fqib5U1bl/view)，核唯一Main、在途及未知回执；云端用派工快照，缺源UNKNOWN，不重复claim或恢复旧账。
规则只读根[SOP](SOP.md)，01最新有效[Owner原话](https://drive.google.com/drive/folders/1wdRiIE_6JuX11L4tEW72pMBI0QxcN-Cn)优先；工位见[流水线](PIPELINE.md)，不以旧权威证明或版本回证作入口前置。
提交、恢复与历史见[工程导航](docs/ENGINEERING_CORE.md)及[历史](docs/HISTORY.md)。铁律（每次会话必守，违反即停手纠正）：①派工先写落点机器；Mac mini与Hub现场（进程、文件、SSH、launchd、Remote Control、实盘开关）只由Mac mini本地Main做，云端只做Git/Drive文字与代码，不报现场结果；②交Owner执行的命令，Main须先在同一环境跑通检查并附输出；③一处功能改动，配套校验、保护、测试不超过同量级，多出须对应已发生故障，PR写功能/保护/测试行与净字节；④只报已做（附原件）、在做、卡住（缺口与下一步）、未开始，"已交办""已发送"不算完成，复盘≤1页；⑤持续运行的进程由launchd/systemd托管，不挂在会话子进程上；⑥现场改动当天回main并打tag；⑦CLAUDE.md与ROLES两个Claude小节只由Claude提PR，Main原样合入；⑧实盘已授权，技术失败当缺陷当天修，不再请Owner确认。
