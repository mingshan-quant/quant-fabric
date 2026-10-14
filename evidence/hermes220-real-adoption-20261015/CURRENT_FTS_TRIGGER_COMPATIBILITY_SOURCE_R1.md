# Current FTS Trigger Compatibility Source R1

SOURCE_ONLY_STATIC_DIAGNOSIS / NO_PRODUCTION_MUTATION / NOT_WRITE_QUALIFICATION / NOT_ACCEPTANCE_SIGNATURE。
仅新增本文件；不改 R4、Hub、任何库/key/trigger，不 import SessionDB、执行 paid SDK、repair、checkpoint、integrity-check、DDL/DML 或重跑已接受13。Main 唯一现场，原 Hilbert 判原 native 范围接受/恢复；Cloud主链独立。

## 结论

这是**可由上游现有代码保留下来的历史 trigger 状态，但不是已证明正确的 v3 等价状态**。确切源码缺口：已有外部 content view 已对齐时，startup 不校验旧 trigger 的 full-content CASE；IF NOT EXISTS 保留旧正文，marker3也没有证明其正文/已存 token 与 stable projection 一致。217与220四个相关模块完全同源同字节，**不是本次217→220新增的迁移逻辑回归**。

实际 retired key `fts_tool_full_content_high_water=102939` 尚在；Main 最新确认其他 rebuild H/P、stale、deferral 缺失。不能使用“key缺失/default -1后等价”解释当前对象。最小message id1只证明保留范围可能涉及当前库，不能证明该范围内存在长tool行、已存full token、发生过坏写或全库腐坏。

当前5对象与同解释器oracle不相同已真实证明；indexed单行read/单term search通过也真实证明，但两者都不是触发器 INSERT/DELETE/UPDATE 正确性或 rank=1 全内容一致性证明。此作者**不声明当前实际写入合格/不发GO**，也不把布局差异自动说成生产腐败或强制整机恢复。

## 当前证据身份

实际目录：`/Users/dengmingshan/Documents/阿里云分布式量化项目组/.codex-work/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r10-r2-business-continuation-20261010/continuation-20261015/hermes220-actual-cutover-r1`。
- `CURRENT_FTS_LAYOUT_DIAGNOSTIC.json`：query_only，5对象 layout SHA `ff315725168690731b202edc3d8159759b2d50de187346d05df3a8e3a2e2fc4b`。差异仅3个base triggers，view/vtable与oracle相同。
- `CURRENT_FTS_OWN_MEMORY_ORACLE_R2.json`：SQLite3.53.1；DB_identity `[64771,2780840]`；同解释器oracle SHA `736d226a20648c93d0b13cbf40ed4fccddc6a044ed1a0eb12c1dbc721467da61`；objects_exact=false；read/search executed+present=true；0.0445s；无生产DDL。
- `CURRENT_FTS_RETIRED_MARKER_AND_ID_MIN.json`：实际 key=102939、lowest_message_id=1；其他H/P/stale/deferral缺失按Main最新有限RO陈述，不新增扫描。
- `CURRENT_FTS_READ_SEARCH_ACTUAL.json` 初次returncode1保留，不能改写PASS；诊断/R2后续read/search成功不覆盖初次错误。未知stderr仅保留原bytes/hash，不猜错误正文。
- 220 PID1168706/PM27、owned hold仍保留、31/3、无生产改动为Main最新现场陈述，本作者未SSH复测。

## 确切保留分支

1. `hermes_state_common.py:292-328,765-859`：FTS_STORAGE_VERSION=3；`_fts_indexed_content_sql`对任何tool行都使用固定8192字符prefix，无 retired high-water查表。view、canonical3 triggers/backfill应使用同一投影。3并不是主schema31。
2. `hermes_state_schema.py::_init_schema` (922-1005)最终调用`_init_fts` (1217-1282)。`_fts_stale`仅由stale key决定；当前没有该key，进入normal ensure而非stale recovery。
3. `_migrate_misaligned_fts_source` (350-387)先调用`_fts_index_is_misaligned_source` (289-301)，后者**只看 messages_fts vtable SQL 是否含 messages_fts_src**。当前含它，所以return，不drop/recreate3 triggers、不rebuild、不删retired key。这一分支不是比较trigger CASE，也不是按marker3验证全部object。
4. `_fts_triggers_missing` (230-236)仅数固定名称存在。当前三个齐全，不触发base-missing的admitted ensure+rebuild。
5. `hermes_state_fts.py::_ensure_fts_schema` (328-343)实际执行`cursor.executescript(FTS_SQL)`；canonical SQL全部CREATE ... IF NOT EXISTS。已有同名trigger不会替换；已有view也不会按新正文覆盖。
6. `_migrate_broad_fts_update_triggers` (schema246-286)只判断缺少AFTER UPDATE OF且存在AFTER UPDATE ON的broad trigger。当前已为AFTER UPDATE OF content/tool_name/tool_calls/role，所以不drop，不纠正旧high-water正文。
7. `_execute_ddl_skipping_settled_triggers` (schema304-334)虽然能处理drop/create正文比较，startup实际用在`DEFERRED_INDEX_SQL`，**并未用于base FTS_SQL**。不能从这段helper名字推定FTS正文已校验。
8. `_run_data_migrations` (schema1091-1105)的marker3 stamp门槛是storage-upgrade detector、没有rebuild H、没有trash、不是external-index-empty；不比3 triggers正文。`_db_needs_fts_storage_upgrade` (fts188-214)仅legacy无tool_name或trigram仍带tool_calls。因此marker3、schema31可与当前旧CASE共存，不能作为stable-prefix invariant证明。

