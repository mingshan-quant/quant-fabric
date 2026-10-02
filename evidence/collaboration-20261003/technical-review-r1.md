# 限定技术复核：engineering_task_receipt

复核时间：2026-10-02T18:16:15Z。报告文件名按委托保留 20261003。

## 结论

**存在阻断所要求 fail-closed 目标的问题，不能据此宣布该工具已满足限定技术条件。** 原有 11 项测试全部通过，但独立反例表明：终态/结果不一致、节点身份缺失、运行代次不一致、截断窗口隐藏冲突，仍可进入 `TERMINAL_RESULT_OBSERVED_NOT_ACCEPTED`；两个 CLI 反例还返回退出码 0。白名单字段也能直接输出嵌套秘密。

这里的“进入观察终态”不是生产接受。所有已测观察回执的 `production_acceptance`、`economic_evidence_created` 均为 false；未发现代码提交任务或创建经济 Evidence。本报告不签署 Hermes、canonical、生产或经济验收，也不评审实际 Hub/Worker 结果。

## 最新收窄：需修反例

主线程最新告知：实际 Hub 轨迹为 pending→claimed→running→completed，同一 generation、result_id 匹配、5 个检查点、无交易；准入重放跳过原因 task_id_seen，无 canonical_transaction。这是用户提供的本次结果，未由本复核独立验证，不纳入额外审核，不要求全项目重验，也不否定该次结果。

**需修且已复现的最小反例，仅限本工具与测试：**

1. 工具第 71-74、83-84 行：删除结果 node_id 后仍为终态观察，CLI 退出 0。缺失身份必须非零/UNKNOWN；不同 result_id 或 generation 的关联同样需要拒绝。本次实际匹配不能覆盖此负例。
2. 工具第 18-19、75、77-84 行：任务 failed、结果 success，CLI 退出 0。至少让明确矛盾不能通过；其他 completed/archived 等组合按正式契约决定，不要求自创整套状态机。
3. 工具第 76 行：已知 history_complete=false 仍走终态。相同合成账本在 4096 字节预算下隐藏旧错误节点结果，16384 字节下冲突。不能宣称窗口外重放/冲突已排除，需明确 UNKNOWN/非零或区分未完整核实的窗口观察。
4. 工具第 57-61 行：允许字段 event 中嵌套 authorization 被原样输出。只需新增公开字段 schema 校验与负例，拒绝异常嵌套记录，不需要扫描真实秘密。

**不追加阻断项：** 完全相同结果去重本身可以是合法幂等；相同 ID 但 timestamp 不同被判冲突是保守行为，不要求放宽。过期窗口仍是契约缺口，未确认正式 TTL/字段前，2000 年历史或 2099 年时间戳仅证明未检查时间，不能直接定性为本次 Hub 过期失败。原准入 task_id_seen 属于主线程证据，不替代本工具跨代/结果身份负例，但也不要求重验原准入实现。

后文保留已完成的局部复核证据。收到更新后未新增执行、未扩大范围；无需等待实际 Hub/Worker 重跑即可处理上述四类局部反例。

## 范围与证据

仅审阅以下两个文件，未阅读其他实现、生产账本或主线程收取的结果：

- [tools/engineering_task_receipt.py](/Users/dengmingshan/Documents/阿里云分布式量化项目组/.codex-work/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r72-research-continuation-20261002/main-docs/tools/engineering_task_receipt.py)
- [tests/test_engineering_task_receipt.py](/Users/dengmingshan/Documents/阿里云分布式量化项目组/.codex-work/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r72-research-continuation-20261002/main-docs/tests/test_engineering_task_receipt.py)

复核前后 SHA-256 一致：

```text
tools/engineering_task_receipt.py
cb9cf7c1c3e71d48d84e6c581f8af01116380955072f75a28e4af7841cd928da
tests/test_engineering_task_receipt.py
6c8220e193fc980195c2a0210a6ef1b1d088db3033dc18dc147758dd08b18175
```

没有 SSH、外发、网络请求、Git 写操作或生产修改。测试以 `python3 -I -B` 从 `/tmp` 运行，CPU 限额 20/15 秒、文件描述符限额 64；测试进程禁用 socket 创建，CLI 子进程仅使用合成临时账本、每次超时 5 秒。`-B` 禁止生成仓库字节码。临时夹具随 `TemporaryDirectory` 清理，持久交付仅本报告。这是进程/夹具隔离，不声称使用了 OS 级网络沙箱。

## 发现（按严重度）

### 1. [P1] 白名单只约束键名，不约束类型或秘密内容

位置：工具第 13-17、57-61、94-95 行；测试第 52-54 行。

`public_record()` 原样复制允许字段，未要求标识符和事件是受限的标量值。合成任务的 `event={"authorization": <合成标记>}` 与 `evidence_id=<合成标记>` 均直接出现在 JSON 回执中；独立测试确认 `synthetic_marker_disclosed=true`、`nested_authorization_disclosed=true`。这里没有读取或输出真实秘密。

