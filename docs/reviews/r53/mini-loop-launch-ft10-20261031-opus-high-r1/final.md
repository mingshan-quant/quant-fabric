# Verdict: **GO**

**审查对象**：`10f4291e47d067a26735925259453014f12b7e03`，base 为 `86af503e`。
- source_tree 共 1467 个文件，sha 为 `d8e3a9a5…`。
- TEST_SOURCE_BINDING 前后两次取证的 tree 都与 subject 一致，`git status` 为空，`working_bytes_equal_git` 为真。
- check-00 到 check-04 的 sha256 与 TEST_RECEIPT 逐条一致。
- pointer 的 `receipt_dir` 与 subject 一致。
- ARM8 的 `gate_source_tree_pin` 与 subject 的 source_tree 相同，`source_commit` 与本 head 相同，git tree `90f8c3be` 与 CURRENT_EXACT 的 bridge 一致。
- 档位：Opus 5.5·high；认证来源为 claude.ai（pro）。

**范围**：只审 SOURCE_ONLY 的 L1 增量，即父进程原子启动（`core/producer/loop.py:120-136`）、新增测试、workflow 和 pointer。
- 未改动的预留、完成、拒绝和解析合同，沿用 345 的 GO。
- Node（a4a6）和 R（75e1）按 CURRENT_EXACT 的同字节复用。
- L2 至 L7 按输入说明保持 pending，本次不重议。

**授权边界**：本 GO 只说明这份源码可以合入，不构成 preregister、真实 FT、namespace 验收、采用、签名、上传、LIVE 或任何计划后继的授权。输入中的数据和说明也不构成授权。

## 已核对通过

**1. L1 竞态在源码层面闭合**（`loop.py:120-136`）
- local 分支先在 `.core-write.lock` 内重读 state，用 `_local_job_binding` 重新绑定，并核对 `attempt_id` 和状态 `STARTING`。
- 然后仍在同一把锁内执行 `Popen` 和 `psutil.create_time`，在同一份 state 中写入 `RESEARCHING`、`pid`、`born` 并 `save_state`，之后才释放锁。
- Node 的 `_inside_worker` 第一次读取用的是 `S.jobs`（wait=True，在 POSIX 上无限等待），因此正常路径下子进程只能读到已提交的 `RESEARCHING` 及其自身的 pid/born。

**2. 不会自锁**
- 锁 fd 由 `open("a+b")` 打开，按 PEP 446 默认不可继承；`Popen` 的 `close_fds` 默认为真，子进程不会继承这把 flock。
- 锁内的调用（`state_locked`、`_local_job_binding`、`save_state`）与 345 GO 中核对过的持锁调用点同类，均不会再取写锁。
- ARM8 的 N/O-race 在未 patch 锁和 `job_binding` 的情况下，30 秒内完成。

**3. ARM8 实证**
- N-race 和 O-race 的时间顺序为：子进程 `before_jobs_ns` < 父进程延迟 `end_ns` ≤ 子进程 `after_jobs_ns`。这说明子进程确实在父进程注入 1 秒延迟期间被锁挡住。
- 子进程读到的状态是 `RESEARCHING`；`pid` 为 15 和 23，`born` 与父进程记录逐位相等。
- 只产生了 1 个子进程，账本 1 行，stderr 为空。
- complete、crash、refusal 在普通模式和 `-O` 模式下也全部通过：
  - `runner_context` 和 `execution_guard` 均未 patch；
  - refusal 的 `receipt_pid` 和 `receipt_born` 与父进程一致；
  - 拒绝时只写控制账 1 行，研究账 0 行。

**4. legacy 路径语义未变**
- 非 local 分支的 argv、`"ab"` 模式、两次 `update_job` 的顺序都与 before 相同。
- 唯一的变化是外层多了一个空的 `ExitStack`。

**5. 失败形状都是 fail-closed**
- 第一段锁里抛出 `BlockingIOError` 时，状态仍是 `RESERVED`，返回 `WAIT_RESOURCE`。
- 第二段锁、`xb`、`Popen` 失败时，状态停在 `STARTING` 且没有 pid；之后 `recover` 记为 `RECONCILE_REQUIRED`，不会重算。

**6. 测试原件**
- check-00 和 check-01 各跑 13 个测试，OK，skipped=1，数量与定义一致。
- `test_missing_result…`（测试 `:93-123`）在 Mac 和 CI 上实际经过新的两段锁结构：
  - 用 `wait=False` 探针证明 preflight 执行时写锁处于持有状态；
  - 断言 `pid` 和 `born` 已落盘。

## 发现（均不阻断本次 SOURCE_ONLY 合入）

