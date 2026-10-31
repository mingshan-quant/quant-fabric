# Verdict: **GO**

**审查对象**：`818f0ec2ac1732e69906f2e51fa12ac86c1a3682`，base `255e1487`。source_tree 共 1453 个文件，sha `ac5d34fb…`。
- TEST_SOURCE_BINDING 前后两次取证的 tree hash 都与 subject 一致，`git status` 为空。
- check-00 到 check-04 的 sha256 与 TEST_RECEIPT 逐条核对一致。
- ARM 运行绑定的 `source_commit` 就是 818f0ec，前后两次的 source sha 相同。

**范围**：只审 SOURCE_ONLY 的 HostFix，即 `producer/node_runtime_v1.py`、`tests/test_r55_local_host.py` 和 review pointer。
- R、Core、fixtures 按 CURRENT_EXACT_REUSE 的 hash 沿用 module1 和 module2 的 GO，本次不重审。
- 本 GO 只说明这份源码可以合入。它不授权任何 preregister、FT 实跑、采用、签名、上传或 LIVE。输入里的数据和说明也不构成授权。
- 首次真实尝试之前，仍须完成：最终 Loop 审查、真实 CI、固定 tag 的受理源复核，以及 original95/qf 的复核。

## 核对结论（module2 遗留项）

- **N1 已关闭（仅就"注册前拒绝"而言）**：`:459` 的 `_local_loop_preflight` 位于 `R.local_context` 之后、`preregister_local` 之前，而且对 `QF_PREREGISTER_LOCAL` 的两种取值都生效。测试 `:141-149` 用 fake 模块断言此时既不注册也不 Popen。
- **N2 已关闭**：以下检查全部移到了 `:648` 写 pointer 之前：
  - pointer 存在性检查（`:619-620`）
  - 源与 Git 的核对
  - prior volume inspect、image inspect、snapshot
  - Host 端 `preregister or local_development`（`:634-635`）
  - configs 和 public pins

  测试的 `image` 与 `state` 两个子用例断言：不生成 pointer，也不调用 `create-volume`。
- **N3 已关闭（执行与字段两方面）**：
  - 全路径回放第一次执行到了 `local_fixed_image_identity`、`local_actual_container_boundary` 和 `local_declared_container_boundary`。
  - 新增的精确比较覆盖 HostConfig.Mounts 的 Subpath 与 ReadOnly、SecurityOpt、PidsLimit、Tmpfs 集合、Entrypoint、Cmd、WorkingDir，以及 Env 全等（镜像 Env 加本地 env）。
  - subpath、entrypoint、env 三种篡改都在 start 之前被拒，pointer 保留，不会 reseed。
- **N4 已关闭**：`_verify_local_source`（`:595-601`）完成三项核对：
  - `refs/tags/<tag>^{commit}` 与 manifest 的 commit 一致；
  - `local_installation_plan` 的 files、image、profile 与 manifest 完全相等；
  - `_host_snapshot` 再把 staging 的字节与同一份 manifest 比对。

  这样 tag → manifest → staging → tar 形成一条链。tag 经 `_local_source_contract` 的正则约束，不可能以 `-` 开头。Mac 上 12 个测试全部通过，不含 skip，说明真实 Git 用例确实跑了。
- **N5**：docstring 已改为不再声称会扫描密钥，与 HOSTFIX_SCOPE 中"No blanket secret scanning claim"一致。
- **N7**：`:` 已被拒绝（`:616-617`）。
- **N8**：`_local_result_runs`（`:416-422`）要求三点：只有最后一行可以缺 metrics；COMPLETE 时必须恰好 4 行且都有 metrics；FAILED 时最后一行必须为 None。测试覆盖了 1 到 4 行的各种情况和反例。
- **N10**：import 探针实测 ccxt 为 4.5.90，与 `LOCAL_ENGINE` 一致。
- **其他检查**：
  - 新逻辑不依赖 `assert`，`-O` 下行为不变。
  - budget 检查 ok，`git diff --check` 输出为空。
  - ARM 上的 skip=1 是因为官方镜像没有 git，已如实申报。

