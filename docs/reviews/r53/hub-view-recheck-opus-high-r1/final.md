# Verdict: **GO**

审查对象是 `6cb9d663d81846388d44416290f13f1418f0ae0e`，与实际 main `1927a677f10bf2dfee17d29032de309b8158e5a5` 对比。档位为 Opus 5.5 / requested high，requested effort 不等于平台已证明的实际档位。本结论只针对源码、操作合同和所附原件，不继承 R4/R6 的任何结论。

本 GO 不代表以下任何一项已经发生：GitHub CI 通过、固定发布或上传读回、Root 采用、F70 RUNNING 或健康、24h 窗口完成、五项交付验收、LIVE 访问、平台分支保护。L1 skip-extra 保持 UNKNOWN。本次不涉及策略包或 L4，同冻结输入的 lookahead/recursive 前置不适用。本地研究的签名、上传和资金开关不在本改动范围内，保持关闭。

## 逐项独立核对（未发现可成立的反例）

### 身份
- `Host.identity()` 只读 IMDS 的三个固定字段。代理为空，重定向被 `NoRedirect` 子类替换，单个响应不超过 256B，三个请求共用 9s SIGALRM 总期限，结束后在 finally 中复原，并核对 hostname。
- 原账 SHA 没有被当作主机身份证明。loopback 慢 header 反例在 Linux 3.11 上实跑通过。

### 秘密
- READ409B 采集器对 secret 类键递归拒绝，没有打开交易密钥文件。
- `native_runtime.json` 原文只含路径、IP、pin 和 preflight，没有凭据。
- 控制器不读取任何密钥。

### 订单、风控、资金
- 本次只替换 parent 的 PYTHONPATH，执行 release_root 62c、bot 的 argv/plan、config 和 preflight 都只读并 pin。
- preflight 已过期（`valid_until` 为 2026-10-27T07:25），`native_isolated_start_attempt` 已存在，所以新 parent 即使看到子进程消失也无法再起第二个 bot。
- 只有原 `serve` 在完整 PASS 后才写 RUNNING。控制器不构造 PASS，也不写状态。

### 视图重验语义
我对照了 Root27 实际 b3f57fec 全文与 184a（b80fc02b），差异只在 `_isolated_new_delta`、`_isolated_summary`、`_isolated_stream_root` 的 `recheck_current` 参数，以及 `_isolated_history_guard` 中 `stage=='view'` 时传入该参数。
- `native_slot` 和 `after_start` 仍拒绝 UNVERIFIED。
- `type(...) is bool` 能挡住 truthy 值。
- 独立实际混合 27 的 guard 测试 11 项、旧链测试 3 项，以及 `test_isolated_view_recheck` 13 项，全部通过。

### incident 分支
READ409B 中 incident 原文的目标是 7ef `dry-2fb8…`，不是 F70。`load_optional` 走 None 分支，不受新 release 目录名影响。

### 状态与恢复
- STAGE、STOP、START、ROLLBACK_* 各 pending 状态都在 fork 之前完成 fsync 和目录 fsync。
- 遇到任何异常都转为 `UNKNOWN_INSPECT_ONLY`，不重发、不 reset、不改 phase、不自动 rollback。
- `STATE.next.json` 残留时仅报告，零动作。
- 真实本地 SIGKILL 夹具证明 `START_PENDING` 状态下无法再次 adopt。

### R6 B1：结构属性读取
- READ407 实际字节显示 show 输出为 `BindReadOnlyPaths=[unprintable]`。typed getter（:69/:298）严格要求 `a(ssbt) 2`，两条元组 src/dst 与冻结 spec 一致，`false`，`16384`，拒绝转义、尾部数据、重复和多余项。
- 标量重复 key 仍然拒绝（`unit()`，约 :292）。
- stderr 非空或返回码非 0 都判 UNKNOWN，查询受外层 6s `bounded` 限制。

### TemporaryFileSystem
- `parse_parent_tmpfs`（:85）只接受原前像 `a(ss) 0\n` 或新启动的 `a(ss) 1 "/root" "ro"\n`。
- 不加 ReadOnlyPaths，不加 mode。我核对的 v239 去重语义与附带审计一致：同路径 TMPFS 合并时保留只读位，只读在第二轮执行，bind 目标先在 rw tmpfs 中创建；ReadOnlyPaths 会因排序优先而顶替 TMPFS。

