# Worker166真实诊断采用与D目录断点

本次是原Mission/SOP2.19下的增量，不是研究准入、Freqtrade正式切换或整批完成。Main保留现场集成；原Cloud保留DSH/profile及R6发布源码。时间为北京时间，原件保留UTC。

## 已运行

- 2026-10-10 00:51:51 原发布器完成166包发布，原165包及manifest作为preimage保留；源/包/发布器限定独核分别保存。
- 00:53:43 SYSTEM启动新Worker166，PID8284，generation `9a87935346a64cbb942c105d82899034`；原self-update-145在canonical6853为ACTIVE_VERIFIED。治理6858、认证6862、租约6872返回success；这些是工程验证，不是经济结果。
- 第一dry-run因`worker_busy_no_intent`在意图前拒绝。随后只读确认原两状态均空闲、blockers为空、attempt文件为空，再按原门执行；不取消canary、不改门、不重派失败研究。
- 01:02:52 dry-run成功且无commit；01:03:05唯一ingest6875；6877唯一claim `52143fd3a6a945108b118f91b1a11a64`；01:03:14原结果failed6878。claimed/running同claim两投影不是两次执行。
- 实际回传`failure_stage=D_TEMP`、`failure_reason=actual_D_temp_absent_no_C_fallback`、`native_sample_attempted=false`、`automatic_retry=false`。6879为原终态释放证据，不是D采样报告。旧165失败仍保留，不追溯填成这一根因。

## 已定位与未定位

原policy `d_drive_storage_policy.readonly.json` SHA256 `ac12b02b1ab76811a2dd16fb7733d36a121ffd435232401c07dbe788bf07844c` 的temp为 `D:\quant-fabric\workers\local-01\temp`。实际执行到此处`is_dir()`返回false；尚不能区分缺失目录、非目录对象等，不预设硬件或权限根因。

166只补固定阶段及静态脱敏错误码，未削弱guard、放宽路径、改Windows权限或输出异常原文。181种完整提交边界样例保持大小和脱敏；8项源独核、6项包独核、20项发布器检查、4项caller增量、3项实际generation绑定检查的适用范围分别见索引，不相加冒作整批验收。

现役只读factory/windows-private维护、固定harness交接目录、lifecycle inspect/compact均不是任意mkdir接口。Main/Huygens正在原授权内准备明确非RO的固定D目录初始化候选；未部署、未派发，不能借strategy/config安装副作用或RO任务偷偷写入。只有该候选通过适用独核及原入口资格，才做新维护动作和新的RO观察；本次001不重派。

## 固定身份

- 包1751623B：`14d639931114d1894f5422144622177ba0e16d0909fc88ed5032adf8aa8b196e`
- raw manifest：`b3f519da689e14d4e286bad678ca7b039163151e0e5f59ed8be8634218a76f96`
- Worker源码：`418bd328265c86f91600f0f78a5ae4bb84652d046f152dafca52ffec551e9fa5`
- manifest identity：`cdd67c19c0cdf0c8e3452ec50a63c7cc7281701c4c4a05a2372b3cb2b7b8531e`
- 真实回传原件48225B：`e47f2f192243be73afab828f1a6906ca190d0a3416a592fc3f6d237e1b44ae56`
- 独立caller REVIEW：`f8767fa0619b6c945afbaff84a0e5f61fdc53c26f6c4df42a1314550f847fee8`
- [源差异与审阅索引](MANIFEST.json)；[实际绑定/执行索引](NATIVE_MANIFEST.json)。前者保留未绑定候选历史，实际generation以bound-caller及native为准。
- [非作者原生结果复核](actual-review/RESULT.json) SHA256 `d41fff594f9eee2d82d3498cd3ce412b06dbed7168b2b89ebdee9dd963eeb12e`，60项原件一致性核对，无新增测试或生产访问；只确认真实失败和诊断采用。

Hub原件：`/opt/quant-fabric/04_reports/governance-receiving-20261009-r1/budget100-20261009/worker166-publication/`及`worker166-d-once/`。完整ZIP/wheel、live数据库、秘密与大行情不入Git。

## 经济与接续边界

完整120-bar材料R1/sequence1和parent R4的已验Hub范围复用；Windows完整模型执行、DSH0.2.0-rc.2 entry/lib/依赖/profile资格及Cloud R6完整发布仍未收口。Cloud最后原turn已结束/idle且远端仍fcc70ca；原native发送ASB超时UNKNOWN，没有准确Owner审批对象，不盲催确认，不替Cloud推其分支。Dots新原生消息thread-not-found，不能冒称其已接本次增量。

新增Provider调用0，新增经济结果0；既有两次请求最坏风险4.390912元、实际归因账单UNKNOWN保留。Codex订阅消耗没有本任务现金账单，不能把全部Agent成本声称为0。100元完整任务共用帽及原期限不刷新。

工蜂正式Freqtrade仍2026.8、D盘2026.9为候选；D业务日2GB净增长、原条件分配登记及无人研究后继未成立。健康Worker原更新/领取/回传可独立运行，不代表未部署目录修复或研究会在Mac离线后自动完成。无新增已核必须Owner操作的对象。

Google01新发布/全文读回、Obsidian摘要和原Hermes接收分别以对应后续receipt为准；旧00:33读回不覆盖本次新原件。受拒02保持STOP，不晋升03。PR9仍原base/Draft，无自动合并或自签正式接受。
