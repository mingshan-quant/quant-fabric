# 独立复核：入场到期、持仓目标与新规则增仓

审查者：GPT-6 Astra Pro / expiry_independent，未参与被审生产实现。2026-12-03 15:28 UTC（12-04 00:28 JST）冻结。
范围：真实函数差额与直接源码调用链。未跑官方 SDK、完整 Root/Worker/订单链，未接现场、交易所或真钱。此结论不构成生产采用 GO。

## 结论

1. **dfa8634a 的原反例成立，后继已修该用例。** 同一规则修订、无退出信号，A 已持仓 1；只让 A 入场期限经过，旧函数丢失 A contribution，目标 1→0，实际 reconcile 产生 CLOSE。独立重跑与原 result.json 字节一致。
2. **558ef957 的保仓修正有效。** 同一输入在新函数保留目标 1、retired_packages=[]、状态 AT_TARGET；账户空仓时禁止重补到期旧目标，得到 WAIT_RULE_ENTRY_AUTHORITY。两项应记为修正有效，不能继续以旧 CLOSE 报当前缺陷。
3. **仍有新差额阻断：已满额持有的到期 A，会拦住有效 B 的合法新增部分。** A 贡献 1 已实际持有；B 当前有效、给定批准新 long 1；总目标 2、当前仓 1、在途 0、差额 +1，却仍 WAIT_RULE_ENTRY_AUTHORITY。独立重跑 review_delta.py 与 delta_result.json 字节一致。仅将 A 也设为有效、其余相同的独立合成控制输出 ADD。
4. **到期 A 的原退出未接入该多规则求值链。** 保留贡献只解决了自动归零；Worker 仍先排除到期 source，求值器不再对 A 调 get_exit_signal。把 A 的 exit_long 信号直接送到新纯函数亦被 live_net_rule_members_changed 拒绝。这里只判断新多规则贡献链；原 writer 的原生管仓退出仍会执行，不能据此宣称全部现场退出已停。

最新已取头：65f4775ca7b2c9fcf83d1e70dfba9cff424b6b43（PR 15:27:22 UTC 更新）。与 558ef 相比，以下四个关键文件 Git blob 均未变，因此上述新差额仍在该头；本轮所读 live_account_v1.py 差额仅把 filled 的缺省/None 读值归零，不修复上述两项。

| 文件 | 558ef / 65f 的 Git blob |
| --- | --- |
| executor/live_net_targets.py | bd03b4bfda15c6b77c1ebdc259776ce401d00e56 |
| executor/account_native_client.py | 30d1c929f29338f6af278ae866f14bc7d1067a54 |
| executor/account_native_ordinary.py | 88059480e8a21dffa75fe372ac28a61074c035fc |
| executor/live_orders_v1.py | 4785e34b9b5d8af41d792659c47ee0f478a38de5 |

## 契约与源码依据