### 内核读回
`parent_access`（约 :440-475）要求：
- mount namespace 与本进程不同；
- `/root` 必须是 tmpfs，源为 `tmpfs`，root 为 `/`；
- 新 PID 的 per-mount 和 superblock 都为 ro 且都不含 rw；
- 两个 bind 目标及其子挂载 per-mount 为 ro，不要求底层 ext4 superblock 为 ro；
- PID、birth、unit、namespace 前后夹核一致。

### 旧前像 RW 窗口
- 该窗口只在 `old_preimage`（约 :532-554）内开启。开启前依次通过原来源核验、`immutable()==UNVERIFIED`、child 精确成员、完整 unit 1456B/c49e 字节，以及 PID 3210301 / birth 173030584 核验。
- 窗口结束前再核一次 unit 字节，finally 中清除。
- `parent_access` 另行要求 `(pid,born)` 等于窗口值且等于 spec。新 PID、rollback 旧代码、unit 或 source 漂移都无法继承该窗口。

### R6 F2：parent 瞬态子进程
`running()` 约 :339-376 的处理：
- 额外成员必须直接 PPid、birth 稳定且不早于 parent、每组不超过 32；
- 只允许三个固定 argv0，或 cmdline 为空，或与 parent cmdline 逐字节相同；
- 满足条件的只算 YET，永远不作为稳定状态；
- 等待有界：已存在 parent 4s，start 12s；
- CHILD 仍做精确比较，不发第二次 start。

### F3/F4/F5
- READ408 实测 `TimeoutStopUSec=1min 30s`，与 20s 等待上限的后果已写入操作卡。
- mountinfo 实际 6877B，小于 64KiB 上限，cap 保留；systemd-run 的 stderr 一律判 UNKNOWN。
- stage 安装后忙或未知时保持 inspect-only。

### 原件与部署主张
- 固定 pin 与 READ409B 完整原件逐字节一致：config 3523/3aa6、preflight 子树 8dff、incident 5316/efdf、activation 65/74b3、record 3279/f865、两组 manifest/custody、旧 parent 1721/079d、旧 unit 1456/c49e。
- 混合 27 明确声明 `whole_HEAD_claimed=false`，intake 和 retention 保留实际旧执行源，没有被同名 whole-Git 文件替换。
- 首次 READ409 的截断件和 0B 件均未混用。

### 测试与绑定
- 在冻结克隆 6cb9 中执行原 9 项检查全部 exit 0，工作区前后均为 1337 / 4a419191，与 subject `source_tree` 一致。
- Mac Python 3.12 下 normal 和 `-O` 各 81 项：80 通过，1 项 Linux 专用测试 skip。
- Linux 3.11.18 下 normal 和 `-O` 各 81 项全部通过，0 skip。该容器无网络、只读、cap-drop ALL、uid 65534，源码前后不变。
- 两次全新构建得到的 34 成员与 Mac 的 build-receipt 逐字节一致。
- repository-budget 检查 `ok=true`。
- 00e757、22f9 的私有日志和 R5 日志只作为历史保留，未计入本对象。

## 发现（均为非阻断，不构成 GO 的前置条件）

### N1【低】STOP 之后的原账读取用非阻塞锁，并发读账会造成自致断档
- **位置**：`Operation.adopt` 在 stop 之后和 start 之后都调用 `Host.immutable()`，进而调用 `Host.ledger()`（`tools/r53_native_view_recheck.py`:219-247）。R51 的 `lock_state` 使用 `LOCK_EX|LOCK_NB`。
- **反例**：旧 parent 已停止后，Main 的另一个会话或日报恰好执行 `engineering ledger-status`/`ledger-read`，状态检查得到 `Main_status_transaction_busy`，结果进入 `UNKNOWN_INSPECT_ONLY`：旧 parent 已停，新 parent 未启。这仍是 fail-closed（gate 过期、禁新开，bot 继续管理存量），但属于可避免的断档。
- **最小修法**：不改代码，在操作卡中规定 stage→adopt→rollback 期间冻结一切 R51 账读写，包括 Hermes/日报读账。

