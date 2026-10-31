# Verdict: **GO**

**审查对象**：`75e16e0bd275ec8e9156760aeb17acf9557f3fcb`（base `cb261e7c`），source_tree 为 1440 个文件，sha `9d9a9bf5…`。TEST_SOURCE_BINDING 前后两次取证的 tree hash 都与 subject 一致，五份 check 日志的 sha256 与 TEST_RECEIPT 逐条核对一致。
**范围**：只审 SOURCE_ONLY R 部分，即 engine10 的身份、profile、Core 形状和 readiness。Host/Loop 采用、真实 FT 运行和注册不在本次范围内，Node provider 留到下一模块。

## 核对结论

- **保全项不变**：preserve95（`historical_base`/`HISTORY_NEXT`）、`global_total_trials="UNKNOWN_NOT_RESET"`、`first_discovery_countable=False`、`historical_dedup="UNKNOWN"` 都没有改动。`historical_identity` 不含 engine 字段，原 95 条的 identity_sha256 不受影响。
- **身份变更是 fail-closed 的**：`_local_identity` 新增了 engine 2026.10 和 manifest digest，plan_id 随之改变。宿主上如果已有 2026.9 的指针或未绑定的冻结件，会分别在 `local_previous_trial_must_remain_frozen`、`local_plan_input_or_rule_changed`、`local_unbound_plan_requires_reconciliation` 处拒绝，不会把旧试验静默改绑到新引擎，也不会另铸一个新 ID。这符合 Owner 原话"旧…实验记录保持原值，新引擎结果另记"。
- **改动代码确实被执行过**：readiness 测试里的 `job()` 会走 `preregister_local → local_plan`，后者要求 `plan["identity"] == _local_identity(context)`。Mac 上 -O 与非 -O 各跑了 21 个测试，全部 OK。test_r51 的 helper 在 `local=False` 路径下经 check-00 CurrentCoreContracts 跑过，7 个测试 OK。
- **引擎版本字面值与实测一致**：`runtime_context_v1.py:626-627` 写的 3.14.10、2026.10、numpy 2.5.4、pandas 3.0.6、psutil 7.2.2，与 ARM B1 的 stdout 逐项相同。因此即使 ARM 运行用的是 `5f4c249b` 而不是本 commit，结论也不依赖这一绑定。
- **镜像 digest 一致**：`ENGINE_IMAGE` 的 digest 等于 OFFICIAL_ACTUAL_PROVENANCE 中的 manifest `1bb9a6…`。B1 实跑环境（`/home/ftuser`、uid 1000、`/usr/local/bin/python3.14`）与该镜像相符。
- **其他检查通过**：`-O` 下没有依赖 assert 的新逻辑；budget 检查 ok；`git diff --check` 输出为空。

## 发现（均不阻断）

**F1 `producer/runtime_context_v1.py:188` 与 `:209`：规则 2026.9 与身份 2026.10 并存**
- 现状：`local_context` 仍强制 `rules.engine.version_expected == "2026.9"`，而 identity 记录的是 `"engine":"2026.10"`。已按"rules9 是旧输入来源"接受，本模块不重议。
- 反例：下一模块里，如果原 runner 或结果打包把 `rules["engine"]["version_expected"]` 当作结果的 engine 写出（n1 的合成 result 就写的是 `"engine_version":"2026.9"`），新引擎结果会被标成 2026.9，违反"新引擎结果另记"。本模块中 `local_replenish` 直接抛错，runner 未接线，这条路径不可达。
- 最小修法（下一模块）：结果的 engine 只取 `engine_metadata()` 或 plan identity，并加一条测试断言 `result.engine_version == plan.identity.engine`，同时证明 rules 中的 2026.9 只作为输入来源存在。

**F2 `producer/runtime_context_v1.py:210` 与 `:416`：digest 字面值重复**
- 反例：将来只更新 `ENGINE_IMAGE`，忘了改 `_local_identity` 里的 digest。`loaded_execution` 会接受新的 env pin，但冻结身份仍记录旧 digest，而且 `local_plan` 的自洽比较发现不了这种漂移。
- 最小修法：改为 `"engine_manifest_digest": ENGINE_IMAGE.partition("@")[2]`（函数在调用时才求值，定义顺序没有问题），或者加一条测试断言两者相等。

**F3 测试覆盖缺口**
- `tests/test_r53_local_n1.py` 不在这次的五项 live check 里。preregister 的各条 fail-closed 路径（rollback、orphan、crash、original95）本轮没有在 `75e16e0` 上重跑。这些路径与改动的字面值无关，改动后的函数已经由 readiness 覆盖，所以不阻断。
- `tests/test_r51_core_layout.py` 不在 `.github/workflows/mini-local-n1.yml` 的 paths 和 steps 中，本轮只跑了 CurrentCoreContracts，R51Frozen* 三个类没有跑。
- 最小修法：固定的 live check 补上 n1（普通和 -O 各一次）以及 test_r51 全文件。

**F4 OFFICIAL 镜像映射只有摘要**
- OFFICIAL_IMAGE_MAPPING.json、OFFICIAL_ARCHIVE_PROOF.json 等原件没有内联，`RepoDigests` 为 `UNKNOWN_AFTER_LOAD`。本模块不注册也不采用，所以不阻断。
- 但 preregister 一旦执行，这个 digest 就会被不可逆地冻进身份（`local_previous_trial_must_remain_frozen`）。首次 preregister 或 Host 采用审查之前，必须内联完整的映射原件。

**F5 `tests/test_r51_core_layout.py:189-203`：local 分支尚未执行**
- 当前 Host API 全部缺席，`local=all(host)` 为 False，所以 41 文件和 `LOCAL_EXTRAS` 的断言本轮是死代码。该分支首次真正执行会在 Host 模块，需在那时一并审查。
- `owners` 只映射顶层函数，类方法里的可选 import 会被判为违规。这种严格偏向安全，可以接受。

## 本次可能漏检 / 误报 / 建议新增检查

- **可能漏检**：
  - `core/runner/research_item.py` 等未变依赖的正文没有提供，只凭 EXACT_UNCHANGED 中的 hash 和既往 GO。F1 所说的 runner 是否读取 `version_expected` 无法确认。
  - LOCAL_SOURCE 在 freqtrade 2026.10 下的 IStrategy 签名兼容性（`leverage`、`custom_exit`）没有经过真实 FT 验证，且超出本模型知识截止。
  - 本轮没有提供 CI 日志。
- **可能误报**：F2 是维护性风险，当前两处字面值一致。
- **建议新增检查**：
  - 断言 identity digest 等于 `ENGINE_IMAGE` 的后缀。
  - 结果 engine 字段的来源测试（见 F1）。
  - n1 和 test_r51 全文件纳入固定 live check 与 CI paths。
  - Host 审查时内联官方镜像映射原件。

INPUT_SOURCES.json SHA256: 05563c5c1c2d1907ff0a46d929ca7d3deaf97243f6b71d2fb9d25f6b2d15f321
Blockers: 0