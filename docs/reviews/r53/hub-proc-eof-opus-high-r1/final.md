# Verdict: **GO**

## 审查范围与复用

- **审查对象**：commit `023f5867461b2bb2d0eea6e512a1fa322461970a`，相对 base `609f8d49…` 共 7 个差额文件。本次只做数据审读，未调用工具，未写入，未连 SSH，未读 Drive。
- **复用 R7（逐字节未变）**：依据 reuse.json，以下三件的 blob/SHA 与 R7 原件逐字相同，R7 结论直接复用，本次不重审：
  - `tools/r53_native_view_recheck_build.py`（1a1cab4d）
  - `tools/r51_main_cas.py`（21cd147d / 18b62399）
  - `tests/test_r53_native_view_recheck.py`（d3eee0e8）
- **新差额已逐项审**：
  - controller 的 `proc_raw` 循环
  - `SPEC_SHA256`/`STAGE` 两处 pin
  - SPEC 的 `stage` 字段
  - BUILD_RECEIPT
  - workflow 的路径过滤和新增 normal/`-O` 调用
  - 新测试 12 项
  - md 的 tar 交付段与状态段
  - review pointer
- **接口核同结论**：
  - SPEC 实际字节 13213/`0d80a306…`，与 controller 中 `SPEC_SHA256` 以及 BUILD_RECEIPT 的 `SPEC.json` 三者一致。
  - controller 40928/`b3337a…` 与 BUILD_RECEIPT 的 `controller.py` 一致。
  - `STAGE` 常量与 `spec['stage']` 一致，`main` 中有核验。
  - `DELIVERY_SHA256 280c80…` 未变，PARENT、payload27 均未变。
  - Mac 与 Linux 两次 fresh build 结果相同，receipt `85cb135b…` 一致。
- **根因与修复核对**：
  - Root 实测单次 `dd` 只读到 3940B（`07b504…`），其中 `/root` 行数为 0；完整 `cat` 为 6877B（`2feb5621…`），`/root` 行位于偏移 6103。旧 `proc_raw` 只做一次 `read`，`parent_access` 因此看不到 `/root` 行而触发 `parent_home_mount_CHANGED`。根因成立。
  - 新循环读到正长度请求返回 0 为止。超过 cap 一个字节即拒绝。期间出错或中断时不返回部分前缀，也不重试。另设 1 秒预算，读前、读后各检查一次，不忙等。
  - `test_original_access_accepts_full_matched_bytes_after_short_read` 用 Root 核同的 6877B 原件，在 3940 分片下走通 legacy 窗口。这直接证明 stage1 的断点已被消除。
- **顺带修复了一个 R7 潜在 fail-open**：`cgroup.procs`、`environ`、cgroup 标量和 `status` 原来同样是单次读，尾部成员或额外环境变量可能被截掉。三项新测试（`cgroup_tail`、`scalar_caps`、`extra_environment`）对应覆盖。
- **测试原证**：
  - Mac 在 commit 路径上：81 项与 12 项，normal 和 `-O` 均 rc0，各 skip 1（真实 Linux procfs 测试）。
  - Linux 3.11.18，uid 65534，无网络：81 项与 12 项，normal 和 `-O` 均 OK，0 skip，且打印了 `ACTUAL_LINUX_PROCFS`。
  - 12 项计数与测试文件实际方法数一致。

## 阻断项

无。

## 非阻断发现

**F1（中）`tools/r53_native_view_recheck.py:378`：已被回收的瞬态子进程触发 ESRCH，不会被归为可等待状态**

- **反例**：
  1. 父进程派生的 `systemctl`/`iptables` 子进程在 `running()` 中第一次 `read` 成功后，被父进程 `wait()` 回收。
  2. 新循环会对 `/proc/<child>/cmdline` 发第二次 EOF 读取。内核 `proc_pid_cmdline_read` 在 `get_proc_task` 为空时返回 `-ESRCH`，Python 抛出 `ProcessLookupError`。
  3. `except FileNotFoundError` 接不住这个异常，`wait_parent`/`start_once` 只接 `Unknown`，于是异常向上逃逸。
  4. 后果分两种：在 stage 阶段，失败发生在 STAGE_PENDING 之前，是 fail-closed，但要重新取证；在 adopt 的 START_PENDING 之后，会落为 `UNKNOWN_INSPECT_ONLY`，此时新 parent 可能其实健康，却必须走另行受审的处置流程。
- **定性**：旧代码在 open 与单次 read 之间就有同样的窗口，EOF 循环把窗口略微拉长了。结果仍是 fail-closed，没有放宽任何安全边界，所以不阻断。
- **最小修法**：
  - 改为 `except (FileNotFoundError, ProcessLookupError):`，语义不变：仍然先复核 parent 的 birth，再抛 `parent_transient_children_YET`。
  - 补一个测试：对子进程 cmdline 的第二次读注入 `ProcessLookupError`，断言抛出的是 `Unknown('parent_transient_children_YET')`。

