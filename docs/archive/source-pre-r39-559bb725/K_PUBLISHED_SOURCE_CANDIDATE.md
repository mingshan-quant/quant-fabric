# k 已发布程序的有限前向恢复 Source

本批只发布源码、可重建构建资料和隔离回归。实际工蜂、授权、Task、成本消费和后继均读[02](https://drive.google.com/file/d/1qsrLm6tpgKmN-vxbxAIKIu2fqib5U1bl/view)及原账；Git 推送、CI 和 Source 资格不证明这些事件。现行 SOP 仍为 2.19，2.20 候选真实冷读 0/24，不作采用。

原 k 第一项已登记并发布程序，其历史累计预留为 3 项/900 秒，实际耗时 UNKNOWN、不退款。新具名 Main 合同候选明确再分配 3 项/CPU540 秒/墙900 秒/持久805306368B/输出402653184B/API0/串行1，累计6；旧 gen12 的“旧2+新3=5”不能覆盖它。新预算、完整 canonical 无任务证明和原资格加载仍是实际签发门，源码没有产生新票。

| Source | 固定版本/边界 |
|---|---|
| 原 g 新 k 分支 | `cde44f…cff2f`，129524B，原131072B上限不变 |
| 原资源资格器 | `d2ba7c…c404c`，只改 g 的完整 SHA pin |
| RUN | `51788370…3906d`，101 Source，旧341中98整件复用/3变更 |
| Native | `a9f7635a…a692d`，10 Source，旧391中9整件复用/1变更 |
| 三 leaf builder | `bd5ac0…5864`，新增 k-v3 分支；旧R8/h合同保留 |
| 原 observer 薄入口 | 当前R4 `131c75…5580` / owner `c52b69…fac4e`；R3 `d0cb88…5ce7b` 保留历史，R4仅修固定 Path 默认值资格 |

新 `prepare-k-recovery` 是原 issuer 内的有限步骤：先核原 g 对旧 k 的 no-refund 撤权，再由原 ReaderR2 完整 EOF/pending/task-frontier 与 PK delta 取得三个固定 TaskID 的 cut，签具名退休回执并在原双锁内 CAS 仅禁用旧 k 程序。SQL 故障、pending、Task 变化或证据未知均拒绝。无合法 claim 的推导限于原 f065/Kernel/Host 协议；Windows 本地 outbox 未逐文件读取，也未清理或释放历史账。

旧 k 已过期，原 Controller 会抛 `program_expired`。新分支只接受已核签名 cut/退休回执的明确 `EXPIRED_PUBLISHED_UNMATERIALIZED_NO_REFUND` 处置，再沿原 publication CAS；它不冒称 Controller 完成或经济消费，普通后继门保持。R1 的这个首拒、R2 的145248B超限、旧 h/R8 回证均保留。R3仅机械规范化格式，完整 AST（含文档字符串）与R2相同；原 Source 帽未提高。

Main最新转报：R3 薄入口在 Root source-check 报 `not_a_fixed_literal`，为 `qualified_sources` 对六个 module 的 broad `loaded.module` 检查默认字面量首拒。R3 为历史 HOLD/未采用；其早期隔离回归和 Source 独核没有覆盖该实际入口首拒。已整件读取 Main 的658B原回证（`c6f951…500ac`），只在索引保引用，不将 Root 流输出入 Git；定位为 controller `ROOT` / gate `DEFAULT_ROOT` 的 Path 默认值超受检字面量范围，其他四模块通过。运行状态以02原回证为准。

构建资格仍分证：原 all-role Loader 校验101与11组适用检查、Native18检查是 Source 资格；新实际 Scope、资源测量和运行门另验。独核与逐件来源以[前向索引](../evidence/k-published-recovery-source-forward.json)为准；[历史RUN341](ROOT341_SOURCE_CANDIDATE.md)保留并可独立重建。

适用回归含29个 k 方法、薄入口21个门、原 Kernel 临时库3例、构建4例及profile绑定2例。测试替身和临时 SQLite 明确为隔离 fixtures，不是 Root 原签名、私有配置或真实执行回证。确定性 CI 使用3.11.15与只读权限；运行部署仍由原 Main/原有权程序执行。本PR不改main保护、私仓资格、定时任务或服务，不创建immutable tag。

R4 前向已由非作者独核并在 Root 实际 source-check 返回资格通过：Source索引见[R4层](../evidence/thin-R4-source-forward.json)。实际678B外层回证 `a3fe28…99c9` 只保存引用，子进程rc0/165B stdout、stderr0；这不是Scope、Native、任务或研究通过。R4九个原业务函数/类AST不变，限定检查固定ROOT/DEFAULT_ROOT默认对象的值和身份，所有其余函数体/默认值/装饰器仍走原验证；不放宽原typed evaluator或Source帽。新增CI完整六模块11项（含错误/同值不同对象/闭包负例），另21控制与3原Kernel临时库回归均通过。