## 真实语义差异与触发条件

令K为retired key转换后的102939，L=8192。H/P缺失时原3 trigger的rebuild admission WHEN门退化为一般正id行满足，不替代tool投影校验。
- canonical view/trigger：role=tool时始终substr(COALESCE(content,''),1,L)。
- 当前trigger：role=tool **且id>K** 时才prefix；tool且id<=K走ELSE full content。
- 非tool、tool且id>K，以及tool<=K但full与prefix实际相同的行，不能据本CASE推定该行存在错误。
- 对当前保留范围内有超过L字符且FTS token/位置差异的tool行，view读回prefix，旧trigger仍insert/delete full token流，stable-source一致性不能保证。INSERT的full token可与external content返回的prefix不一致；UPDATE/DELETE只有提交的旧token恰与该row已存token流一致才可靠。
- 若该行历史index一直保留full token，旧DELETE可能正好符合旧流，但view/rebuild/完整检查仍不是相同投影；若该行已按v3 view重建为prefix，旧DELETE/UPDATE又可能提交full流导致FTS scoped mismatch/残留/错误。**当前究竟哪种已存流、哪些行受影响、是否实际报错均UNKNOWN**，本轮没有读消息或执行触发器。
- 因此不是“3条SQL文本不同但等价”，也不是“已证明所有生产写都会失败”。这是可触发的source invariant缺口，具体数据损坏尚未验证。

## 历史来源与消费者边界

本轮217/220 `hermes_state*.py` 的该key引用只有schema146定义的DELETE SQL，在source-alignment/schema373和stale recovery/schema666使用。当前canonical common/fts/search没有将此key新增/更新为102939或安装此旧CASE的路径。普通open会**保留**已有key/trigger；不等于它**引入**或**再引入**。

从固定源码只能证明217/220正常ensure会保留这套状态；不能凭key数字/最小id推断是哪次升级、哪个实际消费者写入。旧历史writer、旧DDL引入commit/时间、当前有无仍运行的旧consumer及其是否会再创建该key，均未在本轮证据中定位，保持UNKNOWN。没有证据不安装旧consumer、不开旧进程、不广扫HOME/库、不把Main当前新220 PID当历史引入者。

## 后续迁移 / 恢复含义（设计建议，不是可执行授权）

- 普通重启/open与仅从220恢复217：相关4模块相同，通常继续保留当前状态；恢复源码本身不纠正FTS正文。保留原source217/R3/PM/实际当前DB+WAL，不rewind或用小库覆盖它。
- 仅删retired key：立刻把<=K的tool投影从full切prefix，可能与旧已存full流不一致，不能作为最小安全修复。
- 仅替换3 triggers：只修以后生成/删除的正文，不证明既有index token已从full对齐prefix，同样不足。
- `rebuild_fts()` (search1295-1338)：虽有跨进程rebuild admission，但只向现有FTS发rebuild，**不替换当前3 triggers、不删retired key**；重建后旧trigger仍可再写full，不能宣称完整修复。
- `optimize_fts()` (search1275-1293)只merge，不改投影。`fts_optimize_available/optimize_fts_storage` (search537-553,651-735)不把旧CASE/retired key当needs-upgrade；只有其他真实升级/待backfill/trash路径会触发。单为此问题盲跑optimize可能只stamp3甚至VACUUM，不能承诺修复。
- 现有确实整体对齐的函数是source-alignment的`do_align` (schema364-374)，但其当前入口因view已对齐而不可达；以及nonlegacy stale recovery `_recover_stale_fts_locked` (schema641-695)：在foreign-holder检查与`fts_rebuild_admission`后，用一个BEGIN IMMEDIATE事务drop旧triggers/vtables、安装canonical FTS_SQL、从stable view重建、清rebuild及retired key/stale/deferral。这是源代码能力说明，不建议现在人为设置stale key或调用它。
- 若后续确有修复范围，最小完整**设计单位**应是“验证并冻结当前5对象/key与shared-writer/admission边界 -> canonical3 trigger+index从同view完整对齐 -> 事务清retired key/一致marker”，不是独立删key。是否复用原恢复路径、如何有限资源/失败回滚，由Main与原Hilbert在已有native范围裁决；本作者不新增生产patch、审批门槛或自动任务。