**F2（低）`tools/r53_native_view_recheck.py:471-474`：完整 mountinfo 首次在 Root 真正被解析；多次读取不是原子快照，重复挂载点会被静默覆盖**

- **反例**：
  - 同一挂载点存在叠挂时，`mounts[fields[4]]` 以后出现的行为准。
  - 分页读取期间若发生 remount 或新挂载，可能拼出不一致的视图。
  - 现有的 namespace/birth 前后夹取，只能证明身份没变，不能证明表内容没变。
- **定性**：这是 R7 已审过的逻辑，此前因为截断从未在 Root 上真正走到。不阻断。
- **最小修法**（二选一或都做）：
  - 遇到重复 `fields[4]` 直接 `need(False, 'parent_mount_duplicate')`；
  - 在夹取窗口内连续读两次 mountinfo，要求逐字节相等。

**F3（低）`docs/RELEASES/r53-native-view-recheck.md:19`：tar 成员数口径与包 SHA 未在 Git 固定**

- **反例**：
  - md 写的是"35 个普通文件"，BUILD_RECEIPT 列的是 34 个成员。推测第 35 个是 BUILD_RECEIPT 自身，但文中没有写明。
  - "本次固定包整 SHA"在任何已提交文件中都找不到。
- controller 自身会核 SPEC、DELIVERY 和 payload 的 pin，所以篡改无法静默生效。但 `controller.py`、`operation.lock`、BUILD_RECEIPT 三件只靠 Main 交付回证。
- **最小修法**：在 md 中写明 35 = 34 + `BUILD_RECEIPT.json`；采用前把包整 SHA 和成员清单记入交付回执，再执行 extract。

**F4（低）旧 R7 stage 目录仍保留可执行的旧 controller，两个目录的 `operation.lock` 互不排他**

- **反例**：误执行 `/root/qf-r53-native-view-recheck-b80fc02b/controller.py`，旧单次读必然在 preimage 阶段失败，且发生在任何写入之前；即使失败点后移，两者也会抢同一个 create-only 的 `new_release`。
- **定性**：当前结果是确定性的 fail-closed，不阻断。
- **最小修法**（任选其一）：
  - 新 `stage()` 先只读确认旧 stage 不存在 `STATE.json`；
  - 由 Main 把旧 controller 只读保全并改成非执行名，保留原件 SHA。

**F5（信息）`tests/test_r53_proc_eof.py`**

- `closed()` 依靠 fd 号的 `EBADF` 判断，fd 号复用可能造成假失败，但不会造成假通过。
- `CLOSE` 已导入但未使用。
- 不影响结论。

## 证据缺口（不阻断本审，但阻断发布）

- 本 commit 的 GitHub CI 原始日志尚未提供。按 S11 规定，发布或采用前必须取得 CI 原证；本 GO 不替代 CI。
- Linux 那次测试运行时，`/work/packet/source` 中测试文件与本 commit 的逐件绑定，依赖 Main 的"58 成员已核"陈述，本载荷里没有原始成员清单。本次以 Mac 在 commit 路径上的 N/O 结果，加上 Linux build receipt 相等作为主证据。
- 新 parent 的 `TemporaryFileSystem=/root:ro` 在供应商 systemd 239 上的实际加载效果仍未实证。这是 R7 已知的待验项，代码在不符时会 fail-closed，按 md 规定须在采用后用 Root 原证另行验证。本 GO 不证明 Hub 健康、对账 PASS 或 `new_entries_allowed`。

## 本次可能漏检／误报／建议新增检查

- **可能漏检**：
  - 未逐行复核内核 5.10 下 seq_file 和 kernfs 对第二次读取的全部返回值。F1 只覆盖了 cmdline 的 ESRCH；`/proc/<pid>/stat` 在 open 与首读之间进程被回收的情形属于原有窗口，未单独展开。
  - 未见到 tar 实际成员清单，无法核对 35 件的具体构成。
- **可能误报**：
  - F1 的触发概率取决于 supervisor 派生子进程的频率，可能极低。
  - F3 的第 35 件很可能就是 BUILD_RECEIPT，只是文字口径问题。
- **建议新增检查**：
  1. 对 `ProcessLookupError` 和 `ENODEV` 分别做注入测试，覆盖 `running()` 子进程循环与 `stopped_slot_empty`。
  2. mountinfo 重复挂载点的负例测试，以及"连续两次读取须相等"的测试。
  3. 在 CI 中增加一项：`SPEC_SHA256`、`STAGE`、`spec['stage']` 与 BUILD_RECEIPT 中 `SPEC.json`、`controller.py` 的四方 pin 一致性断言（若复用的 81 项中已有，可在回执中注明覆盖位置）。
  4. 交付回执固定 tar 整 SHA 和成员清单，由 CI 或采用流程校验。
  5. 把旧 stage 残留 controller 的处置（保全并改名，或新 stage 检查旧 STATE）列为采用前检查项。

INPUT_SOURCES.json SHA256: c16c6b1d7dc4eeb2c97545202d35edf2f18c0ce646a29be49dc2c148810ae658
Blockers: 0