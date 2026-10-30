# Verdict: **GO**

**审查对象**
- 被审 commit：`7f6e55f64a9898f3fc33ae055421fbf3ca647e1a`，基线 `691ff04618804c7a35506d0b09d158d44012beea`（actualMain691／PR112）
- 树：1358 文件，`48a6f8e3…`。冻结克隆复跑前后两次树哈希相同，status 为空，工作区字节与 Git 一致。
- 风险档 high；请求模型 `claude-opus-5-5`，请求 effort high。effort 只是请求值，没有平台证明。
- 输入清单 SHA256：`52512ff75e69f8029d8bcc734725935fe4ee925dd3d8606e07310ef54a5d25c2`

**结论的适用范围**
- 本次是全新审查，不继承 R1 或任何此前的 GO。
- GO 只针对本 slice 的源码，不代表以下任何一项：五项交付验收、24 小时窗、LIVE、真实 GitHub CI 通过、平台分支保护、tag、runtime 发布或采用。
- 8 份 REFERENCE_ONLY 依赖只按身份绑定，不视为本次新审。

---

## R1 发现逐条复核

**B1（浅克隆导致冻结 R51 测试报错）——已修复**
- `.github/workflows/research-interface-v1.yml` 约 L214-217：isolated-contract 的 checkout 已加 `fetch-depth: 0`。
- 会克隆历史 commit 的 job 现在全部是全历史：
  - paired-context、l0-refinement、l0-downstream、isolated-contract、r44。
  - cost-quote-v2 和 status-writer-asgi 不加载 `r53_fixed_science_fixture`，也不 checkout 9a8a，所以不需要全历史。
- `FrozenScienceCI` 用结构断言锁定了这四个 job 的 checkout 深度，以及 paths 中的夹具路径。
- 本地证据 `B1_LOCAL_OBJECT_AVAILABILITY`（绑定在 1a78）：
  - depth1 的 `file://` 克隆查不到 9a8a，`cat-file` 返回 128，与预期一致。
  - 全历史克隆能查到 9a8a，返回 0。
- 夹具对本地路径执行 `git clone`，会复制整个对象库，所以只要 runner 仓库是全历史，9a8a 就可用。
- 真实 GitHub 全部 job 的原始日志仍为 PENDING（见下方分歧 D1）。

**M1（OOS 未知时的等待标签关掉新数据输入）——已修复**
- `core/producer/supply_core.py`，replenish 内的 OOS `except`（约 L507-517）与末尾（约 L590-596）：
  - OOS 语义未知时只写入 `oos_semantic_wait`（`source=UNKNOWN`）。
  - 根 action 保持 `IDLE_FROZEN_RANGE_EXHAUSTED`。
  - 不调用 `keep_validation_options`，不把未知当空集，也不按原始文件哈希重新编键。
- 未修改的 `loop.iteration` 约 L255 因此能照常进入 `I.advance`。
- 回归测试：
  - `test_real_loop_oos_wait_keeps_new_utc_input_channel_open` 走真实的 `Loop.iteration` 和 `S.replenish`。它断言 `advance` 恰好调用一次，且 jobs、history、items、strategies、data 字节不变，没有 packages 或 outbox。
  - `test_keep_oos_successor` 的未知 OOS 断言，从"抛错"改为"根 IDLE 加分支 WAIT，且 jobs 与结果不变"，强度没有降低。
- 首轮失败（check 08/26/27/35/36）的原件和处置都已保留：
  - check-08 是旧断言仍期待全局 WAIT。
  - check-26/27/35/36 是新测试夹具缺少 BTC 固定 `DATA_NAMES` 文件。
  - 两类都是测试范围问题，没有吞掉生产异常，也没有改动生产身份逻辑。

**L1（`analysis_gate_v1.py` 中 item 未做形状校验）——已修复**
- `_require_pass` 约 L74-76：先用 `[1-9][0-9]{0,11}` 做 fullmatch，之后才会碰到 Path、load、hash。
- 测试 patch 了 `GATE.Path`、`S.load` 和 `S.file_hash`，覆盖穿越路径、绝对路径、非 str 类型、Unicode 数字、代理码点、NUL、`0`、`01`、13 位数字等情况。

**L2（门测试缺少两类反例）——已补齐**
- 合法的 32 位和 64 位 hex attempt_id，且与回执不同：两个阶段都在完整重算绑定之后，以 `analysis_execution_evidence_required:<tag>` 被拒绝。
- `-c`、`--config=`、重复 `--config`、内联不同配置：重算绑定后，两个阶段都按 `analysis_canonical_argv_required` 被拒绝。
- 原有的规范 PASS 用例仍然保留。

**L3（夹具作用域的模块泄漏）——已修复，且包含两处 canonical 化**
- `tests/r53_fixed_science_fixture.py`：
  - `_scientific_module_scope` 在入口处做了 `resolve()`。
  - 隔离范围包括固定的项目 stem、`producer` 包，以及 `__file__` 落在冻结根下的别名。
  - 退出时精确还原进入前的模块对象和 `sys.path`，不动 stdlib。