[SOP S25 / S31](https://github.com/aba415319ming/quant-fabric/blob/bf49c2d0289faf9b133043571f0c9f0e344c8a52/SOP.md)要求入场到期只停旧包新开，存量沿原退出。Root 的 [_rule_member](https://github.com/aba415319ming/quant-fabric/blob/65f4775ca7b2c9fcf83d1e70dfba9cff424b6b43/executor/live_account_v1.py) 将 source.expires_at 设置为 entry_deadline(record)，因此本反例的期限确属入场授权，不是已签退出或强制退役时点。

[当前 live_net_targets.py](https://github.com/aba415319ming/quant-fabric/blob/65f4775ca7b2c9fcf83d1e70dfba9cff424b6b43/executor/live_net_targets.py)按完整 published 集保留 expired contributions，修掉旧隐式退役；但 reconcile 对 OPEN/ADD 使用 expired * change > 0 的标的级拦截，不判断旧到期目标已被实际持仓完全覆盖，也不区分新增差额归属。因此批准 B 新增的证据被 A 到期吞掉。

到期退出的直接调用链：

- [WorkerPermit.live_rule_inputs / iter_live_rule_payloads](https://github.com/aba415319ming/quant-fabric/blob/65f4775ca7b2c9fcf83d1e70dfba9cff424b6b43/executor/account_native_client.py)：165–166 按 expires 过滤，202–203 只验证并传出 eligible。
- [observe_live_rule_inputs](https://github.com/aba415319ming/quant-fabric/blob/558ef957f72d2caea61347d485494deed89df3a4/executor/freqtrade_bootstrap.py)：1246–1255 从这些 members 构造 sources 并调用 evaluator。
- [LiveRuleEvaluator.evaluate / _signals](https://github.com/aba415319ming/quant-fabric/blob/65f4775ca7b2c9fcf83d1e70dfba9cff424b6b43/executor/account_native_ordinary.py)：158–159 只求这些 sources；253–254 才调用原 get_exit_signal。_check_current 187–188 还要求每个 source 未到期。
- apply_rule_decision 的 members 同样排除到期源。新 entry_expired_targets 保留量没有消费该到期规则退出信号的入口。

Root.prepare_rule_net_targets 已调用真实 apply/reconcile 并持久化结果；在本轮逐一读过的九个变动 executor 文件中，该方法只有定义，未见生产调用。故以上属于可进入后续接线的确定函数缺陷／调用契约缺口，不是假定现场已经按它发单。

## 独立复跑与边界

原探针只 AST 提取四份完整、Git blob 验证通过的函数／类，不手写替代算法。合成账户原生记录与场所记录一致，原订单已成交、无在途，无 unknown；受管 Trade ID 为 1。新探针复用相同依赖，只替换已钉新 net 文件。全有效控制是另建并重新计算哈希的合成世界，不修改任何真实签包期限。

可从对应完整冻结 checkout 复跑：

```sh
python probe.py --source-root /path/to/dfa8634a-checkout --output /tmp/old.json
python review_delta.py --source-root /path/to/558ef957-checkout --output /tmp/new.json
```

| 输出／脚本 | SHA-256 |
| --- | --- |
| 原 result.json = independent_result.json | be7094ad24926fb535c2ec21aef16f097534f9c3b8790fab3e4a97ea5b83e558 |
| delta_result.json = independent_delta_result.json | 837a8ce79f6e1cc16312396422f7ddecc3b0fd73c959023b74c731c0311e821b |
| independent_558_result.json（旧例修正＋到期 A exit receipt 被拒） | 1cec995d00cb56c762741a213f4427bf9ca3cf664e1a7c45ab5bc3f6c0ee775c |
| probe.py | aacb9bd36c73adb346f796021d33b209349f7ae99e99ac8b19faa97039e24707 |
| review_delta.py | 230b426efcac6e5f0ca8d292c757c720ff60903130733d1d7a20db45abfef7bc |
| 新 live_net_targets.py | ecc391a0896dacc3c159d6298c9245d5636e124d9152952b6ea2dbbaeaaa7c26 |

批准数量只是纯规划器的输入契约，本探针不证明实际准入、allocation、持仓归属账、订单许可或费用闭环已通过。没有实际原签包 5143 字节，不能由此生成其原信号／持有／退出规则卡。

## 能推翻本结论的最小检查

对原冻结边界给出新源码及实际原函数结果：保留到期 A 已持 1；允许当前有效 B 经原资金策略批准的 +1；空仓时仍不补旧到期 A；A 原退出出现时只撤 A 的贡献、按实际净仓退出并保留 B；这些过程不重置原 unknown 或场所编号。若证明另有已接生产通路承接到期 A 的原规则退出，须给该通路直接调用与版本，不能以原 writer 的通用退出代替不同 A 规则。

修复由原 #1064 施工者继续；本切片不重复写实现。源／装机／运行／生效分报，不以本函数复跑替代整链差额审查。
