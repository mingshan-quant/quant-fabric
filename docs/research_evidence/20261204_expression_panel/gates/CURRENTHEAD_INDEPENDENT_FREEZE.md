# c078 原件差额冻结

范围：仅复核 8ccb 单切片的一次消费、signed-net 启用与在途边界，不覆盖整个 PR。先读源码差额，未读 #949 新作者评论。base `8ccb1c4488a1134a65416fb9d01243bf646f9c06`，head `c07843715acecfa5d5eaa86171b84d828f08f35b`；比较返回 ahead 2 commits / 13 changed files。

- live_orders_v1.py、account_native_client.py 的 blob 均变化，禁止直接继承旧头 GO。
- 差额集中增加已发布 signed-net 规则的 `live_rule_entry_until` 生命周期；target 在最终 Wire 会读 control、读 Owner 开关并再读 control 校验相等。
- 原普通入场 `entry_allowed` 与 `create_once` 条件提交/最后 marker 读取/唯一 vendor call 的分支未改变；`net_activation_enabled` 的身份绑定未改变。`_owner_entry_allowed` 新增 control 参数路径，普通入场仍走默认路径。
- Controller.publish_rules 所在 live_ctl.py 不在 13 项变更列表。未观察到新共享锁/封口确认，因此旧的“最终成功读后 marker 才发布”调度边界仍预期存在，必须对新头复跑才下结论。
- Root 未决在途集合所在 live_account_v1 片段在差额中没有被改掉；自动续入、初始包到期后的已发布规则授权以及空仓换 writer 是本次更宽的新行为，三个旧场景不能给它们 GO。

预定推翻条件沿旧 freeze：若 marker 先于最后读取仍出现 vendor create，或一 client 重放第二次 create，立即 NO GO；若找到实际共锁/封口协议或新头不再重现晚 marker 行为，撤回对应竞态窗口判断。对整个续期/轮换不作结论。
