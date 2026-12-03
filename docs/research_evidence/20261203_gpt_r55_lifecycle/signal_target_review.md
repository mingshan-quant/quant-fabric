# R55 signal 候选非施工者复核

GPT 云端目标迁移子席；2026-12-03 16:04 JST；未参与 signal 候选施工。

## 精确对象

- signal_revalidation.py：`19c02334578828508a999f4f296e1c399c026d3af3681ab9ee2135b13c1afac8`
- test_signal_revalidation.py：`0fc8ba1c3917f25e5fe561aabefd481a07a66f46c14e422f34173b984991a8bc`
- run_signal_regression.py：`397fa99bde7012199ec009a6a37df45049b49e11de1cb7f1fb241b0fa062e61f`
- signal_integration.md：`682ef3f9bb9628b124e38501a26baeaae83693e5fef1ecdae99e9f6089afcac6`
- 本次独立复跑：`r55/signal_target_independent_run.json`，SHA256 `40cea2444180789de16552d90ce1b116e74ddc99a82553b71cb567773d4904ec`。

结论：**该精确版本的离线纯函数/研究切片可交 Main 接入；没有发现该已声明范围内的未结阻断。不是生产 GO。**

## 实读与实测

已读上述纯函数、原测试、runner 与接入说明。独立执行：

`python r55/run_signal_regression.py --source-root r54/position_src --output r55/signal_target_independent_run.json`

20/20 通过、0 失败、0 错误、0 跳过、0 venue calls。原 WorkerPermit 测试实际导入固定源码；其四个完整 Git blob 与我本轮直接从 main `c6f467f3db52e605e2b6016af286c44bfa34cc46` 取到的 tree 独立核同，不靠路径名认版本：

- executor/account_native_client.py：c1a980b1e9ab15881690b50388a48638ef914bb9
- executor/daily_probe_ctl.py：4977d6dda8031e84d4496bd71f07bb7cbeee5ddb
- executor/position_policy.py：e1cb2a1870ab6bd61fec84f600f55180ee60b1b5
- executor/execution_environment.py：a83c22bf9ce5054b32873614964fc4f1f625057d

额外独立直跑五个输入：CREATE_ATTEMPTED、已存在 order_id、Gate UNKNOWN 各返回 WAIT_RECONCILIATION 且无 candidate；当前 rule_contract hash 改变返回 NO_CHANGE；历史 Gate NO_CREATE 原时间保留 00:00:00，当前评估 00:01:05、尝试 00:01:07，仍可返回不可执行新候选，原 receipt 时刻未刷新。全部输出 executable=false。

## 改变决定的核验

1. 本版不把持久 NO_CREATE 终态原证当短期行情观察；它保原时间，动态 ABSENT/EXPIRED/REJECTED 观察和当前账户/行情/费用分别核时效。
2. UNKNOWN、可能已经发送、已知订单不换 ID 续发；新身份只在已证未 create 的前驱分支提议，仍要求原 writer 的原子 successor claim。
3. 原机会/包期限未延长；源信号、当前评估、尝试三个时间分开；当前目标修订变化停止旧目标重试。原目标按固定 base quantity，累计已用量不因仓位后来平掉而清零。
4. 费用/信号适用性由原冻结 evaluator 决定，没有新增统一预测收益、gross-edge 或 14 天条件。无该规则的延长契约报 CONTRACT_REQUIRED，不凭“价差没变”推导仍有效。
5. 同币已有仓/已知在途分支如实给 ADAPTER_REQUIRED 和剩余量，说明承接尚缺，不是永久经济限制。

## 明确未证

这仍是可调用的生命周期算法，没有生产消费者。候选不能作为 permit；geometry/side/notional/leverage/stop/liquidation/过滤器仍由现有完整 native_plan/WorkerPermit/AccountGate 路径最终验证。原机会到新尝试的 CAS 与持久 claim 只有测试消费者规格，尚未接入生产。新旧时间语义还涉及 WorkerPermit、费用 quote、position_policy 原入场窗，不能只改一个 TTL 端点。

不把 20/20 记成九个实际机会已恢复、真实下单已发生、额外收益已证明或现役 gate 已替换。当前独立结论仅绑定上述文件 hash 与纯函数接口边界；包装变动可复用算法审查，但应核最终路径/测试装载。