### N2【低】内核读回未限定 `/root` 下挂载集合与 bind 源身份
- **位置**：`parent_access` 约 :460-473。
- **反例**：如果 `/root/其他路径` 下出现一个额外的 rw 挂载，或者 bind 的 mountinfo root 字段并非 spec 源，现行检查都会放行。只有 systemd 能构造该 namespace，实际概率极低。
- **最小修法（后续强化）**：要求 `/root/` 下的挂载点集合只等于两个目标及其子挂载，并且 bind 行的 `fields[3]` 等于 spec 源路径。

### N3【低】供应商 systemd-run 是否接受 `TemporaryFileSystem=` 尚无前置证据
- **背景**：失败只会在 STOP 之后暴露，即 `systemd-run` 非 0 返回，导致 UNKNOWN 并断档。READ408 中 getter 返回 `a(ss) 0` 且 exit 0，已证明服务端存在该属性。v238 起该属性与客户端解析同时引入，同一个 239-82 包。
- **建议**：采用前只读执行一次 `strings /usr/lib/systemd/libsystemd-shared-239.so | grep -c TemporaryFileSystem`，或查该包的 changelog，原件入档。这不阻断源码 GO。

### N4【低·文档】冻结说明落后于 Main 后续的 Linux 实跑
- **位置**：`docs/RELEASES/r53-native-view-recheck-freeze.json` 中 `current_linux_rebuild: NOT_REPEATED` 与 `new_Linux_exact_subject: NOT_RUN_BY_FIX_AGENT`；`r53-native-view-recheck.md` 的“真实验证范围”段落写有“未重跑实际Linux容器”。
- **性质**：这是低报，不是冒报。
- **修法**：下次修订文档时绑定 CURRENT_R7B_LINUX_RECEIPT（a6e4aad1…）。无代码影响。

### N5【信息】RUNNING 之后 rollback 的语义
如果新 parent 已经自然提升为 RUNNING，再执行 `--rollback-code`，旧 b3f 代码面对 RUNNING 记录会走它原有的正常路径。这正是该代码原先受审采用时的行为，不是新增风险，但此时不再是 fail-closed。建议操作卡写明这一点，避免误读为“回滚即禁开仓”。

### N6【信息】瞬态子进程判定中的两类硬失败
`running()` 中，子进程 PID 被瞬间复用，或 comm 含非 ASCII 字符，会被判为非 YET 的硬失败，进入 UNKNOWN。这只影响可用性，安全上是 fail-closed。

## 分歧保留

- **R6 B1 机制**：R6 称 v239 对每条 bind 输出一行重复 key。我按 READ407 实际字节（`[unprintable]`）和 upstream239 泛型打印器，认定该机制描述为**误报**。但“原解析合同在 Hub 上不成立”这一实质阻断**证实**，本版已用 typed getter 修复。
- **R4 B1 / R6 F2**：均为**证实**，本版已修复。
- **R6 F3/F5**：证实，以操作卡记录后果的方式处置，接受。
- **R6 F4**：原件已补，cap 不扩大，接受。

## 本次可能漏检/误报/建议新增检查

- **可能漏检**：
  - 新 PID 在供应商 239-82 上的实际 namespace 效果（tmpfs 去重后保留哪一项、remount 后 per-mount 是否为 ro）只有源码推导和合成夹具，必须以首次单次启动的 typed getter 和 mountinfo 实读为准，任何不符即停。
  - 新 parent 首轮 serve 的子进程密度未经实测，4s 的瞬态等待是否足够只能在现场验证；超时也是 fail-closed。
  - 旧 parent 脚本文件的 mode/nlink 无原件，若不合规，stage 会在动作前拒绝。
- **可能误报**：N2 的现实概率接近 0；N1 取决于 Main 的操作纪律。
- **建议新增检查**：
  - `parent_access` 增加“`/root` 下挂载集合等于两个 bind 目标”以及 bind 源 root 字段的断言，并配反例测试。
  - 采用前把 N3 的只读核验原件入档。
  - 操作卡增加“adopt/rollback 窗口内冻结 R51 账访问”。
  - GitHub CI 实跑后，把 run 原日志与本 subject 绑定。
  - 首次真实启动后保存新 PID 的 typed getter stdout/stderr 和 mountinfo 原字节，作为后续 rollback 的夹具。

INPUT_SOURCES.json SHA256: e0bb20c687829c2e361ee62b07bf68fde16780ed0dda838dcceb1f34aa43a27a
Blockers: 0