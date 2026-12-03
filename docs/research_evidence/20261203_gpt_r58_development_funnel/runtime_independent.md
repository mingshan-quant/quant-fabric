# R58 runtime 独立冻结（未读 Claude 7374668304 / PR1065）

真实席位：GPT 云研究/审计的只读子席；非 Main、未亲核节点、无生产交易调用。
基线：main 25e028f08be389aaa9bd9f0a2354fb02833223fa。

## 判断

1. 现码不能把“同策略类”当作 LIVE 带仓换策略内容的已通路径。account_native_root.py::select_equivalent_entry 明确 prepare(... execution_mode='DRYRUN') 且要求 writer.mode=DRYRUN；不仅类相同，还逐字段 recipe 相同，甚至改 ROI 均拒。WorkerPermit.predispatch 只接受 TEST 的 entry_source；最终守卫对增仓仍拒。S31 现役原文也只称普通 TEST 的源码、参数、执行组件均相同路径已验。
2. 到期早于周频点可证明旧包没有“下一周频新开”的合法窗口，不能单独证明到期前毫无其它新开/退出：必须核实际信号生成时点、信号保鲜与重入分支。Main 19:00 原帖给当前点 30 币 0 新信号/请求/委托，仅是该点实际观察。
3. 最短方向是保同一 writer 身份和旧仓账，用经签名、独审的修订承载目标变化；“先全平再换”只是其中一种目标（零目标）且增加成本。若新候选仍要某些旧币同方向仓位，先平再开严格多一轮费用；零目标过渡不应成为所有后继的恒定前置。
4. 主张“今晚几点可在场采用”必须有真实新代码/完整调用链冻结和 Main 现场窗口。目前只知 #1064 草稿 230 项无网隔离测通 Root/Worker/Wire，实际行情—许可—开加减平尚待接，不能许诺现成采用时间。
5. 三 prepared 5143f12b/d42066be/c845d913 只有有效准入已证；没有三份可比开发双倍费/资金费、有效期、lookahead/recursive、同窗风险/信号与净差额成本原件前，不选“最优”。认领先核签包比较，不拿提交新旧或名字排名。

## 原件

- AGENTS blob 9f1d9dc8c41229ef20148e7fc0bbc975724e1f7c；SOP blob 43a7adade86e5fed06cb91f1d158b932f00eb965（S24/S25/S31）；职责 blob b1a9062e65715b11b95054bc8953345c46566004。
- executor/account_native_root.py blob 0f2ec8f290db09e8d1c26296ad21b29178246aa5，select_equivalent_entry。
- executor/account_native_client.py blob cb411ee80e07112e53d17cd4ddc0fd1a961d38c5，WorkerPermit.predispatch。
- executor/freqtrade_bootstrap.py blob 80010c7b8bc36fc6a8615127daef5727a8f3322e，validate_order。
- Main #949/7371915937：实际 SDK 旧身份保持原仓；只换类名两处拒。
- Main #949/7374217547：18:45 现场三个入口仍未接，只有三条有效 PREPARED。
- Main #949/7374859473：19:00 0 新信号；#1064 230 项隔离通过但未现场采用；明确当前 LIVE 不支持同类带仓换策略内容。

## 推翻条件与最小验

- 若在冻结 main 实际 LIVE 调用链可用两份签包在同账/同 writer 上选新源码，且 Worker 到最终提交接受、旧仓退出及重启恢复仍有正确身份，则撤回“现码不通”。测试必须调用实际实现，不能仅修改 mode 或 mock 成功。
- 若当前信号函数在 12/09 到期前有其它合法触发，撤回“整段无新开”；逐小时用原策略/参数/行情和真实 gate 遍历返回来源。
- 若三候选完整同窗费用和风险数据能确定支配关系，或新候选不保留任何旧方向目标且零目标接替成本相同/更低，分别撤回排名 UNKNOWN 或不应先平的比较判断。
- 若 Main 已冻结 #1064 真实行情到下单链并获独审给出更近采用回执，以新原件更新时间，不等终态重构。