- `root()` 改为返回 `.resolve()`。
- 原件证据：
  - 默认 Mac `/var` 别名下，修复前 exit 1，修复后 normal 和 `-O` 都 exit 0。
  - 受控 symlink 复现脚本：修复前别名残留为 true，修复后为 false；只构造了 ModuleType 元数据，没有执行任何产品模块。
- check-37 和 check-38 在真实默认 TMPDIR 下全部通过。

**L4（paths 未含夹具）——已修复**
- paths 中加入了 `tests/r53_fixed_science_fixture.py`，并有结构断言锁定。

**本次运行与绑定**
- 39 条检查全部 exit 0：37 条物理 TMP，加 2 条默认 Mac TMP。
- 每条 argv、cwd 和 HEAD 都绑定 7f6e 与 base691；`diff --check` 为空；预算检查 ok。
- 53 个源码通过 compile；numpy 版本为 2.3.5；解释器为 Python 3.12.14。

---

## 其他已核实的不变量

**钉住值与当前字节**
- `l0_run_files_v1.PINS`：
  - `supply_core.py` 为 `d3200977…`，与 subject 中的 after 字节一致。
  - `historical_research_v1.py` 为 `512e31ff…`，`throughput.py` 为 `ddd64655…`。
- `_CURRENT_SCIENCE_S` 与 `_SCIENCE_S` 不同。`_legacy_science` 对当前源必然报 `l0_legacy_native_mapping_changed`，old71 不会被自动重新绑定（check-12、check-14、check-18）。
- `RUNNER`、`DOWNSTREAM`、`PAIR` 三个钉住值未变。

**节点与身份**
- Node 安装策略 schema3 共 38 个成员，顺序与 `SOURCE_FILES` 全等；schema2 历史提交仍走 36 项列表。
- `execution_plan` 中 `producer_id` 为 `UNKNOWN`，`required_producer_id` 为 `research-01`，不继承旧身份。

**未被触及的边界**
- 本 diff 没有改动签名、上传、资金、订单、风控或检查器（tools、governance）。
- 试验基数与计数没有重置。
- L1 的 `--skip-extra` 仍记 UNKNOWN。
- analysis gate 仍是只读库，没有接入 `pack_new`。

**构建器**
- 当前树上 R51 的全部构建器都按 `cost_application_source_pin` 拒绝（check-01、check-12），是 KR1 不立即触发的前提之一。
- 9a8a 历史成功断言作为历史合同保留，没有冒充当前验收。

**指针文件**
- `docs/ops/r53-review-pointer.json` 是 61 字节的 canonical JSON，与 subject 的 receipt_dir 一致。

---

## 非阻断发现

**N1（Low）｜isolated-contract 与 l0-downstream 的 `timeout-minutes: 5` 可能不够**
- 位置：`.github/workflows/research-interface-v1.yml`，isolated-contract 约 L211，l0-downstream 约 L193。
- 反例：
  - 本地 Mac 上，check-01 单条耗时 37.6s，check-16 耗时 59s，check-15 耗时 13s，而且多条测试各自做一次 git clone。
  - GitHub runner 通常更慢，isolated-contract 还要再跑约 90 条命令，存在超时导致 job 红的风险。
- 最小修法：等真实 CI 测出耗时后，按实测上调超时，或者把会克隆冻结 R51 的测试拆到独立 job。

**N2（Low）｜`supply_core.py` 约 L515：`oos_semantic_wait` 只在 OOS 重新评估成功时才清除**
- 反例：
  1. 某轮出现 OOS 未知，写入等待标记。
  2. 之后新输入发布，IS 选项长期不为空，OOS 分支不再进入。
  3. 旧源已经恢复，但标记一直残留。
- 影响：标记带有 `checked_at`，只是状态陈旧，不影响调度。
- 修法：状态投影按 `checked_at` 标为陈旧；或者在每次耗尽评估时都重算一次。

**N3（Low）｜`analysis_gate_v1.py` 约 L72：`require_pass` 未先检查 `result` 是否为 dict**
- 反例：`result` 不是 dict 时，`.get` 抛出 `AttributeError`。它不在 typed wrapper 捕获的异常集合内，因此不会转换为 `AnalysisEvidenceRequired`。
- 影响：门尚未接入，所以当前无影响。
- 修法：入口先断言 `type(result) is dict`；或者把 `AttributeError` 加入捕获集合。

**N4（Info）｜`semantic_ast_v1.legacy_dump` 的上界可能拒绝合法的大型旧源**
- 上界为 20000 个编码节点、262144 字节。接近 50000 字节的旧策略可能触发拒绝。
- 拒绝时 fail-closed 为 UNKNOWN，不会产生假身份，归 E3 处理。

