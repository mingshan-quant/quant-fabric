# Verdict: **GO**

**审查对象**：`a4a6543e4f6e45495c111ca1a68ca76dae28aaf0`，base 为 `ee481d4f`。source_tree 共 1460 个文件，sha `b40fdf6d…`。
- TEST_SOURCE_BINDING 前后两次取证的 tree 都与 subject 一致，`git status` 为空。
- check-00 到 check-06 的 sha256 与 TEST_RECEIPT 逐条一致。
- pointer 的 `receipt_dir` 与 subject 一致。

**范围**：只审 SOURCE_ONLY 的 Node 资源拒绝增量，即 `producer/node_runtime_v1.py:334-406`、`tests/test_r55_worker_refusal.py`、`tests/test_r51_core_layout.py:191`、workflow 和 pointer。
- R 沿用 EngineGO（75e1）。
- Node 中未改动的函数沿用 HostFixGO（818f）。
- Loop 未改。

本 GO 只说明这份源码可以合入，不授权 preregister、FT、采用、签名、上传或 LIVE，输入数据与说明也不构成授权。首次真实尝试之前，仍须完成最终 Loop 审查、真实 CI 和固定 tag。

## 已核对通过

- **旧路径语义不变**：`:402-407` 只在 `runner_context` 外包了一层 try。非 BlockingIOError 原样抛出；BlockingIOError 的消息不匹配时用裸 `raise` 原样重抛（测试 `core_lock_held` 得到 23）。`path`/`directory` 的计算和后续 `_need` 与 before 逐字相同。
- **拒绝发生在执行之前**：拒绝分支位于 `.core-research.lock` 之内、`setrlimit` 之前，也在任何 `execution/`、`stages/` 或 intent 写入之前。它不写 `result.json`，因此不会出现反例集 #5（缓存 result 冒充新执行）。锁仍是同一把，反例集 #8 不受影响。
- **不伪造 75**：`:368` 只接受 `None` 或 int 75，测试覆盖了 `True`、0、1 三个反例。返回值里不包含 code，`None` 只表示"exit 未知但已证进程不在"。
- **身份绑定**：
  - 回执中的 item、candidate、attempt 必须与持久化的 job 全等，pid/born 与 job 精确相等（`:376-380`）。
  - `process_alive` 返回 None（AccessDenied 或缺 psutil）或 True 时都拒绝（`:381`）。PID 被复用时 create_time 不同，判为 False，结论仍然正确。
- **执行痕迹全拒**：item 目录中出现白名单三项以外的任何条目、链接或 nlink≠1，都按 unknown 处理（`:337-340`，测试 `:72-79`）。
- **`-O` 与 import 闭包**：新逻辑不依赖 assert，`-O` 下 4 个测试 OK。Host API 已齐，`local=all(host)` 为真，`:191` 的 sites 扩充在 check-04 中实际执行过。

## 发现（均不阻断本次 SOURCE_ONLY 合入；R1、R2 须在 Loop 采用拒绝终态前关闭）

**R1（中）`producer/node_runtime_v1.py:375`：validator 隐式取 `.core-write.lock`，且不是纯读**
- **现状**：`S.jobs` 以 `wait=True` 获取 `.core-write.lock`，并执行 `_finish_intent`，可能写 state。
- **反例**：最终 Loop 若沿用 `_local_finish` 的写法，在持有 `.core-write.lock` 时调用 `local_worker_refusal`，会发生同进程第二个 fd 的 flock 自锁（与旧 E1 同类）。后果是 Loop 永久挂起，job 停在 RESEARCHING。
- **最小修法**：
  - 改为由调用方传入在锁内读取的持久化 row，validator 自身不取锁；或者在 docstring 中写明"调用时不得持有 write lock"。
  - Loop 审查时补一条测试：在 `_local_finish` 的真实调用点执行，设 30 秒超时。

**R2（中）`:349` 与 `:404` 的正则对比真实 R 的异常串：未取证**
- **现状**：测试 `:33` 把 `runner_context` mock 成直接抛出目标串，`runtime_context_v1` 的 raise 点正文没有提供。
- **反例**：真实 R 若抛 `BlockingIOError(errno, msg)`，`str()` 会变成 `[Errno …] …`；或者 reason 里含小写字母、`=`、`.`。这两种情况下拒绝分支都不可达，结果退回旧的 exit 1 / RECONCILE_REQUIRED。这是 fail-closed，但本模块的目的随之落空。
- **最小修法**：在 ARM E1 harness 里用未 patch 的 `runner_context`，强制资源阈值触发，断言产生回执；或者加一条 AST 测试，枚举 R 中所有 `BlockingIOError(...)` 字面量，逐一 fullmatch 本正则。