现有秘密测试只覆盖顶层 `lease_token` 和 `details` 被排除，不覆盖允许字段携带秘密或嵌套对象。故该实现不能保证对异常账本“秘密不披露”。限定修复要求：先验证公开字段类型/格式，拒绝不符合公开 schema 的记录，嵌套内容不得原样导出；不要以打印原始异常记录作为错误反馈。即使要求字符串，任意字符串内容仍需要公开语义约束。

### 2. [P1] 身份缺失、目标变化与跨代结果均被当作无冲突

位置：工具第 71-74、83-84 行；测试第 18-22、39-42 行。

`nodes` 丢弃缺失/空 `node_id`，且比较需同时存在 `target` 与 `nodes` 才执行。下列独立反例全部得到终态观察、`identity_conflict=false`：

- 任务 `target_node=local-01`，结果删除 `node_id`，或令其为 `""` / null。
- 任务删除 `target_node`，结果保留 `node_id=local-01`。
- 同一 task 的两条任务记录目标先为 `local-01`、后为 `local-02`，结果来自 `local-01`；代码选择第一个非空目标。
- 任务 `worker_generation=2, runtime_instance_id=run-new, result_id=new`，结果 `worker_generation=1, runtime_instance_id=run-old, result_id=old`。

仅改变 task/result 的 `result_id` 也复现同样问题。缺失结果节点的 CLI 返回 0。固定错误节点 `local-02` 的对照测试会正确进入冲突，但不能代表缺失身份或跨重启绑定已被验证。

限定修复要求：身份不足应 UNKNOWN/非零；历史目标矛盾应冲突；按原消费者的正式关联契约检查任务尝试/代次、runtime、结果指向。未在本范围确认哪些字段是正式必填，不能自创 canonical 身份规则；缺少该契约时不应返回关联已完成。

### 3. [P1] 已知窗口不完整仍宣告终态关联，窗口外冲突被隐藏

位置：工具第 38-41、51-54、76、81-84 行；测试第 66-73 行。

`read_tail()` 会正确标记 `history_complete=false`，但 `complete_reads` 只检查 READ 与 parse_errors，未使用该标志。

真实合成文件反例：results.jsonl 先放同一任务、节点 `local-02` 的旧结果，再放约 5 KB 无关记录，最后放节点 `local-01` 的 success。相同文件：

```text
max_bytes=4096  -> TERMINAL_RESULT_OBSERVED_NOT_ACCEPTED
                  sources.history_complete=[true,false], results=1
max_bytes=16384 -> CONFLICT_REQUIRES_ORIGINAL_CONSUMER, results=2
```

这不是仅对 mocks 的判断：通过 `observe()` 实际读取两个临时账本已复现。相同源文件仅改变读取预算，就将存在的身份/重复结果冲突隐藏为无冲突。现有长行测试验证了截断被记录，却未验证关联阶段 fail-closed。

限定修复要求：没有可验证的任务窗口覆盖证明时，任何参与关联的截断源不得给出完整关联终态；可保留“窗口内观察”，但必须明确历史/重放检查未完成且返回非零。保留预算上限，不能靠无限读文件修补。

### 4. [P1] 任务终态与结果状态没有兼容映射，矛盾也返回 0

位置：工具第 18-19、73-75、77-84、120 行；测试第 24-28、35-37 行。

条件仅要求“任务属于任意 TERMINAL，唯一结果属于任意 RESULT”。`terminal_conflict` 只比较结果之间，完全不比较 task 与 result。

已复现 `failed + success`、`partial + success`、`cancelled + success`、`superseded + success`、`archived + success`、`completed + failed`、`completed + partial` 全部进入同一终态观察；`failed + success` 的 CLI 返回 0、stderr 为空。

最明确的问题是 `failed + success` 未给出不一致或待核状态。不能仅凭这两个文件断言所有其他组合都非法：例如 completed 可能是生命周期结束而不是业务成功，archived 可能合法保留历史成功。**缺少正式映射契约本身应阻止声称映射已核实。** 限定修复要求：采用原消费者明确的兼容矩阵；未定义、矛盾或需历史解释的组合应冲突/UNKNOWN，不要凭终态集合笛卡尔积放行。

### 5. [P2，待明确契约] 没有过期窗口或时间顺序检查

位置：工具第 64-90、103-108、118 行；测试第 18-22、56-59 行。

时间字段仅展示；datetime 仅用于输出当前观察时间。不存在 now/TTL/租约窗口/允许偏差参数，也不比较时间顺序。

独立反例全部进入终态观察：2000 年的记录；任务声明 `expires_at=2026-10-02T00:00:10Z`、结果 timestamp 为 `00:00:20Z`；结果 timestamp 在 2099 年。`expires_at` 是本次合成输入，用于展示实现会忽略窗口，不声称它就是生产正式字段。

