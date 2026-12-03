# c078 当前头：一次消费与启用边界复验

审计头 `c07843715acecfa5d5eaa86171b84d828f08f35b`，比较基线 `8ccb1c4488a1134a65416fb9d01243bf646f9c06`。2026-12-04 03:37 JST 已完成原函数复跑。先源码差额与独立冻结，未打开新作者评论；不将“422 项/现场 0 仓 0 单”计为本席证据。

## 当前结论

**对一次消费与旧式启用边界重新给予有限 GO；不提供整个 c078、授权续期、自动补充或换 writer 的 GO。** 这不是复制旧头结论：两个被测源文件 blob 均改变，已用新 manifest 重跑原样三个场景，实际退出 0。

| 新头原函数场景 | 实跑 vendor_calls | 状态/含义 |
|---|---:|---|
| marker 先于最终读取 | 0 | REJECTED_NO_ORDER；旧式入场拦截有效 |
| 原 client 调用两次 | 1 | RETURNED；不重复 create |
| 成功最终读之后、vendor 前发布 marker | 1 | RETURNED，vendor 看到 marker；仍不能保证“启用返回后绝无旧式 POST” |

第三项仍只是严格切换承诺的反例，未证明重复敞口或预算逃逸；Root 的未决在途集合仍保留 PREPARED/SUBMITTING/UNKNOWN/RETURNED。若既有合同允许已线性化的原请求完成，本切片没有新增阻断，继续同 client 对账。若要求强切换，Main 仍需共享临界区或 worker 封口确认；多一次无锁文件读取不能替代原子性。

## 差额为何不能直接复用

GitHub 原比较返回 ahead 2 commits、13 changed files，完整列表见 CURRENTHEAD_COMPARE.json。已锁本切片 8 个源码和 2 个相关测试原件，10 个 Git blob 全部验过。

- `live_orders_v1.py` blob 从 `b944e0856f0f1dce9728ccc22b61599acd78be45` 变为 `19e70f778d1d1a9bccf267340ec5671eff991a18`。
- `account_native_client.py` 从 `d84eeeeca103685048b5c89931414f8206369482` 变为 `267359f48aee6e84054f4c01b9ad52cdd86c3615`。
- AST 比较证实 `entry_allowed`、`create_once`、`net_activation_enabled`、`WorkerPermit.predispatch`、`before_create` 本体未变；不过被调用的 `_owner_entry_allowed` 增加了 target control 路径，所以仍选择按新头重跑。
- 新 target 路径用 `net_entry_deadline` 校验受保护规则期限，并在 Owner 开关读取后再次核 control 未变。普通入场仍走默认 deadline 路径。
- `live_account_v1` 新增 `replenish_rule_inputs`，stage/publish 同事务；从在有效期内的已发布规则投影 `live_rule_entry_until`。Supervisor、Root、AccountGate 与 Worker 的相关差额允许净目标按该期限判断。这些是实质新增行为，三个普通入场场景不能把其授权范围、续期正确性、自动换 writer 一并认证。
- `Controller.publish_rules` 所在 live_ctl.py 不在 13 项改动中；本次未发现覆盖 marker 发布和最后 vendor create 的共同锁/封口协议。

## 复跑与交付

README 提供 repo 根命令；`reproduce_activation_boundary.py` 现支持独立 `--manifest`，默认仍是 8ccb 的 NEWHEAD_MANIFEST，不破坏旧复现。当前结果原件在 CURRENTHEAD_REPRO_OUTPUT.json。仍为原函数 AST + 临时 SQLite + 假 vendor，非现场或 Root/Worker 端到端结果。

PR 只追加 CURRENTHEAD_* 证据、更新后的脚本与 README；不要复制 currenthead/、newhead/、original/ 目录。此复核没有写共享 Main、没有现场连接、没有交易或外部留言。
