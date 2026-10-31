# Verdict: **GO**

**审查对象**：`7f3a3a32cc7d3c3d28fcf35ef6667145c0e8f6eb`，base 为 `b0c4ba98`。source_tree 共 1447 个文件，sha `6c74f691…`。
- TEST_SOURCE_BINDING 在检查前后各取证一次，tree hash 都与 subject 一致，`git status` 为空。
- check-00 到 check-04 的 sha256 与 TEST_RECEIPT 逐条核对一致。
- ARM 运行绑定的 `source_commit` 就是 7f3a3a3，前后两次的 source sha 相同。

**范围**：只审 SOURCE_ONLY 的 Node/Host 部分。`_inside_worker`、`validate_local_result` 和 `--local-once` 依赖的 Loop 本地 API 在本 commit 中不存在，按声明留给 module3 并补 CI。本 GO 不授权任何真实的注册、FT 运行、采用、签名、上传或 LIVE。

## 核对结论

- **module1 遗留项的处理**
  - **F1 已修**：结果中的 engine 字段只来自调用方实测的 `R.engine_metadata()`，由 `_check_local_result_engine` 校验。测试同时断言 rules 中的 2026.9 仍只是输入来源。
  - **F2 已修**：测试断言 identity digest、`R.ENGINE_IMAGE` 的后缀、`N.LOCAL_EXECUTION_ID` 三者相等。
  - **F4 已修**：OFFICIAL_IMAGE_MAPPING 和 ARCHIVE_PROOF 已内联。manifest `1bb9a6…`、config `2db48e…`、arm64、`ftuser`、`Entrypoint ["freqtrade"]` 与 `LOCAL_ENGINE` 及 `:603-604` 的断言逐项一致。
  - **F3 部分处理**：见 N9。
- **Host41 源集合**：38 个 SOURCE_FILES 加 3 个 LOCAL_EXTRAS 共 41 个。`_local_source_contract` 做的是精确集合比较，同时检查目录中没有多余或缺失的文件、没有 symlink、字节和 mode 与 pin 一致。tar 中模式 0600/0700 与容器内 100644/100755 的映射前后自洽。
- **ingress 范围**
  - 原 95 条的 `.research.lock` 只接受 `b''` 或 `b'0'`，`.last_result.json` 不超过 4096B。
  - 与 ARCHIVE_PROOF 的 95 个锁、380 个 latest 文件计数吻合。
  - 跳过 `records/local-runs`，所以 pointer 和 evidence 不会进入卷。
  - keys/、config/ 不在选择范围内。
  - 硬链接、symlink、读取期间发生变化的文件都会被拒绝。
- **容器边界参数**：`--network none`、`--read-only`、`--cap-drop ALL`、`no-new-privileges`、uid 1000、源卷只读、5 个数据子卷可写、tmpfs 带 noexec。创建后会核对 NetworkMode、ReadonlyRootfs、Privileged、CapDrop、User、Image 以及 Mounts 的精确映射。
- **重放保护**：pointer 用 `open('x')` 创建并 fsync，之后才做任何 Docker 变更。卷已存在或 inspect 结果未知时都 fail-closed。没有重试，也没有 reseed。
- **其他**：新逻辑不依赖 `assert`，所以 `-O` 下行为不变。budget 检查 ok，`git diff --check` 输出为空。

## 发现（均不阻断本次 SOURCE_ONLY 合入；N1 到 N4 须在 module3 或首次真实采用前关闭）

**N1（高）`producer/node_runtime_v1.py:473-477`：Loop API 缺席时，注册路径仍然可达**
- **反例**：在本 commit 上执行 `--start-local-once … --preregister-local`，依次发生：
  1. `:608-614` 播种两个卷。
  2. `:474` 的 `preregister_local` 把 plan 写进权威数据卷。
  3. `:477` 启动的 loop.py 不支持 `--local-once`，argparse 以码 2 退出。
  4. pointer 禁止从同一 root 重跑，`:579` 也声明没有采用已有卷的入口。

  结果是数据卷里留下一个已注册却没有任何 runner 的计划，只能人工对账。
- **最小修法**：在 `:473` 之前于容器内校验 `import loop as L`，要求 `_local_job_binding` 和 `_local_runtime` 都存在，并且 `--local-once` 能被接受，否则 `_need(False,'local_loop_api_absent')`。在 module3 合入前，也可以让 main 直接拒绝 `--start-local-once`。补一条对应测试。

**N2（中）`:597` 先于 `:601-607`：已知失败也会把 root 永久占用**
- **反例**：
  - 镜像没有加载、源文件有变化、`preregister=False` 而 `state.local_development is None` 这几种情况，都要在 pointer 写入后才失败。
  - 最后一种更糟：要等两个卷都播种完、进入容器后才在 `:443` 失败。
  - 每种情况都需要人工删除 pointer，违反 S33 关于"人手动作"的要求。
- **最小修法**：把 image inspect、`_host_snapshot`，以及 Host 端的 `_need(preregister or state.get('local_development') is not None)` 都移到 pointer 之前。pointer 紧挨着第一次 `volume create` 写入，或者给 pointer 加 `PRE_DOCKER` 状态。

