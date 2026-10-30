# Verdict: **GO**

**审查对象**
- 被审 commit：`86404be8f39795250e8594577b74bdf6c85a90ce`，tree `81513552…`，1371 个文件
- 基线：实际 Main `a39969dfc8675fc7d8e83afc775f4e9fa35951d0`
- 风险档：high（涉及 `core/`、`.github/`、`tests/test_r53_*`）
- 范围：4 个变更路径的完整前后原文，以及 S/closed_jobs/D/contract、全部 8 套测试和检查器源码；10 个 a399 before 进程和 10 个 86404 after 进程的原件；7 条新跑命令的原始日志；源码前后绑定。

**本结论不代表以下事项**
- 本次是全新审查，不继承 2077 原生 GO 或任何旧结论。
- 只覆盖 F1 这一对象的源码，不构成五项交付验收、24h 窗（NOT_STARTED）、LIVE、真实 CI、平台分支保护、merge、tag、发布或采用。
- 不涉及 Cost M1/L1/L3/F2/F3，这些仍是独立对象 B 的基线欠账。
- 请求 effort 为 high，没有平台证明。
- L1 `--skip-extra` 保持 UNKNOWN；签名、上传、资金保持禁用；E1 仍为 NEEDS_EVIDENCE，E3 仍为 UNKNOWN。
- 真实 CI 原件仍是合并前的流程门，不是本结论的前提。

---

## 一、核心改动核验（`core/producer/loop.py` `main()`，约 L328-351）

### 1. 锁获取边界
- `loop_lock.enter_context(S.lock(..., wait=False))` 外层的 `except BlockingIOError` 只包住获取这一步。
- `S.lock` 在 yield 之前可能抛出的异常有：
  - `mkdir`/`open` 抛 OSError（非 BlockingIOError），照常上抛，进入 `__main__` 后 exit 1，与基线一致。
  - POSIX `flock(LOCK_NB)` 遇竞争抛 EWOULDBLOCK，即 BlockingIOError，打印原信息并 `return 0`。
  - 生成器的 finally 已关闭 fd；ExitStack 没有登记任何上下文，因此不会泄漏。

### 2. 获取锁之后的业务 BlockingIOError
异常从 `iteration` 抛出后的顺序：
1. `finally: worker.close()`
2. ExitStack 退出，释放 `.core-loop.lock`
3. 外层 `except BlockingIOError`
4. `S.observe(action=LOOP_ERROR, loop_error, loop_error_reason, checked_at)`：真实获取 `.core-write.lock`，经 `state_locked` → `closed_jobs.load`，再经 `save_state` 的 try-only upload lock → `closed_jobs.save`
5. 裸 `raise` 重抛原异常
6. `__main__` 打印 `loop_error BlockingIOError`，exit 1

### 3. 其他异常、wait、progress 路径
- 非 BlockingIOError（如 ValueError）不进入新分支，`__main__` 照常 exit 1，状态中不写 `loop_error`。
- `--once` 的 wait 和 PROGRESS 排空语义不变。
- 没有新增宽泛 catch、重试或自动恢复入口。

### 4. 其余代码未改动
- 其余函数和类的 AST 与 a399 一致（EXACT_MAIN_PROTECTION 及 prepare 脚本中的断言）。
- 其余 1367 个路径的 mode、blob 完全一致。
- 没有触及身份、私钥、订单、风控、签名或上传代码。

### 5. 原件证据

**a399 before**
- normal 和 `-O` 下 `body_blocking` 实际 exit 0，stdout 为 `existing_loop_already_running`，状态中没有 `loop_error`。缺陷复现。

**86404 after（两组：私有 A 一组，新鲜克隆 lf1a-r1 一组）**
- `body_blocking`：
  - exit 1，stdout 为 `loop_error BlockingIOError\n`，stderr 为空。
  - 状态中 `action=LOOP_ERROR`，reason 为 `SYNTHETIC_BODY_CORE_IO`，含 `checked_at`。
  - events 包含 `worker_close`，退出后锁可重新获取。
- `existing_lock`：exit 0，原信息，events 为空。
- `body_value`：exit 1，不写 `loop_error`。
- `wait` 和 `progress_then_wait`：exit 0，worker 正常清理。

**其余新跑命令与绑定**
- check-02：Python 3.12.14。
- check-03：解析 1004 个 tracked .py 文件，不执行模块。
- check-04：entry 校验，`ok`，37 条规则。
- check-05：budget，4 个文件 / 48276 B，`ok`。
- check-06：`diff --check` 输出为空。
- 全部 exit 0，head 均为 86404。
- 检查前后 tracked 树 sha 均为 `724842ad…`，与 subject `source_tree` 一致。

### 6. 测试与 CI 改动
- CHILD 只在 `main` 调用边界替换 `iteration` 和 `SideWork`。CLI 入口、`main()`、真实 flock、真实状态写入都实际执行。
- 断言覆盖退出码、stdout 精确字节、stderr 为空、状态字段、事件顺序、锁释放和 `-O` 标志。
- workflow 只新增 1 条 trigger 和 2 条命令（normal 与 `-O`）。
- 指针为 66 B 的 canonical JSON，与 `receipt_dir` 一致。

---

## 二、发现（全部非阻断）

### A1（Low）｜`core/producer/loop.py` 约 L348-350：`S.observe(LOOP_ERROR)` 在 loop 锁释放之后才执行
- **反例**：
  1. A 进程的 body 抛出 BlockingIOError，ExitStack 已释放 `.core-loop.lock`。
  2. A 进入外层 except，排队等待 `.core-write.lock`。
  3. 在这几毫秒内，调度器唤醒的 B 进程拿到 loop 锁，写入 `action=RUN`。
  4. A 随后写入 `action=LOOP_ERROR`，覆盖了 B 正在运行时的状态投影。