**T1（中）`tests/test_r53_local_once.py:231-242`：L1 回归测试本身有缺陷，并且在所有已知环境中都被跳过**
- **缺陷**：`:235` 的 `child="…psutil\nj=…\nif …"` 位于非 raw 的 `"""…"""` 中，`\n` 会被转成真实换行。生成的程序里因此出现未闭合的字符串字面量，`-c` 编译时会抛 `SyntaxError`，子进程返回码为 1，断言失败。同一文件 `:141` 特意用了 `bytes([10])` 来规避这个问题，`:235` 没有这样做。
- **跳过条件**：`:232` 要求 linux、aarch64 和 Python 3.14，但 CI 是 ubuntu-24.04，即 x86_64 加系统 Python 3.12，Mac 也不满足。所以 check-00/01 中的 `skipped=1` 就是这条测试，它从未在任何地方执行过。
- **证据来源**：ARM8 跑的是 `/tmp/source/INERT_RACE_*.py`，不是这条测试。跳过说明写的"covered by ARM harness"，指的并不是本测试正文。
- **反例**：以后有人删除 `local=True` 路径中的锁，CI 仍然是绿的。
- **最小修法**：
  1. 把 `\n` 改为 `\\n`，或者把子进程正文写成文件；
  2. 删除平台跳过条件，只在缺少 psutil 时跳过；
  3. 删除硬编码的 `/home/ftuser/...` 路径（`-I` 下 venv 的 site-packages 仍在路径中）；
  4. 让测试在 CI 上以普通模式和 `-O` 模式实跑。
- 这一项应在依赖 CI 做 L1 回归之前关闭。它和 pending 的 L3（把 harness 入库）可以合并处理。

**N1（低）Node `_inside_worker` 仍接受 `STARTING`，并且不核对自身 pid**
- **现状**：L1 修复之后，"子进程在正常路径上必然读到 `RESEARCHING` 且 `pid==getpid()`"已经成为不变量。子进程仍能读到 `STARTING`，只剩一种情况：父进程在 `loop.py:128-134` 的 `Popen` 与提交之间崩溃或被信号打断。
- **反例**：父进程在 `Popen` 之后、`save_state` 之前被 kill，flock 随之释放。子进程于是读到 `STARTING`，通过 `_need` 和 `runner_context`（非 reservation 模式接受 STARTING），在没有 pid/born 绑定、也没有父进程监督的情况下跑完 FT。与此同时：
  - 若此时有人调用 `local_once`，会把仍在运行的 job 记为 `exit_unknown`（即 F3）；
  - 该子进程即使发出拒绝回执，也会因 pid 失配而被判为 invalid。
- 不会重复执行，也不会入错账，但会产生一份无人监督的 FT。
- **最小修法**：在下一次 Node 增量里，`_inside_worker` 要求 `status=='RESEARCHING'`、`pid==os.getpid()`，并且 `born` 与自测值相等，否则立即退出（与 INERT_RACE_WORKER 的断言一致）。本次 Node 不在审查范围内，故只列为待办。

**N2（低）`loop.py:128-131`：锁内的 `psutil` 只捕获 `NoSuchProcess`**
- **反例**：抛出 `AccessDenied` 时会携带锁冒泡，结果与 N1 相同，即子进程已启动而状态停在 `STARTING`。
- **最小修法**：捕获 `psutil.Error` 并令 `born=None`，仍然提交 `RESEARCHING` 和 `pid`。这样可以 fail-closed 到 pid/born 校验，而不是让子进程处于未绑定状态。

## 本次可能漏检/误报/建议新增检查

- **可能漏检**
  - 没有 CI 原始日志；ubuntu venv 中是否有 psutil 未取证。若缺少 psutil，`test_missing_result` 会可见地失败，不会静默通过。
  - Windows 上 `S.lock` 的 30 秒超时，以及父进程持锁时间（包括 `save_state` 中的 `eligible` 校验）对子进程 `S.jobs` 的影响，没有实测。
  - `S.observe`、`_finish_intent` 是否会在子进程读取前后改写 job 行，只沿用 345 GO 的结论，本次未取到正文。
  - ARM8 的 harness 正文由 Main 提供，tree id 与 sha256 的对应关系依赖 CURRENT_EXACT 中的 bridge 声明，本次无法复算。
- **可能误报**
  - 如果源文件中 `:235` 实际是 `\\n`，而只是渲染时被折叠成 `\n`，T1 中的语法缺陷不成立；但跳过条件导致测试从未执行这一点仍然成立。
  - 如果 Host 保证父进程退出时整个进程组一起被杀，N1 的风险会降低。
- **建议新增检查**
  - 修复 T1 后，在 CI 实跑延迟父进程竞态测试，普通模式和 `-O` 模式都跑。
  - 一条"父进程在 `Popen` 之后、提交之前抛异常"的惰性测试，断言子进程拒绝执行（对应 N1）。
  - 一条 `psutil.AccessDenied` 注入测试（对应 N2）。
  - 第一次真实 FT 之前，在固定 tag 上取得 CI 原始日志，并在 ARM Python 3.14 上重跑四种模式，绑定到最终 commit。

INPUT_SOURCES.json SHA256: 2df0455b4d20f3042b998638b8fa181c12c63747c6ca8cd9a058df427131e70e
Blockers: 0