**N3（中）`:598-654`：Docker 隔离路径没有被任何测试执行过**
- **现状**：测试最远只走到 `:582`、`:586`、`:597`。`local_fixed_image_identity` 和 `local_actual_container_boundary` 两处断言都是死代码。
- **核对缺口**：边界核对没有覆盖 volume-subpath、`SecurityOpt`、`Tmpfs`、`PidsLimit`、`Entrypoint`/`Cmd`、`Env`。
- **反例**：daemon 忽略 subpath 时，源卷根会被挂到错误位置；某个 inspect 键名写错，也要到真实运行时才会暴露。
- **最小修法**：
  - 用假的 `_host_command` 回放真实 inspect JSON，跑一条完整路径的测试。
  - 增加对 `Mounts[].VolumeOptions.Subpath`、`HostConfig.SecurityOpt`、`Tmpfs`、`PidsLimit`、`Config.Entrypoint`/`Cmd`、`Config.Env` 的精确比较。

**N4（中）`:590`：Host 端没有重新推导 tag 到 commit、manifest 到 Git 的绑定**
- **现状**：`_local_source_contract` 只信任环境变量给出的 manifest sha，`local_installation_plan`（`:98`）是另一个入口，两者没有连起来。
- **反例**：从脏的 staging 生成 manifest，再配上与之一致的环境 pin，可以完整通过。这不满足 S11"固定 tag/commit/原认证取件"的要求。
- **最小修法**：`start_local_once` 增加 repo 参数，校验 `rev-parse refs/tags/<tag>^{commit} == source_commit`，并要求 `local_installation_plan(...)['files']` 与 manifest 的 files 完全相等。

**N5（低到中）`:515-516`、`:537-545`、`:523`/`:560`：只按文件名过滤密钥，且 docstring 与实现不符**
- **反例 1**：`state/producer_ed25519.json` 或 `records/hub_auth.json` 的文件名不命中正则，会进入卷，也会进入 evidence 里的 data.tar。
- **反例 2**：docstring 写着"No … executables"，但 state、records、items 下带执行位的文件会以 0700 进入卷。
- **最小修法**：
  - 增加内容层面的检查，至少拒绝 PEM 头和已知的私钥字段，或者对 state 改用显式白名单。
  - 非源码文件拒绝 `st_mode&0o111`，或者修正 docstring。

**N6（低）`:524-545`：快照不持锁**
- **现状**：只保证单个文件在读取期间稳定，不保证跨文件一致，例如 continuation.json 与 items 之间。
- **最小修法**：以非阻塞方式获取原 writer/research 锁；或者要求 staging 是在锁内生成的，并把那份证明写进 pointer。

**N7（低）`:586-587`、`:628`：runtime 路径没有排除 `:`**
- **反例**：`/Users/x:exec` 会让 `--tmpfs` 的选项解析出错。
- **最小修法**：用 `re.fullmatch(r'/[A-Za-z0-9._/-]+',str(runtime))` 限定。

**N8（低）`:398-410`：`validate_local_result` 不要求 metrics 为 None 的行只能是最后一行**
- **反例**：FAILED 记录里出现 `[None, metrics, …]` 也能通过。
- **最小修法**：要求 `runs[:-1]` 全部有 metrics，且 FAILED 时最后一行为 None。

**N9（低）`.github/workflows/mini-local-n1.yml:14,45`：CI 配置不完整**
- paths 包含 `tests/test_r53_local_once.py`，但没有任何 step 运行它。
- test_r51 只跑 CurrentCoreContracts，R51Frozen* 仍未运行。
- 本地回执里没有 n1 和 readiness。
- 本轮没有 CI 原始日志。
- **最小修法**：补上对应 step 或删掉多余的 path；module3 前提供 CI 原始日志。

**N10（低）`:93`：ccxt 版本无实测佐证**
- `LOCAL_ENGINE` 中的 `ccxt "4.5.90"` 既不在 `engine_metadata` 的校验里，也不在 ACTUAL 证据中。
- **最小修法**：把它纳入实测校验，或者从 profile 中移除。

**N11（低）证据与审查 commit 的绑定**
- ACTUAL_FULL95_ARCHIVE_PROOF 的 `source_head` 是 `a43f125`，不是 7f3a3a3。ACTUAL_QF_READONLY_RESULT 没有绑定任何 commit。
- 两者都是只读、非采用证据，所以不阻断。采用时须在发布 commit 上重新运行。

## 本次可能漏检 / 误报 / 建议新增检查

- **可能漏检**
  - `tests/test_r51_core_layout.py` 的 local 分支（module1 F5）本轮应该已经执行，但正文没有提供，无法复核。好在 41 文件这一点已由 test_r55 独立断言。
  - `docker cp` 写入 read-only 容器的卷、`--add-host` 与 `--network none` 的组合、FrozenPublicCache 能否在只读源卷上正常工作、FT 2026.10 的 ZIP 成员命名，这些都只能由真实运行验证，而且超出本模型的知识截止。
  - `R.runner_context` 返回的 `engine` 是否就是 `engine_metadata()`，只凭接口摘要判断。
- **可能误报**：N2 和 N7 属于运维负担类风险，当前不会造成错误数据。
- **建议新增检查**
  - 用回放的 Docker inspect 跑全路径测试（N3）。
  - Loop API 缺席时注册被拒的测试（N1）。
  - Host 端核对 tag、commit 与 Git blob（N4）。
  - ingress 内容层面的密钥扫描（N5）。

INPUT_SOURCES.json SHA256: f76ed4602877b8e9d7853ab01b3acef164eefa2da3886bacccedcf9313044be2
Blockers: 0