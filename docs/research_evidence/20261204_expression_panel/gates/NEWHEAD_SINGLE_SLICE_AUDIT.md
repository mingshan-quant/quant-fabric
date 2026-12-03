# 8ccb 单切片：一次消费与启用切换

源头：`8ccb1c4488a1134a65416fb9d01243bf646f9c06`。范围限原入场许可、最终 vendor-create 与 signed-net 启用。先读原件并落 `NEWHEAD_SINGLE_SLICE_FREEZE.md`，再读 #1064 评论 7387928946；该评论的 377 项与现场状态不作为本席实测。

## 结论

**有限 GO：可支持“原 client 一次实际 create；最终读取已见启用时旧式 create 被阻断”。不能签“启用返回后绝无旧式 POST”这一更强保证。** 本席未找到重复开仓或逃逸账户预算的实际反例，不应把一个已线性化的在途请求完成当成已证的风险绕过。是否要求强切换边界，须由既有产品合同决定；当前评论明确保留原回执沿原编号查询，与保留在途身份相容，不需要新增用户审批。

| 原件/分支 | 本席已核行为 | 证据边界 |
|---|---|---|
| `account_native_client.py` `WorkerPermit._permit` 362、`predispatch` 415、`before_create` 492 | 精确 body/身份/费率绑定；15 秒许可与 signal TTL；REQUESTED→ARMED→CREATE_ATTEMPTED；不把 ARMED 当新许可 | 源码读审，未重跑整套原测试 |
| `account_native_root.py` `update` 832–839、866–869 | 新普通 REQUESTED 在启用 marker 可见时被拒；ARMED 不再铸新许可 | marker 读取本身不等于覆盖整个函数的共同锁 |
| `live_ctl.py` `Controller.publish_rules` 317–400 | 当前运行/写者/源码、已装 Worker 能力、原数据库、fresh gate 均校验；先写身份绑定 marker，再投影 signed-net gate | `live_transition.lock`、selection lock、single_bot.lock 不覆盖 worker 最终 POST 的同一段临界区 |
| `live_orders_v1.py` `entry_allowed` 95–111、`create_once` 295–361 | PREPARED→SUBMITTING 条件更新只有一位赢家；SQLite 等待后才读取 marker；非首次仅查原编号 | 以下假 vendor 原函数探针真实执行 |
| `live_account_v1.py` 704–765 | Root 把 PREPARED/SUBMITTING/UNKNOWN/RETURNED、请求 REQUESTED/ARMED/CREATE_ATTEMPTED/UNKNOWN 及未结账户承诺列为未决 | 因此“晚切换仍一次 POST”不自动推出新净目标同时下单；若要声称双发，必须另有反例 |

## 可跑首反例与两项正检验

命令见 README；输出 `ACTIVATION_REPRO_OUTPUT.json`，实际退出 0。脚本先校验原文件 Git blob，实际执行原 WireJournal、原受保护文件读取与 marker 绑定。唯一 vendor 是临时类，不连网络。

1. **marker 先于最终读取：** vendor_calls=0，`REJECTED_NO_ORDER`，原因 `live_wire_entry_authority_closed_no_order`。
2. **同原 client 调两次：** vendor_calls=1，第二次返回已有 RETURNED；未重复 create。
3. **首反例（仅反驳强切换保证）：** 在原 `entry_allowed()` 已返回 True 与 `self.create()` 之间注入原格式启用 marker；vendor_calls=1，vendor 看到 marker 已存在，状态 RETURNED。这是确定性调度注入，非现场事故。该状态正处于 Root 源码未决集合。

第三例不能写成“启用没有任何保护”：若 marker 早于最后读取，第一例证明阻断。也不能写成“重复下单”：实际仍只有一次 vendor create，未决身份没有消失。

## 最小处置与归属

- 若合同允许启用之前已经进入最后提交边界的原订单完成：维持原 client 与原预算，不重新发许可、不换编号重试，待原回执对账；对外陈述应明确这个在途边界。此解释下本切片无新增阻断，不因本席另开等待期。
- 若合同必须“启用命令返回即再无旧式 POST”：Main 需把 marker 发布与 worker 最终读取/唯一 create 置于同一可证明的串行协议，或先关闭新许可、取得 worker 已封口确认并排空/保留所有在途原编号，再返回启用成功。不能靠多读一次文件声称原子性，也不能把 UNKNOWN 删除后重发。该加强要求本轮未有独立授权需求；属于 Main 技术实现选择。
- 翻转条件：单 client 可再 create、marker 在最终读取前已可见仍 create、或找到实际跨进程共同锁/关闭确认机制，则按 `NEWHEAD_SINGLE_SLICE_FREEZE.md` 对应结论翻转。

本报告不为整份 PR、现场安装、币安档位数学、原型 LIVE sizing、签包依赖或授权续期提供 GO。未改 Main 共享域，未留言 GitHub。