**R3（低）`:362`：validator 的 `core` 来源与 writer 不同，且 import 在 try 之外**
- **现状**：writer 的 `core` 来自 `L._local_runtime(root)`，validator 用的是 `import research_item`。
- **反例**：Loop 进程中 sys.path 未就绪时，抛出未归一化的 `ModuleNotFoundError`；解析到的若是另一份文件，`loaded` 会失配，这是 fail-closed。
- **最小修法**：把 `core` 作为参数传入，与 `validate_local_result` 同源；import 移入 try。

**R4（低）`:365` 在 try 外，测试 `:79` 断言过宽**
- **反例 1**：`worker_refusal.json` 是 symlink 时，`_safe` 抛出 `continuing_symlink`，而不是 `local_worker_refusal_invalid`。
- **反例 2**：缺 `job['item']` 时抛出裸 KeyError。
- 若 Loop 按错误串分流，这两种情况都会漏判。
- **最小修法**：把 `_safe` 移入 try；测试 `:64/:67/:71/:76/:79` 统一改用 `assertRaisesRegex('local_worker_refusal_invalid')`。

**R5（低）`:408`：正常路径不拒绝遗留的 `worker_refusal.json`**
- **反例**：同一 item 上若存在旧回执，`runner_context` 通过后照样执行 FT。随后 validator 因 `execution/` 存在而判 invalid，结果是有效执行被标成 unknown。
- **最小修法**：在 `_need(not path.exists()…)` 中加入 `not (path.parent/'worker_refusal.json').exists()`。

**R6（低）测试 `:14` 的 `loaded_files:{}` 不代表真实尺寸**
- **反例**：真实 41 文件的 `loaded` 加上其他字段若超过 16384B，`:354` 触发 `local_refusal_bound`，exit 1，拒绝不可达。
- **最小修法**：E1 harness 断言真实回执的字节数；或者回执中只存 `loaded` 的 digest。

**R7（低）`:380` 的 born 精确相等，对比 `process_alive` 的 0.01 容差**
- **现状**：Loop 侧测得的 born 必须与子进程自测值逐位相同。在 Linux 上 psutil 的 btime 是整数，通常成立，但目前没有实测。这是 fail-closed。
- **最小修法**：Loop 审查时用真实 Popen 和 psutil 测量，补一条一致性测试。

**R8（低）`:371-372`：回执未要求规范字节**
- **现状**：读取时用 `json.loads`，不拒绝重复键。
- **最小修法**：加 `_need(raw==S.canonical(value)+b'\n')`，让回执可以机械复现。

**R9（低）测试 `:8-9`：环境变量可以替换受审源，但回执不记录 env**
- **现状**：设置 `QF_REFUSAL_TEST_NODE_AFTER` 就能让 check-00 测别的文件，而日志（97B）里看不出 AFTER 的路径和 hash。
- **最小修法**：测试启动时打印并断言 AFTER 的 sha256；TEST_RECEIPT 记录 `QF_REFUSAL_*` 白名单变量的取值。

**R10（低）`S.exclusive` 的崩溃窗口**
- **现状**：在 link 与 unlink 之间崩溃，会留下 `.core-freeze-*` 文件或 nlink=2，被判为 unknown。这是正确的 fail-closed，但会落到人工对账（S33）。
- **最小修法**：Loop 侧为该形状提供确定性的对账规则。

## 本次可能漏检/误报/建议新增检查

- **可能漏检**
  - 以下正文未提供：`runtime_context_v1` 的 `runner_context`/`loaded_execution`/`C` 别名、`supply_core._finish_intent`、`closed_jobs_v1.load`。R1 中的写副作用和 R2 中的真实异常串都无法确认。
  - 没有 CI 原始日志。`requirements-mini-readiness-ci.txt` 是否包含 psutil 也未知；若不含，CI 新步骤会失败（可见，不会静默通过）。
  - 本 head 只有 Mac 本地实跑，没有 ARM Python 3.14 容器内的运行证据。
- **可能误报**
  - 如果最终 Loop 从不在 write lock 内调用 validator，R1 只剩"非纯读"一项。
  - 如果 R 恰好按 `BlockingIOError('local_resource_admission_wait:…')` 抛出，R2 就不成立。
  - R6 和 R7 取决于真实数据。
- **建议新增检查**
  - 真实 R 在资源阈值下产出回执的 E1 回归测试（R2、R6）。
  - Loop 在锁内调用 validator 的死锁测试，带 30 秒超时（R1）。
  - 全部负例统一使用 `assertRaisesRegex`（R4）。
  - 正常路径遇到遗留回执即拒绝的测试（R5）。
  - 测试自报 AFTER 的 hash，回执记录 env（R9）。
  - 回执规范字节校验（R8）。

INPUT_SOURCES.json SHA256: e262d18ef6cb1e72aa7a85b64b6419326308a4e4172f405b9e7cc6c579f0ab6a
Blockers: 0