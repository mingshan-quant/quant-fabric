# Verdict: **GO**

**范围**：只读审查 commit `612c8f05ddc62fb0a65a8dda7ae2207e2e3772c9`，结论为 SOURCE_ONLY 时点源码 GO。

本 GO 不代表以下任何一项：发布、采用、安装、签包、上传或 LIVE。新增的 CI step 还没有真实运行记录，发布前必须先取得真实 CI 原始日志。Owner 原件、旧 R2 原件和未变依赖的完整 P 按原样保留。Core 只按有效源 GO（`2b0997b5…`）及字节复用认定，本轮没有重审 Core 正文。

## 一、R3 N1–N5 闭合核对

| R3 | 当前位置 | 修法 | after 证据 | before 证据 | 判定 |
|---|---|---|---|---|---|
| N1 伪可调用对象 / 默认参数 | `producer/runtime_context_v1.py:588-608` | 增加四项检查：`type(value) is types.FunctionType`；用 `literal_default` 取源码 literal，再用 `same()` 核 `__defaults__`/`__kwdefaults__`，非 literal 即拒；顶层函数 closure 必须为 None；S.lock 的 wrapper 和 `__wrapped__` 都要求 FunctionType，且单 cell 必须为 `is` 关系 | callables 子进程 6 条 REJECTED：Fake guard、Fake lock、两处 kwdefaults、atomic_bytes defaults、_job_store | `ACCEPTED_FAKE_GUARD/FAKE_LOCK/KWDEFAULT×2` | 已闭合 |
| N2 类对象 / 基类 / 额外成员 | `:571-587` | 增加五项检查：`type(value) is type`；`__module__`/`__qualname__` 一致；`__bases__` 逐个 `is` 相同；成员一律从 `vars()` 取；按 dunder 白名单比对成员集合 | classes 子进程 3 条 REJECTED：子类 `__new__`、`__bases__` 替换、注入 `__getattribute__` | `ACCEPTED_SUBCLASS_NEW/CHANGED_BASES` | 已闭合 |
| N3 -O 下 assert 被剥除 | 测试中 pyc probe | 改为 `if … raise AssertionError` | 四组（Mac/ARM × O0/O1）均有 `ACTUAL_STALE_PYC_LOADED` 与 `REJECTED local_loaded_module_path_or_bytes` | — | 已闭合 |
| N4 先执行未核的 `_job_store` | `:610-613` | 先完成 supply_core 的 check_body，再调用 `_job_store()` | `UNCHECKED_JOB_STORE_NOT_CALLED` | `UNCHECKED_JOB_STORE_CALLED_BEFORE_CHECK` | 已闭合 |
| N5 非 dict 抛 AttributeError | `producer/public_market_proxy_v1.py:74,79` | 在 `document()` 之后加 `type(...) is dict` 检查 | `test_cache_nonobject_frozen_or_ledger_fails_with_value_error` 覆盖 5 类值 | — | 已闭合 |

**证据绑定**：
- 子进程 `loaded_files` 中 runtime_context 的 SHA 为 `87f7529e…`，public_market_proxy 为 `007c8ccb…`，与本次 after 字节一致。
- Mac 的 git_tree `26c42bc1…/1428` 与 source_tree 一致。
- ARM 的 source_commit 与 reviewed_commit 一致。
- readiness 共 21 个测试，与源码中的方法数一致；N1 共 19 个测试；四组运行的 rc 均为 0，stderr 均为空。

## 二、发现（均非阻断）

### F1［低］runner_context 未闭合 job 与持久行的键集合
- **位置**：`producer/runtime_context_v1.py:约692-707`。
- **现状**：只比较 `expected ∪ {item,attempt_id,status}`，另外只禁止 4 个旧分支键。
- **反例**：调用方 job 和持久行同时带上未列出的路由或签传键，例如 `"route":"hub"` 或 `"sign":true`，readiness 仍然通过。B2 接线后，原 runner 若读取这些键，就会绕过"冻结 fields"的含义。
- **最小修法**：
  - 要求 `set(job) == set(persisted)`。
  - 要求 `set(persisted) ⊆ set(expected) | {"item","attempt_id","status"} | 已审生命周期白名单`。
  - 若决定留给 B2 处理，就在 docs 中明写"键集合未闭合，待 B2"。

