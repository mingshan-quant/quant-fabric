# Cloud费用r4限定独核

时间：2026-10-09 09:14北京时间（独立检查输出UTC 01:14:43）。接收者：Main；原Cloud保留实现责任。本次与Hermes恢复独核分离。

## 结论

**SCOPED_OFFLINE_GUARD_GO / PAID_EXECUTION_HELD**。

本次窄范围未发现新的阻断反例。当前真实1.60元批准在 `--execute` 支持入口、业务SDK初始化前被拒，不能通过task/JSON/env字段变成2.17元。一次业务session和一次物理请求预留的隔离生命周期检查通过；这不是实际SDK、HTTPX、Provider或生产资格。

当前冻结明确不能付费执行：保守峰值预留2162688微元大于1600000微元；未来批准及独立发送资格源码pin均为null。批准未变更，旧UNKNOWN不退款，未消费新额度。无需为本次审阅再问Owner，也不得把本结论作为补写未来批准/qualification字段的依据。

## 固定身份

- 本地Git `ls-tree` 确认namespace：`evidence/governance-send-once-r4-20261009`。
- payload：`b13aed0f9bc4b38a21b229eb68c4cce038a456eb`。
- metadata：`60b6234d837f01493030556a6b1dc3581b5c3898`。
- manifest SHA256：`766b2d1fbcdb31adcb6b6c1bcf603085c25c407dde440260ef69f83b92a056ad`。
- payload tree `07f9e4bf51098f5c6e27f8aa0d42a7c13eebb1cc`、14件90954B逐件字节/哈希全匹配；metadata只多manifest和REMOTE_READBACK两件，所见payload不漂移。
- current-owner fixture与Main本地批准原件字节相同，SHA256 `6633f38e0ba4a05961d5f1b5836e2a65e87791755830f60a885577fa1c6b6f4c`。没有读取账户凭据。
- 本次没有fetch、clone、远端查询或网络访问。冻结副本仅导出至本独核目录 `closure/`，未改本地Git工作树或原候选。

## 已验证的门

1. **真实1.60在SDK前HELD。** `runtime/native_governance_once.py:131` 在run_native前写排他HELD终态并exit2；独核运行实际main函数，SDK入口替换为一旦到达就失败的哨兵。SDK调用0，session及execution-start均未建立；第二次进入未覆盖第一次终态。
2. **未来2.17不能字段自批。** `approval_contract.py:37` 按完整原始批准SHA解析额度；修改原文2.17拒绝。qualification多加金额/permission/未来SHA字段、环境变量或提供99元合成余额，均不改变真实1600000帽。`approval_contract.py:10` 两项null pin保持，单有更高数字不够形成发送资格。
3. **session单次、保守保留旧UNKNOWN。** `peak_send_once.py:149` 对旧inspection/native identity/start及当前business reservation拒绝新session。并发两个隔离接收仅一方成功；fsync异常后已创建文件仍挡住重启。`native_governance_once.py:35`另在导入/构造SDK前排他记录sdk-start。未删除、清账、迁目录或新建真实票据。
4. **物理请求预留单次。** `peak_send_once.py:168` 最后边界复核路线、请求内容、策略、source与固定state，`201`行在transport前排他写wire和金额预留。独立单元接缝用内存财务gate double进入后续状态机，只用于验证第二预留、异常/重启及旧outbound/start挡板；它不是实际未来批准，未修改两项源码pin、Owner原文或真实qualification。一次预留后保持UNKNOWN_NOT_REFUNDABLE、actual_charge=null、refund=false；第二次和新guard重启均拒绝。
5. **终态不偷换接受。** 原到期/绑定漂移拒绝；SDK completed/exit0不能独自得到完整治理结论，Provider长度截断/不完整SSE仍HELD，未知费用不转0。治理捕获成功也不签署、不形成grant或Registry消费。

逐项结果见 `INDEPENDENT_RESULTS.json`：17项通过，0失败。复现 `python3 -B review_offline.py`，只依赖本地固定Git对象和标准库；产生的小fixture位于本独核目录并在结束清理。源码闭包及完整输入身份见 `IDENTITY.json`。

## 不扩大的事实边界

- **SDK前HELD特指 `--execute`。** 当前代码显式保留 `--inspect-request`：会初始化一次业务SDK并耗用唯一session，但不允许Provider发送。它不是免费可重用的资格预检，本次未运行，也不得将它当本次独核允许执行的下一步。只需零网络资格验证时沿隔离fixture，不消费真实业务session。
- 本环境无HTTPX/httpcore；未安装依赖，未复跑Cloud 22项，未声称独立通过其5项真实HTTPX/fake-transport测试。保留其原22通过及两次失败记录作为Builder来源，与本次17项分列。物理预留单次已独核，实际installed SDK至HTTPX最终发送钩子的完整采用仍待适用零网络隔离资格。
- 未初始化现役0.21.5、未读dotenv/config/密钥或实际state，不断言现场尚无旧session。实际采用前由Main核原固定state中旧启动、费用UNKNOWN和消耗身份，不能按候选Git namespace建新票。
- `runtime` / `resource_binding` 在候选内主要验证内容引用及漂移，不靠程序自行辨认合法资源。它们的真实内容/适用性由Main的原有权资格过程确认，并最终绑定到受审发送资格整件SHA；当前null pin正是避免任意文件加main_verdict文字即可发送的禁发门。
- SDK/解释器/HTTPX版本、实际模型与原账户CNY费率、账户余额来源/时点及资源注册仍需真实适用依据。沿已存费率/context做的2162688微元算术是保守预留，不是实际账单；本次遵守零网络，未刷新官方资料。
- Python出站守卫不是全OS沙箱；其有效性以固定已验调用闭包为界，不声称约束任意native代码或恶意同uid写者。此项复用原r2边界，不新造平台。

## 后继和充分门

当前足以接受的仅是“禁发正确、原账保留、候选离线生命周期护栏”技术范围。当前1.60仍必须HELD，2.17没有获批。

未来若原有权流程确实提供新的有效批准，须先保留原文、同消耗身份、原期限/目的和旧UNKNOWN，再由受审successor绑定真实批准及独立发送资格哈希，补实际账户/价格/资源/SDK闭包资格和原登记消费。不能直接把两个null变为任意字段，也不能用当前技术GO代未来签署。真实业务inspect如已耗session，不因加额度自动恢复一个session。

Main为本地独核下一接收者，原Cloud为必要返修者。本轮未触Hermes R4 driver写面、无业务SDK、无Provider、无生产/远端写、无真实费用或研究注册。仅证明本地回证保存；Google/Registry/Hermes签署及Dots消费均未由本审阅执行。
