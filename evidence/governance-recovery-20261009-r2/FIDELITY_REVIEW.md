# LIMITED GO: faithful conditional resource binding

结论：允许有源确定性绑定器采用一对一 policy 别名、时间向后收窄、模型300秒/总预约2100秒，形成条件资源接收准备物。无需重复付费，不改原JSON，不制造新决定、qualification、签署、Registry登记或grant。本审不生成实际绑定文件。

## 原生内容与传输

- 原final为6945B，SHA256 `ea64ea49aa5852b01dc0060fc75b2431a8aafacb1e3ff40639bdc36cfb783b01`。实际是 `ADOPT_CURRENT_OWNER_TASK_CAP` + `APPROVE_BOUNDED_RESERVATION_PENDING_QUALIFICATION`，不是WAIT；也不是已生效的机器ALLOCATE。
- Owner/SOP摘要及receiver `t_6d3eba11` 与原请求相符；100元是同一完整任务上限，不是额外机器grant。旧请求和风险原件保留。
- 已读 `../fee-review/R3/postrun-diagnostic/ORIGINAL_PROTOCOL_REPORT.json`：Huygens实际HTTPX离线完整Brotli解码确认STOP、SDKcompleted/!failed、Provider content与SDK final逐字摘要一致；未追加Provider。这是恢复后的传输证据，不删除原protocol=false/UNKNOWN收据，不等于原Cloud账/收据已修复。实际费用仍UNKNOWN，usage不是账单。

## 精确忠实映射

1. `mission=CODEX-QUANT-ROOT-ASCENT-20260909`、`batch=g1g2-ascent-20260926` 从原Owner/请求及原consumer常量绑定。模型mission保留完整原串，模型batch保留为attempt描述；complete_task_id和attempt_key分别留在溯源侧车，不把attempt改当新batch或新任务。
2. policy原ID后缀42字符，而原 `directory()` 仅允许41。可用确定性一对一别名，例如 `economic-loop-c01-finite-governed-successorfix-20261009-t_6d3eba11`；记录原ID、别名、规则、原final及请求hash，原写者需确认无碰撞/create-only。decision_id/resource_id不刷新；policy、resource、qualification等后继引用必须一致使用最终别名。
3. `not_before=max(原decision_at, 原not_before, 真实binding_at)`；真实binding_at尚未产生，不能用fixture代替。`expires_at` 固定 `2026-10-11T09:52:17Z`，不补回原任务期限的分数秒，不滚动延期。绑定时已到expiry则失败。原decision_at来源是请求assembled_at_utc，不冒称为实际模型生成时刻。
4. 原420秒超过原供给契约研究模型上限300秒。显式记录“有效预约收窄”，将 `policy.budget.max_model_seconds`、`resource.limits.max_model_seconds` 同设300；两处 `maximum_reserved_worker_seconds` 同设2100，即1*300+1*1800。profile timeout<=300，仍1次/0retry/0tools/8192tokens/并发1。不能说原JSON原本批准值就是300/2100；不得把本次治理runner420秒与未来研究profile混同。

## 原消费者与准确边界

原 `research_development_finite_allocation.register(root, bindings)` 收 `decision/receiving/qualification` 三个ref，不直接收当前通用operational JSON。其native exact schemas、身份和verdict还须由真实有源接收流程形成；不能现在将conditional意图无条件改成已授权ALLOCATE。未来qualification必须绑定最终派生decision/receiving/material/接口及policy，仍由原HMAC/Registry资格验证；本结论不代此步骤。

原源码定位（本目录冻结源）：finite `24-25`身份、`56-60`ID、`74-113`decision及窗口、`117-167`resource一致性/算术/profile、`183-193`qualification精确引用及签署核验、`311-334`时间/CAS前像/实际材料、`393-440`原register；supply `35-56`policy及300秒上限。

下一最小动作：Main保存不可覆盖的conditional原文/hash及接收comment；实际helper绑定以上差异并给出mapping侧车，随后仅窄核该文件。Cloud parenthook/实际材料路径及新资格到位后，才由原消费者办理登记。无需先完成CostR4/FT2026.9；D实际写路径仍必须与绑定材料一致。未检查新的现场状态，不据此宣称可立即派研究。

已有6项纯fixture保留于 `BUSINESS_CONTRACT_CASES.json`：原ID、窗口、420三项反例；别名、300/2100收窄正例；过期绑定反例。仅选取原纯函数验证，不是完整register通过。本次收口未增测试、未读reasoning、未新付费、未派任务、未远端写入。
