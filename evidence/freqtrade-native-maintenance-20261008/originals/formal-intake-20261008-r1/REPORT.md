# FT 精确范围原 Kanban BLOCKED 接收回证

**已完成此次授权的一个 receiving 登记与独立原生读回。未领取、未裁决、未签署、未发资源。**

现役运营周期consumer的窄补核与准确解除条件见 `NEXT_RECEIVER.md`：当前caps0/BLOCKED不能派审，已核通知/continuity周期不是此卡的自动审阅者。停止扩查，不调用SDK，不改卡片。

- 实际 ticket：`t_0feef415`。
- 原 board：`default`；原 DB：`/opt/quant-fabric/09_configs/hermes/kanban.db`，未建 board、未复制 DB。
- 原生状态：`blocked`；assignee=null，claim/run/PID/session 均无，task_runs=0；仅 created/blocked 两个原生事件。
- 同 key 全状态（含 archived）实际记录：**1 条**；key `ft-formal-intake-20261008-r1-api-r4r2-w144-867260427e2236ff91723d8a`。
- 登记前已固定 body：11,325 bytes，SHA256 **`d1f3e4b201d09fb632be52ec95289364fe914a30bb7361ea228e39dbd669c150`**；原生读回 body bytes/hash 完全相同。
- 接收责任请求：原 `cloud-hub-01 / Hermes`，适用本批正式裁决和 FT2026.9/cost 部署资源核定；**requested receiver 不等于已分配 assignee 或真实 review claim**。

## 精确对象与输入

本次范围只有 Hub API **R4-r2 pending_activation** 与 **Worker1.1.23.144 lifecycle/health 实际维护**。Root绑定为现行 V9 / V9-R1-20260824，Root SHA `30efd540f32e875a5d90010aa980506df19d6eaec034846104c5545db9bd2619`，pointer SHA `ba8287dca5d3f4484cd346f03f601cad05e0884a5e67f1c63957eb6213c94f8d`，写前/写后/独立读回不变。

Worker144 package `c16a728d84dec3b58dc053e02ee1c50831bf41816c83f8188216fb5a1f2d9391`，source `83f7896c3857efb0b60021e5c0ab5cc986e15218ead30a0c5ceb3fa6070f8698`，manifest `1c5d5525ffd3ebeba3c745a71d151d7ac8cccd3b812e0a53563906b1c522ef29`；登记前同实际现役身份核对应。API source `3d7b30de943a0dcc6971aec8752bcc764712c15ecda153ba1e1488be8dd4e407`，实际 result仍为 `API_CRON_VERIFIED_DAEMON_CONFIG_PENDING_NATURAL_RESTART`，没有把 pending natural restart改成全采用。

body将P0/P1/P2标为**输入事实/独审证据，不是原Hermes verdict/signature**：

- P0：worker144实际closure、API真实result、native canary readback、diagnostic003/compact004原采集及producer attestation/lease事实。compact004仅同内容原子重写；旧held install001未接受。
- P1：API pending_activation/source/binding/deployer独审、Worker144 package/publisher/outbox独审、health R4技术资格。复用已成结果，无重跑。
- P2：既有治理qualification和cost/Core-R2受影响结论、caps0、旧expiry/费用UNKNOWN、身份/权限/研究边界。不得改硬编码Hermes签发身份为Main自签。

## 原入口与串行去重

先核现役Hermes CLI/schema、原board与原生API。实测支持blocked；`create_task`支持`allow_nested=True` savepoint，原`write_txn`为outer `BEGIN IMMEDIATE`。CLI单次create的普通dedup位于事务前且忽略archived，故未盲跑该易竞态路径。

本次使用**同一现役Hermes原生create API的明确支持组合**：在外层原`write_txn`内先查全部同key，再调用原`create_task(initial_status='blocked')`，原helper嵌套savepoint，核状态/旧记录/schema后一次提交。不是直接SQL INSERT、不是新Controller、不patch作者代码，不运行CLI connect/init/migration。仅一个task和created/blocked两个event，共3个row changes；schema不变。

执行解释器为现役Hermes `venv/bin/python`，代码origin/hash校验；没有AIAgent、chat/goal/dispatch。第二个独立进程用原`get_task`与mode=ro/query_only连接再读同key全记录，确认实际commit后仍BLOCKED且run0。`max_retries=1`仅原breaker“首失败即block”字段，不是Provider授权；body自动retry=0、Provider/model=0，且未分配运行者。

旧`t_9174d027`全字段前后digest均 `f37af91a0416c37a9041899d133a68cc41b2f4d19c56521ca898e52842d1aebb`，独立读回仍同值。没有解封、改body、换其key或重启旧SDK。

## 具体缺件留在接收状态

14份引用中**9份Hub原路径完整字节/大小/SHA核对通过**；下列5份仅有本机同ftdir原件，未在body列出的预期Hub路径找到。未自动复制到未经授权的其它生产路径，未静默改body引用；缺件已记录在Hub `formal-intake-20261008-r1/native-receipt.json` 和本机register回证。

| 缺件（relative to ftdir） | 完整SHA256 | Reader/责任 |
| --- | --- | --- |
| `api-pending-review-r1/r2/review.json` | `0a203638a03da7fb39e8c2c529401e5f7d127f813a3df416b473052c6fecc45a` | Main提供原件；原Hermes读证 |
| `health-review-r4/MAIN_RETURN.md` | `952e9a9d2ea6ba1087ab5360ba0ab3522bc3ac21b23cd56f51fb28caba6880e3` | 同上 |
| `health-review-r4/test-results.json` | `ce3eaac7ee1fcd6367210583367db394ba928b69f4f6c2c3645c731512bf6d97` | 同上 |
| `governance-qualification-20261008-r1/qualification.json` | `bec7a91fdbc090b498f33532054f8683db47549a53bc3067538ccd9f83279950` | 同上 |
| `cloud-cost-core-review-r2/review-decision.json` | `b231b3f0ac3ef11a12a5b00a46f082cf4d7d85a6b1512f5991bf21f5c0b1599d` | 同上 |

body已要求原Hermes核正式适用scope/缺件、当前真实上级资源及ABI；没有假定全项目无上级资源。旧successor12/r48/特定3CNY expiry、两旧SDK实际费UNKNOWN/财务HELD保留。caps：新增付费CNY0.00、新model/Provider/Worker/engine/dispatch/retry/signature/Registry/Root/旧票变更全0。请求期限为2026-10-09T04:00Z，仅receiving-only，不是资源grant或旧票延期。

## 成果位置

Hub输出：原remoteftdir下 `formal-intake-20261008-r1/body.json`、`body-identity.json`、`submission-intent.json`、`native-receipt.json`。
本机同名目录：固定body/hash、接口/schema只读检查、原生提交、独立读回完整同key记录及transport hashes。

本次**登记动作完成**，原治理收到精确请求的持久接收记录；尚无Hermes actual claim/裁决/Acceptance/Registry/resource事实。缺件与后续办理条件维持BLOCKED，不把新ticket称为任务完成或盈利。无模型/provider/Worker、签署、Root或旧票写入、外发通知、新主任务/board/大库复制。

准备期一次system Python3.6 AST接口检查因`ast.get_source_segment`不支持而失败，尚未任何ticket写入；随后用既有API venv只读检查、现役Hermes venv完成原生操作。没有以失败触发重发或第二create。
