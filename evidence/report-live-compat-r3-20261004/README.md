# 日报现役闭报同源兼容 r3

同一Cloud任务和原工程分支，只新增本目录。r2与原封口不改。只改operating_report的两处展示函数：旧JSON不含owner_evidence时保留已安装renderer的Owner/G2/知识/Registry文字及七维覆盖标签；含新层时与r2展示完全一致。没有新renderer模块、getter豁免、封口/修订/事实摘要/投递守卫修改。

477572d固定六正文306525B全部SHA/size核验；实际delivery_message.md由原Mac报告4272B/7ffa...，逐字等于固定revision MD，只在TemporaryDirectory派生。live、PR8、r2、r3业务事实摘要完全相同；live/PR8/r3直接重现4272B原MD，r2展示不同但原getter经真实delivery绑定也PASS。不能将缺fixture文件说成Hub不存在。generate对真实封口返回原revision1，collector/sender/child均禁止，原seal/current/revision/delivery字节不改。

10项限定测试PASS；只测闭报JSON→MD及getter，没有522642B raw collector输入回放、性能15s或新自然投递。existing SENT/success=true不代delivered/verified（两者null），Registry6不代新增独验；23.21525038CNY是7日滚动估算，7/10字段覆盖，容量单样本/占用差不代净清理。

现役脚本身份是01:12Z采样，不倒推22:00Z生成时执行hash。live snapshot68166B/3d00..、PR8 baseline68658B/f6dc..（含orphan修复）、r2 candidate69037B/e327..三个身份分列，r3使用r2三依赖；不声称无差异生产采用。资格定义列四模块闭包及真实预像/CAS/独验责任，Mac/Hermes办理采用，本包不签不部署。

复核需按source-index固定Git源物化临时目录，环境QF_LIVE_INPUTS、QF_LIVE_REPORT_CODE、QF_PR8_REPORT_CODE、QF_R2_REPORT_CODE可指定这些副本；replay_support逐件核pins后才导入。只运行python -m unittest -v test_live_compat和python replay_live.py，不全库发现。