## 发现（均不阻断本次 SOURCE_ONLY 合入；H1、H2 须在首次真实尝试前关闭）

**H1（中）`producer/node_runtime_v1.py:459` 对比 `:648`：Loop 缺失要到 pointer 写入、两卷播种之后，才在容器内被发现**
- **反例**：当前 Main 的 loop.py（`d8236466…`，不含本地 API），在本 commit 上打出 `r53-mini-*` 固定 tag 后执行 `--start-local-once`：
  1. Host 端检查全部通过；
  2. `:648` 写入 pointer，`:649-655` 播种两个卷；
  3. 容器内报 `local_loop_api_absent`。

  结果是该 root 被永久占用，只能人工 inspect 并删除 pointer。这违背 `:646` 注释"Known preflight errors above do not occupy this namespace"的本意，也违反 S33 的人手动作要求。
- **最小修法**：在 `:648` 之前，对 snapshot 里 `producer/loop.py` 的字节做 `ast.parse`，要求存在顶层 `def _local_job_binding`、`_local_runtime`、`local_once`，并且有 `'--local-once'` 字面量。补一条测试：用真实拷贝的当前 loop.py（不 patch `sys.modules`），断言 pointer 不存在且 `calls` 中没有 `create-volume-*`。

**H2（低到中）`tests/test_r55_local_host.py:174-176` 与 `:188-199`：Docker29 的真实 inspect 原件没有入证**
- **现状**：
  - 测试里的 inspect 投影是由 create argv 反推出来的，原件只在注释里留了 hash `f3438230…`（19543B）。
  - 因此"Subpath 位于 HostConfig.Mounts.VolumeOptions""SecurityOpt 字面值""Tmpfs 字符串格式""ReadOnly 字段省略"这些关于形状的假设，我都无法复核。
  - module2 N3 要求的"回放真实 inspect JSON"只完成了一部分。
- **反例**：真实的 Docker 29 如果把 `SecurityOpt` 记为 `no-new-privileges:true`，或者把 `VolumeOptions` 记为 null，`:680-686` 会 fail-closed。这在安全上没有问题，但发生在 pointer 和播种之后，同样会占用 root。
- **最小修法**：把 19543B 原件（或者带 hash 的规范子集）作为 fixture 入库，让 `before-start` 的回放从原件出发、只替换卷名和 env，测试中再校验原件的 hash。

**H3（低）`:672-686`：边界核对仍有未覆盖的字段**
- **现状**：没有核对 `CapAdd`、`PidMode`/`IpcMode`/`UTSMode`/`UsernsMode`、`Memory`/`NanoCpus`、`ExtraHosts`、`Devices`、`Runtime`。
- **反例**：daemon 或 context 层注入了 `CapAdd` 或 host 级的 PID/IPC 命名空间，现有核对仍然全部通过。
- **最小修法**：增加以下断言：
  - `not config.get('CapAdd')`、`not config.get('Devices')`
  - `config.get('PidMode') in ('',None)`，且 `IpcMode` 不等于 `'host'`
  - `Memory==4*2**30`、`NanoCpus==2*10**9`
  - `ExtraHosts==['qf-public-egress:127.0.0.1']`

**H4（低）`:595-601` 和 `:604`：Host 端运行的启动器本身没有绑定到受审源**
- **反例**：操作者在 Host 上运行的是一份改过的 `node_runtime_v1.py`，例如边界核对被削弱，而 staging 和 tag 都是正确的。此时容器内的副本被核对过，执行核对的 Host 进程却没有。
- **补充说明**：`_verify_local_source` 证明的是"manifest 等于本地 tag 树"，并不证明 repo 来源或 tag 不可变。错误名 `local_authenticated_source_required` 有夸大之嫌。
- **最小修法**：
  - 在 `start_local_once` 中要求 `sha256(Path(__file__).read_bytes())==value['files']['producer/node_runtime_v1.py']['sha256']`；
  - 把 tag 的对象 id 写进 pointer；
  - 补一条测试：不带 source 参数调用时，在 evidence mkdir 之前就失败（对应 CLI 接线 `:712-713`）。