旧历史记录作为历史观察可以合法，不能把“年龄大”直接等同于过期。本范围能确认的是：工具未验证有效期/结果到达窗口；正式窗口是否适用于本观察、字段与 TTL 均未在这两个文件中定义，不能据此认定本次真实 Hub 结果过期。限定建议：若正式消费者契约确有窗口要求，使用其时间字段、窗口和时钟偏差；缺失/格式错误/窗口外应 UNKNOWN/冲突且非零。历史观察与当前有效性应分开，不能只新增 observed_at 就声称有效期已检查。此项不要求扩展到生产协议审核。

### 6. [P2] 所谓重启/重放测试只证明纯函数确定性

位置：测试第 14-22、30-37、56-59 行；工具第 67-70、75 行。

`test_restart_replay_same_identity` 在同一进程对相同内存对象调用两次 `correlate()`，没有重启、变更代次、历史截断或旧结果重放。夹具没有 result_id、代次或时间字段，并且 sources 只有一个人工 READ 对象；这会把缺少关键证据仍走终态的行为固化为绿灯。

重复结果判断实测：

- 两份完全相同、且没有 result_id 的结果按全行 SHA-256 合并成一份，`terminal_conflict=false`，返回终态观察。
- 相同 result_id、相同节点/状态，仅 timestamp 不同，被当作两份结果，返回冲突。

后一行为是保守拒绝，不是 fail-open 缺陷；不建议在没有正式结果身份契约时放宽。前一行为本身也不能证明恶意重放，精确重复可合法幂等，但同样**不能证明**尝试身份、租约或重放有效性。全行相同不等于同一有效业务结果；结合发现 2/3，旧结果确实能关联到新代任务或隐藏窗口外冲突。

限定测试要求：增加身份缺失、跨代/不同 result_id、正式有效期边界、截断源、映射矛盾、同 ID 不同内容、完整重复与仅非语义字段变化等反例。断言 UNKNOWN/冲突以及 CLI 非零，不只断言两次输出相同。

## 隔离测试结果

原测试 11/11 PASS，failures=0、errors=0。可不写仓库地重跑：

```sh
python3 -I -B '/Users/dengmingshan/Documents/阿里云分布式量化项目组/.codex-work/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r72-research-continuation-20261002/main-docs/tests/test_engineering_task_receipt.py'
```

独立 harness 从绝对路径通过 importlib 加载该工具，使用合成 tasks/results 与临时 JSONL。六个关键反例另有明确断言确认：缺失节点、截断 metadata、failed/success、代次冲突、无 ID 精确重复、task/result 的 result_id 不同。两次 CLI 实测分别复现缺失节点与 failed/success 的退出码 0。上述 counterexample assertions 通过表示缺陷成功复现，**不是实现满足预期**。

读入预算方面：4,194,378 字节源文件、4,096 字节预算，`read_tail()` 保留 1 条尾部记录，history_complete=false、parse_errors=0，tracemalloc 峰值 9,049 字节。预算 4,095 与 1,048,577 均被 `tail_budget_out_of_range` 拒绝。证明这些夹具下未整文件读入；不是整个工具任意 JSON 下的严格 RSS 上界证明。

缺源/语法损坏会返回 UNKNOWN，固定错误节点会返回冲突，原有长行案例通过。额外健壮性观察：JSON 中非有限数值 NaN 被 read_tail 解析为 parse_errors=0，之后 digest 的 allow_nan=false 引发 ValueError，不能产出结构化 UNKNOWN。该行为不会返回 0，不归为接受漏洞；适合补充稳定错误回执测试，不扩大本次发现为生产故障。

## 可复现的最小关联输入

以下仅为合成示例，`receipt` 代表被审阅模块；不会接触真实 Hub/Worker：

```python
task = {"task_id": "check-1", "target_node": "local-01", "status": "completed"}
result = {"task_id": "check-1", "node_id": "local-01", "status": "success"}
sources = [{"status": "READ", "parse_errors": 0, "history_complete": True}]
missing_node = {k: v for k, v in result.items() if k != "node_id"}
a = receipt.correlate("check-1", [task], [missing_node], sources)
b = receipt.correlate("check-1", [dict(task, status="failed")], [result], sources)
c = receipt.correlate("check-1", [dict(task, worker_generation=2)],
                      [dict(result, worker_generation=1)], sources)
assert all(x["state"] == "TERMINAL_RESULT_OBSERVED_NOT_ACCEPTED" for x in (a, b, c))
```

## 限定交付状态

复核与相称隔离测试已完成，两个被审阅文件未修改，发现未修复。当前结果只支持“限定技术复核发现阻断项”，不支持 production/Hermes/canonical 接受、经济 Evidence、实际 Hub/Worker 协作成功或覆盖生产协议的结论。修复建议只针对这两个文件及其待明确的消费者契约；未发起任何外围工作。