### F2［低］check_body 只遍历直接子节点，复合语句内的定义被静默跳过
- **位置**：`:543-608`。
- **现状**：`for node in nodes` 只处理顶层的 Assign/Def/Class。`if`/`try`/`with` 内的 def、class 和赋值既不核对也不报错。
- **反例**：若某个 Core 模块在 `try:` 中定义平台回退函数（例如 fcntl 回退），进程内替换该函数后 proof 仍会给出。docs 只声明了"不覆盖非 literal/导入绑定"，没有披露这一类缺口。
- **影响面**：本次可见的 runtime_context 与 P 中，复合语句只有 `if __name__=="__main__"`，所以目前只是潜在缺口。
- **最小修法**：采用 fail-closed 规则。顶层或类体中，任何含 FunctionDef/ClassDef/Assign 的复合语句，若不在白名单（`__main__` 块、FIELDS 循环）内即拒绝；或者在 docs 中补充这条限制。

### F3［低］若干失败关闭路径抛出的不是 ValueError
- **位置**：
  - `:502-503`：`next(...)` 找不到时抛 StopIteration。
  - `:587`：`code[node.name]` 抛 KeyError。
  - `:697-699`：`str.isdigit()` 接受 `'²'` 一类字符，随后 `int()` 抛 ValueError，但原因码不对。
  - `public_market_proxy_v1.py:41`：inode 比较没有带 `st_dev`，与 `read_once` 的口径不一致。
- **影响**：结果仍是失败关闭，但不符合"明确原因码"的合同，调用方可能把它当作崩溃处理。
- **最小修法**：
  - `next(..., None)` 后改抛 ValueError。
  - `code.get(...)` 为 None 时抛 ValueError。
  - item 改用 `re.fullmatch(r"[0-9]+")` 校验。
  - P 的 inode 比较补上 `st_dev`。

## 三、本次可能漏检 / 误报 / 建议新增检查

**漏检**
- 新增的 CI step 没有真实运行日志。以下各项均未验证：ubuntu-24.04 上 `python3 -m venv` 是否可用；psutil wheel 的 URL 与 hash；在 `-I` 和 venv 下 contextlib 的 code 是否相等。
- workflow 的 `paths` 中没有 `runner/**`（取决于 research_item 的实际源位置），也没有 A.setUp 依赖的夹具源。我无法确认这些依赖改动时是否会触发 CI。
- ARM 父进程以 `/usr/local/bin/python -B` 运行，没有 `-I`，与 CI 的 argv 不同。
- Core 映射文件 `UNCHANGED_CALLEE_BODIES_…R3.json` 只有 SHA 引用，没有提供正文，我按指令未逐字复核。
- receipt_dir 沿用 `…-r3`。请确认不会覆盖 ORIGINAL_R3_NO_GO 原件，且回执检查器拒绝覆写。
- 以下属于已声明的边界，不计为发现：
  - stdlib 与第三方模块被篡改，例如 `contextlib._GeneratorContextManager` 或 psutil。
  - 非 literal 绑定，例如 `H.HEX`。
  - reservation_only 时"调用方持锁"不在代码中强制。
  - guardrails 的二次读取、可变 literal 在核验后的活性、分配高水位、双名 store。
  - 以上都须由 B2 和 Host 闭合。

**误报风险**
- F1 和 F2 依赖 B2 接线方式和看不到的 Core 正文。若 Core 中没有复合语句定义，F2 降为纯文档项。

**建议新增检查**
- 在 ARM 上用真实 `loaded_execution` 和 `engine_metadata` 端到端跑一次 `runner_context`，只 patch guard。当前所有 runner_context 测试都 mock 了 loaded_execution。
- 增加负例：job 与持久行同时带额外键时必须拒绝（对应 F1）。
- 增加 AST 门：顶层或类级复合语句中出现定义时必须拒绝（对应 F2）。
- 合并前必须取得新 CI step 的真实原始日志，O0 与 O1 两组都要。

INPUT_SOURCES.json SHA256: 9e50987136207dd3e6f7dc8a8fea0c9828962876d7f0e33c7c24af576bf893b2
Blockers: 0