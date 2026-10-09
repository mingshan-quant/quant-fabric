# R1 Independent Review: Fix Before Integration

固定manifest `74cc21ab3cc53f2920ae2ffe8ed84a7756e659dac3bbde181c0688dc6e2042ca`，16文件/1645910B已逐一核bytes/hash。仅在本独核目录的精确副本运行原26项定向测试，全部通过；未运行会改作者证据的verify_candidate.py。新增1项反例明确复现下述收尾缺口。未改作者目录、生产、Cloud源码，未远端业务/Provider/SDK调用。

## 决定性问题 [P2]

**已成功ACK的研究在一次PARTIAL post-sample后失去正常结算路径。** `runtime/local_worker_client.py:1106`调用settle但忽略返回值，随后1107-1111写ACKED、清空claim并删除active state。`qf_research_d_io.py:113-117`和owner99-117的原guard却仍要求该task的活claim/active state；idle tick369-401只记边界，不补旧task结算。

反例没有杜撰新claim：使用冻结原 `_claim_context_for_task/_write_active_task_state/_clear_active_task_state` 定义，先持久成功ACK，让post-sample=PARTIAL，调用实际release，再令样本恢复COMPLETE并直接调用原settle。结果release=true、active state消失、claim context={}、late settle=false，reservation持续STARTED且100000000B仍占用。逐项结果在RELEASE_GAP_CASE.json；这是代码流程的unsigned fixture，不冒称实际Windows任务已执行。

作者“PARTIAL后显式finish”测试未经过真实release，并以永远返回fixture claim的lambda代替实际claim读取，故未暴露该缺口。README承认需original finalizer reconciliation，但本16文件未提供那个可执行路径，不能视为已有恢复功能。

**最小必要修正交作者：** 在释放活claim前保全可由原finalizer/原idle消费的metadata结算custody，绑定已有ACK、task/input/claim/generation及预约；之后仅在真实完整post-sample/写者证据下结算。不能重领已完成任务/伪造活lease、重执行、自动退款或无样本标TERMINAL。也不宜把Worker长期保持busy作为唯一修复而冻结无关工作。加“ACK→PARTIAL→actual release→恢复COMPLETE→原reconciliation完成、dedup仍在”的测试。

## 源码功能与生产资格分开

库/路由层：D路径/reparse/hardlink/越界拒绝、reserve+STARTED先于artifact写、任务级输入去重、ACK分型、失败/UNKNOWN占用、固定adopted_at、自然06边界实测/未知分型都有明确实现，原定向测试已非作者复跑。但包含上述恢复缺口的当前整合版**不授部署GO**，不是仅因缺签名而否定代码。

生产层：固定scope有 `original_storage_fact_index_v1` / `original_storage_budget_facts_v1` **新receiver输入合同**，没有实际publisher/真实fact文件或其原消费者映射；base Worker也没有这两schema。测试中index/records都是install_real_receiver_fixture合成写入。README所称original owner发布不能单凭命名和raw hash成为“已接入”。Huygens单独r2边界说明尚未纳入此manifest，本审不提前读取/认证，不据此断言生产永远无法提供。

需实际填而非自动true的最小现实输入：原节点binding ref及目录ACL、完整受控D根union及真实runtime pins、带task/input身份的request allocated上下界与metadata/retained-UNKNOWN成本、互不重计的外部pending/index、当前sample interval适用的writer证据和post-result结算消费入口。owner141-149只读bounds_coverage；consumer49-60只检fence形状/时间，真实性仍在实际publisher/owner边界，不能把source字符串当证据。

这些是有范围的原owner事实，不应新增每任务Hermes签署/付费资格，也不要求全机所有写者永远停写。原Worker instance lock只排其自身重复实例；如受控根实际只有该Worker写且源/ACL/调度约束能证明，可给精确范围证据；有其他写者则给它们的真实覆盖/上界，未知保留。先补可实现的原事实生成/refresh合同，不造永远没人能发的凭据。

首次缺06基线：源码允许真实FULL/coherent总allocated+pending+本任务新增<=2000000000B的保守上界，窗口仍PARTIAL，未伪造zero baseline；total>2GB而无适用历史baseline时不授权新的正增长。512KiB/8s/2048项不足则PARTIAL而非完整，不可缩scope规避；原已授权零增长/无大写动作不能一律与本heavy-writer候选绑定成永久门。Windows NTFS/ACL/handle/MoveFileEx、真实完整root采样及C/D物理盘关系未在此Mac fixture核实，不因26项通过称生产合格/备份完成。

## Reproduce

```sh
python3 -I -B run_fixed_tests.py
python3 -I -B run_fixed_tests.py --release-gap
```

第二命令的create-only结果已在RELEASE_GAP_CASE.json；重放逐字核已有结果，差异报错而不覆盖。Python audit只允许本review树写入及原固定小Python临时文件child，不宣称OS sandbox。material prepare检查点已保全；Main接管main-material-preparation-r1，本审不恢复材料生成。