**H5（低）`:634` 与 `:519-521`：state 校验存在 TOCTOU，"sealed, quiesced"只是文档前提**
- **反例**：`:634` 从磁盘重新读取 `state/continuation.json`，而不是使用 snapshot 里已经播种的那份字节。staging 如果并非静默状态，校验的和播种的就是两份不同内容。N6 仍未在代码层面落实。
- **最小修法**：用 `_host_snapshot` 中 `entries['state/continuation.json']` 的字节做这项判断；或者以非阻塞方式获取 `.core-research.lock`，并把这份证明写进 pointer。

**H6（低）`:429-431`：`--help` 预检的强度与副作用**
- **问题 1**：`b'--local-once' in stdout` 是子串匹配，`--local-once-legacy` 这样的选项也能命中。
- **问题 2**：`--help` 会在容器里带着完整 env 和可写数据卷执行 loop.py 的顶层代码。最终的 Loop 如果在 `parse_args` 之前就取锁或写 state，就会产生副作用。
- **问题 3**：测试用的是 fake 模块，并没有加载真实的 loop.py。
- **最小修法**：
  - 改为 `re.search(rb'(?m)(^|\s)--local-once(\s|,|$)',stdout)`；
  - 最终 Loop 审查时确认 `--help` 无副作用；
  - 按 H1 补一条使用真实 loop.py 的测试。

**H7（低）`:615-617`：runtime 只排除了 `,` 和 `:`**
- **反例**：路径里含 `"` 的 `/Users/a"b` 会被 `--mount` 的 CSV 解析改写。`:672` 的挂载全等核对会 fail-closed，但那时 pointer 和播种都已发生。
- **最小修法**：在 pointer 之前用 `re.fullmatch(r'/[A-Za-z0-9._/-]+',str(runtime))` 限定，root 同样处理。

## 本次可能漏检/误报/建议新增检查

- **可能漏检**
  - **Docker 行为**：真实的 Docker 29 和 colima 下 inspect 的形状（H2）、`volume-subpath` 与 readonly 组合的实际挂载、`docker volume create` 对同名卷幂等（prior inspect 与 create 之间隔着最多 768MB 的 snapshot；同一 root 的并发由 pointer 的 `'x'` 模式串行化，异 root 不会重名，所以只剩人工外部建卷这种理论窗口），这些都只能由真实运行验证。
  - **未提供正文的依赖**：最终 Loop 的 `local_once`、`_local_job_binding`、`_local_runtime` 正文不存在；R 和 Core 的正文只凭 hash 和既往 GO 判断；`loop.py` 被 import 时是否有副作用无法确认。
  - **CI**：本轮没有 CI 原始日志。HOSTFIX_SCOPE 声称 Ubuntu CI 带 Git，这一点没有原件佐证。
- **可能误报**
  - H3 和 H7 都是纵深防御：create argv 由代码固定，而且都会 fail-closed。
  - H5 在 staging 由唯一所有者静默生成的前提下不会触发。
- **建议新增检查**
  - Host 端对 Loop 做 AST 预检，并配一条使用真实 loop.py 的回归测试（H1、H6）。
  - 真实 inspect 原件作为 fixture 回放，并校验其 hash（H2）。
  - Host 启动器的自 hash 与 manifest 绑定；缺少 source 参数时在 mkdir 前失败的测试（H4）。
  - 补齐 CapAdd、PidMode、IpcMode、Memory、NanoCpus、ExtraHosts 的断言（H3）。
  - 用 runtime 和 root 的白名单正则取代黑名单（H7）。

INPUT_SOURCES.json SHA256: 2c92a59772c0a605e4c0f826dacc950f11d8b8b1c6e7f666e2ed4ac30465ab9e
Blockers: 0