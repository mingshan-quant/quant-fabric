# AF6 parent-only handoff R2 — bounded exact singleton acquisition

只修 R1 `RootBackend.parent()` 的瞬间单成员读。R1 所有原件保持冻结；Main 报告759停前只读拒绝、760 WORK不存在且无intent/stop，本候选不将它改为成功。

原父 PID3210301/birth173030584、原 child3209920/birth173023173、750/752 controller184完整pins、751 fragment、执行62与所有原件不变。parent读取unit先核原active/PID/birth，然后在单次固定3秒deadline内，每轮读取前后核原birth，仅当实际cgroup members精确等于{3210301}才返回。额外成员从未被授权；持续额外到deadline、读取异常、集合异常/缺父或父birth变化都拒。慢读在deadline后即使返回singleton也拒，不放宽原20秒完整采样尾限。

跨版本 WORK_NAME 仍为 EVENT/R44_AF6_SAME_CHILD_PARENT184_HANDOFF_ONCE。任意真实intent/stop历史仍阻止再次运行；不存在换目录绕一次性门。新物理stage仅改为 EVENT/R44_AF6_PARENT184_FIXED_HANDOFF_STAGE_R2，原R1失败源码与调用原件不覆盖。原精确stop一次/start一次、同child、全部源码/财务/Kernel/namespace/资源帽/冷权边界均不变。

`generated/GENERATED_MANIFEST.json`列7载荷，含manifest总8件。原模板和helper MAIN_SEAL仍None默认拒；generated由原750/752真实输入离线重建，未Root执行。实际采用仍Main串行审核，未知/部分结果只查询不重发。Root原fullguard耗时、旧parent真正退出、新parent健康未由本机测试证明。

33/33、0skip：保原26，新增7项覆盖短读者→精确singleton、持续额外3秒拒、birth读取中改变、慢读越deadline、异常集合/缺父、读取异常不重试、同WORK/新stage/原20秒尾限保留。使用实际parent方法+合成proc/time，不运行真实systemctl。AST核除parent外所有RootBackend方法均与R1相同；四件复用源逐字相同，生成六Python均compile通过。

命令：bundled Python3.12 `-B -I tests/test_parent_handoff.py`。MINIMAL.patch为R1→R2四文件精确差额（helper、物理stage、生成模板pins、7定向测试），无W/Root/Git/服务修改。actual_model/raw/fees UNKNOWN。
