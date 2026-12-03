# R56 非施工差额审：坏政策按仓隔离

## 结论

**GO，仅限纯模块差额**：`executor/held_rule_adoption.py` SHA256 `bdb636859a9cc40537b6a9224318f9ffd9bf7aeb20f9939ec3c8425b0af13cbd`。

本席先读目标、冻结源码及实际消费者，形成 `external_independent.md`；后读取 Claude `7371161830`、Main `7371465392` 的原反例。没有导入作者测试或结果，独立编写 `tests/source_fixtures/r56_held_exit_isolation/independent_review.py`，逐一运行原 PR1056 版本与本次候选。14 项通过、0 失败，不复跑无变更 R55 39/20。

## 实际核到

|反例／差额|原 PR1056|本次候选|
|---|---|---|
|BTC 替代政策 owner 不符|整张视图抛异常|BTC、ETH 均继续 ORIGINAL_EXIT；单列 policy_errors|
|BTC policy hash 非法|整张视图抛异常|两仓原退出保留，不把可核原归属降为 unknown|
|同仓两份替代政策|整张视图抛异常|两份均不采用；正反输入顺序产出相同|
|BTC timeframe 非法|异常处理分支再次抛异常|只记 BTC unknown/data_error，ETH 原退出继续；BTC 新开仍封锁|
|BTC 坏政策、ETH 有效政策|整张视图抛异常|BTC 保原退出；ETH 的有效替代政策和内容保持|
|无 key／坏型政策对象|整张视图抛异常|逐条 policy_errors，健康原退出保持|
|is_open 为 1、字符串 true、None|原版对真值存在误读或漏过|不授该仓退出路由、不解锁已知币新入场，其余仓保持|
|缺 run_id 或 id|全图错误或错误扩散风险|局部 unknown，不解锁对应币，健康仓保持|
|健康原件、有效替代政策|原合法输出|既有字段逐值相同；旧币池、未持仓依赖币与新币的行情并集保持|

所有测试同时确认 state、trades、policies 输入不被修改。原规则已到期仍生成原退出，候选只在现行新开规则下获得可入场币集合。

## 限定与后效

- 本次审查不等于已有生产调用者、原生全栈或 LIVE 带仓接替已通过。尚须接入实际消费者、原账户事务、完整 owner 上下文、行情缓存并集与原订单门禁。
- 无可恢复 pair 的坏行会报告 `unknown_owners`；该情形的账户级门禁仍属原调用者责任。不能从纯视图的其他正常 entries 推断账户被放行。
- 已认证 state/target 是函数前提；本修复不扩展为任意损坏 state 的全局校验器。
- 后续候选源有字节变化时，仅按实质差额复核；不把此 GO 迁移到不同源或运行版本。

## 原件与复跑

- 原 PR head：`98eb5c83fcd4f76e87ebf7025cb030ad885529f0`，原模块 Git blob：`d422f161981f686a8e0f962b2af061e405533727`。
- 原问题：[Claude 独审](https://github.com/aba415319ming/quant-fabric/pull/1056#issuecomment-7371161830)、[Main 四反例](https://github.com/aba415319ming/quant-fabric/pull/1056#issuecomment-7371465392)。
- 命令：`python tests/source_fixtures/r56_held_exit_isolation/independent_review.py --module executor/held_rule_adoption.py --baseline /tmp/pr1056_held_rule_adoption.py --output docs/research_evidence/20261203_gpt_r56_lifecycle/external_fix_review_result.json`。
- 脚本：`tests/source_fixtures/r56_held_exit_isolation/independent_review.py`；完整输出：`docs/research_evidence/20261203_gpt_r56_lifecycle/external_fix_review_result.json`。

可移植脚本 SHA256：`630db5b7711edc4a017e20c0aa1e03859730ffb17f0812052925e1a2c5ffeae4`。候选与基线均由调用者传路径，脚本运行前固定核上述源 hash；14项断言与独审初稿相同。

测试runner在Python优化模式（`-O`、`-OO`或对应PYTHONOPTIMIZE）直接拒绝，防源hash和断言被关闭后误报PASS；不影响生产模块。