零生产改动的当前最小资格建议：把当前5对象真实hash、K存在及上述源缺口交原Hilbert，明确已有read/search成功、小库13成功、源码相同分别只证明其原范围；不能把fresh oracle等同历史index写资格。保留Main现有hold及原错误证据，作者不代发release-hold/恢复/接受命令。

如原独核需要进一步区分是否为可复现写风险，可定义仅在**新独立合成小库**复刻当前view/3 CASE/K=102939、一条<=K长tool与一条>K边界行的prefix/full index + update/delete语义；不复制生产库，不动态paid SDK，且不重跑accepted13。本轮仅定义，不执行，不把它强制变成新全系统前置。

## Source Pins / Trace Index

217 `71d34bad1045610252eda02ee79549436896e784` 根：
`/Users/dengmingshan/Documents/阿里云分布式量化项目组/.codex-work/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r10-r2-business-continuation-20261010/continuation-20261014/hermes-upgrade-preparation/tmp/source-v0.21.7`
220 `e06df9c2eae6901f4c88f464e0ae6e753c0428b8` 根：
`/Users/dengmingshan/Documents/阿里云分布式量化项目组/.codex-work/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r10-r2-business-continuation-20261010/continuation-20261014/hermes022-official-compatibility-r1/official-git-220`
两commit的本地git ls-tree及220 hash-object核对一致，无lazy fetch/网络/写object：
| 文件 | 两版本共同Git blob | 两版本共同SHA256 |
| --- | --- | --- |
| hermes_state_common.py | 5a37d49eba37d17ab4e84fdef625071977bbef86 | b0f89a8b208f178a97057c820df8fa57689826e006fb9345a38320587b0b2bde |
| hermes_state_schema.py | bf32e8ab7d901ff3e249e691230952c6ae60d66d | ca5f5b7dacc6f0a9401657e1cd4a41b272b0c189132aeec888d35857c2feebb9 |
| hermes_state_fts.py | 3ced10cb2c217588916a0b823a5457cf6ff36ffd | e64c445d8662a58ffae83c326f1d3205f25c945594ab40d67017e39cea145a71 |
| hermes_state_search.py | 95caec482549edafe02d2f8b296b1039f4f17293 | 7cab568123f0a11d3b715a1d3fc03e41589cbc40b0e24ae2e7442d6d574f27c2 |

上述actual目录文件SHA256（外层JSON，与5对象layout hash分开）：
| 文件 | SHA256 |
| --- | --- |
| CURRENT_FTS_LAYOUT_DIAGNOSTIC.json | f292e5c84f3ad8fe4f5080c4f949a620c7eb4bca6fa61dd7fc8947672ae82984 |
| CURRENT_FTS_OWN_MEMORY_ORACLE_R2.json | 48ecdca0567078b27754198b4199c29366aced7ebba8457a18ec5e00edb13a39 |
| CURRENT_FTS_RETIRED_MARKER_AND_ID_MIN.json | b6b09b61a184034c20b6067cd0807ef855025acae6624f94eb67016763a2656a |
| CURRENT_FTS_READ_SEARCH_ACTUAL.json（初次失败保留） | bd0606b3145ea73ac3e319f61ed18ea2a5b08d9fcceb796142d33368bec755a9 |

R4 FREEZE未改：`/Users/dengmingshan/Documents/阿里云分布式量化项目组/.codex-work/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r10-r2-business-continuation-20261010/continuation-20261014/hermes022-official-compatibility-r1/newcutoverprep/repair-r4/FREEZE.json`，SHA256 `409f5f75804ef555081bd768db3e7065bc2bbb29617e062c5b48f1e8d794b0bd`。
费用UNKNOWN_NOT_ZERO；当前生产数据正确性/实际写入资格UNKNOWN，本source诊断不替代Main/Hilbert裁决。