- 窗口极小；B 的下一次 observe 会覆盖 `action`。
- **最小修法**：在 `with ExitStack()` 内、`worker.close()` 之后加 `except BlockingIOError: S.observe(...); raise`，让写入发生在 loop 锁仍被持有时。锁顺序 loop→write 与 `iteration` 内现有顺序相同，不会引入新的死锁序。
- **处理**：spec 要求"保持锁生命周期"，现实现与基线的释放时点一致，可以接受。保留为分歧。

### A2（Info）｜同上位置：如果 `S.observe` 自身失败，原 BlockingIOError 会被替换
- **反例**：
  - Windows 上 core-write 锁等待 30s 超时，抛 `BlockingIOError("core_lock_held")`；或者 closed_jobs CAS 抛 ValueError。
  - 进程仍以 exit 1 退出，不会出现误报 0。
  - 但 stdout 显示的是 observe 的异常类型，原业务原因只留在 `__context__`，没有打印。
- 本对象明确禁止新增宽泛 catch，因此不要求修改。

### A3（Info）｜`loop_error` 和 `loop_error_reason` 会长期残留，且没有独立时间戳
- **反例**：
  1. 故障进程退出。
  2. 下一次正常运行的 `iteration` 写入 `guardrails` 和新的 `checked_at`。
  3. 状态里仍是 `loop_error=BlockingIOError`，但搭配的是新的 `checked_at`，读者会把错误时间读成新时间。
- 字段集合是 spec 指定的，因此不在本对象中修改。
- **建议**：后续对象增加 `loop_error_at`，或在成功获取锁时把它归档到历史字段。

### A4（Info）｜`loop.py` 约 L332-334：竞争分支内的 `print` 会落入外层 except
- **反例**：stdout 是非阻塞且已满的管道时，`print` 抛 BlockingIOError。这个异常会被外层 except 捕获，把 LOOP_ERROR 写进正在运行的另一个 loop 的共享状态。
- 现实中几乎不可达。
- **最小修法**：竞争分支只设置标志位，`print` 和 `return` 移到 `try` 之外。

### A5（Info，基线，不是本 diff 引入）｜`core/producer/supply_core.py` `lock()` 的 msvcrt 分支
- 该分支把任何 OSError 都映射成 `BlockingIOError("core_lock_held")`。
- 因此在 Windows 上，`.core-loop.lock` 的非竞争类错误仍会被报告为"已在运行"并 exit 0。
- CI 只跑 ubuntu，这条路径没有测试覆盖。
- Windows 节点即将退役，记入对象 B 或退役清单即可。

### A6（Info，预期内的行为变化）
- `replenish` 的 `BlockingIOError("bounded_ready_queue_full")` 和内层 30s 锁超时，现在会如实以 exit 1 加 LOOP_ERROR 退出，不再静默返回 0。
- 如果存在 ≥6 个 RESERVED 的 cost job 且 admission 持续失败，每次唤醒都会重复记一次 LOOP_ERROR。这符合 S14 的如实陈述要求。
- 是否应改为合法等待，属于对象 B 的队列设计问题。

---

## 三、分歧（保留）

- **A1**：是否应在持锁期间写入 LOOP_ERROR。本审查接受现状，即"锁生命周期与基线一致"。另一种读法是"错误观测应在锁内原子完成"，同样保留。
- **A2**：observe 失败时应保留原异常还是 fail-hard。本审查接受 fail-hard，exit 码仍然如实。
- **D1（沿用）**：真实 CI 不是本源码 GO 的前提，但合并前必须取得。private19 和旧 2077 日志都不能替代。

---

## 本次可能漏检/误报/建议新增检查

**可能漏检**
- 没有 `--resident` 模式的进程测试，也没有 Windows/msvcrt 路径的测试。
- observe 自身失败的路径、A1 的竞争窗口都没有测试。
- 生产中非空 state 时，`save_state` 的 eligible 回调会走 D/contract 校验；child 夹具的 jobs 为空，没有执行这条回调，已如实标注。
- 状态投影和看板（board/refresh_hub_status）是否会外送 `loop_error_reason`（可能含本地路径），相关源码不在输入中。
- 行号按全文手工计数，可能有 ±3 行偏差。

**可能误报**
- check-00 日志的 sha 与旧 2077 私有日志相同：两者全文及耗时 0.256s 恰好一致。新鲜进程的 observation 时间戳是 14:05:43，与 started_utc 吻合，因此不是复用旧结果。
- 如果调度器在 B 启动前有固定间隔，A1 实际上不可达，可降为 Info。

**建议新增检查**
1. 增加 `--resident` 的 body_blocking 进程用例。
2. 增加 `S.observe` 注入失败时 exit≠0 的进程用例。
3. 增加持锁观测的顺序断言：LOOP_ERROR 写入时，loop 锁仍不可被他人获取（如果采纳 A1）。
4. 由真实 CI 原件补齐 isolated-contract 的全部 job。
5. 固定反例候选（表已满 10 条，不自动新增，由 Owner 决定是否替换）："锁冲突的宽泛 except 吞掉业务故障，并报告为正常退出"。

INPUT_SOURCES.json SHA256: 2a3c3ef028942da32be27cfc28e5d31a83b893d25138f6110d3f8e5aaa3bfd3f
Blockers: 0