**N5（Info）｜仅为测试卫生**
- `l0_run_files_v1.load_native` 会永久执行 `sys.path.insert`。
- `test_current_source_pins_reach_fresh_l0_metadata_and_request` 因此会在 `sys.path` 中留下一个指向已删除临时目录的条目。不影响产品。

---

## 已知风险（保持 R1 的条件，本 slice 不计阻断）

- **KR1**：旧 R41 清单经成本路径以普通 `ValueError` 越过只捕获 `SourceError` 的分支，导致循环崩溃。下调为不阻断的前提有三条：
  1. 当前树上构建器全部拒绝。
  2. Node 清单写明 `NO_RUNTIME_ADOPTION`。
  3. slice2 的 typed `OriginalSourceUnavailable`、held reservation 与 completed `RESULT_READY` 修复，在任何 tag、发布或采用之前合入。
  
  任一前提不成立，KR1 恢复为阻断。slice2 rebase 时必须：
  - 保留 M1、两处 canonical 化，以及 strict item 和负例测试。
  - 重新计算 Supply 的整文件哈希。
  - 把 OOS 和真实 loop 的回归断言全部并入完整的 optional-history 套件后，再删除临时文件。
- **KR2/KR3**：`pack_new` 仍可能在 lookahead/recursive 为 UNKNOWN 时签包；runner 的分析参数（`--cache none`、缺少 datadir 和 timerange）仍是错的。归 slice3；在此之前不得启用签名或上传。
- **KR4**：在导入后的状态上，old71、旧 R41 history、V2/pair 选择器都 fail-closed，而 L0 只能在 Windows 运行，Mini 实际没有新研究来源。需在 Native42/Host43 中解决。
- **E1**：FT2026.9 在同一冻结输入下的真实 lookahead CSV 与 recursive 原件（通过与有偏差各一例），以及 **E3**（3363 条全量语料）仍为 UNKNOWN。门接入或进入 L4 之前必须补齐；本 slice 中门未接入，所以不判 NEEDS_EVIDENCE。

---

## 分歧（保留）

- **D1｜真实 CI 原始日志**：R1 的 B1 最小修法包含"补交 GitHub 全部 job 原始日志"。我不把它作为本次源码 GO 的前提，理由是按 ROLES 和 r53 回执门禁的流程，审查先于 PR 和 CI，CI 日志在此时不可能存在。但它是**合并前**的必要条件：须在 7f6e（或其同字节合并对象）上取得全部 job 的绿色原始日志。
- **D2｜broad129 未在 7f6e 重跑**：本次只在 7f6e 上跑了 37 条域内检查加 2 条默认 TMP 检查。private129 绑定的是 R1 时的 head 623ef。R1→R2 的产品代码差异很小（Supply 的 action 与标记、gate 的 item 校验、`PINS` 重算），我判断风险可接受。缺口由上面 D1 的真实 CI 补齐，而不是由本审查覆盖。
- **D3｜KR1 的定级**：维持 R1 的下调。最早的 Core 审查曾把它判为阻断，那条原判保留不改。

---

## 本次可能漏检/误报/建议新增检查

**可能漏检**
- isolated-contract 中约 50 条非域内测试的源码和 7f6e 日志不在输入中。尤其是会调用 `S.semantic_hash` 或构建器的测试：`test_r41_l0_component_build`、`test_r41_fixed_runtime_builders`、`test_windows_supply_crypto`、`test_r41_capacity`、`test_r41_continuing_delivery`。我只能依赖"R1→R2 差异很小"这一推断。
- GitHub 上 checkout 的 refspec 是否包含 9a8a 和 A0：我假设二者都是 main 的祖先，但没有原件证实。
- 行号为手工估算，可能有 ±5 行偏差。

**可能误报**
- N1：如果 GitHub runner 实测耗时远小于 5 分钟，撤回。
- N2：如果状态投影已经按 `checked_at` 显示陈旧，降为 Info。

**建议新增检查**
1. CI 自检：凡是 import `r53_fixed_science_fixture`、或在 setUpClass 中 clone 并 checkout 历史 commit 的测试文件，其所在 job 必须设置 `fetch-depth: 0`，由 AST 加 workflow 交叉验证，代替手写 job 名单。
2. 记录各 job 的实测耗时，在超过超时 70% 时告警。
3. 门入口的类型反例：`result` 为 list 或 None 时，必须得到 `AnalysisEvidenceRequired`。
4. slice2 合并验收清单要自动断言以下回归仍存在：
   - M1 的真实 loop 回归。
   - `root()` 与 scope 入口两处 `resolve()`。
   - L1 和 L2 的全部负例。
5. 固定反例集建议新增两条：
   - "等待标记写进全局 action，关闭了其他合法输入通道"（本 R1 的 M1）。
   - "macOS `/var` 与 `/private/var` 别名导致路径归属判断失败"（本 R2 的 L3）。

INPUT_SOURCES.json SHA256: 52512ff75e69f8029d8bcc734725935fe4ee925dd3d8606e07310ef54a5d25c2
Blockers: 0