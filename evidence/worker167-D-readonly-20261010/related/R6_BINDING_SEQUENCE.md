# R6 Binding Sequence: Read-Only Finding

核验时间：2026-10-10 02:23 BJT。仅本地固定源码和六项纯反例；未调用 Provider、SDK、原 signer、Registry、Hub 或生产。原 `MANIFEST.json` 及其41件交付全部保持原字节；本文件、`binding_sequence_checks.py`、`BINDING_SEQUENCE_CHECKS.json` 是追加说明，不回写原冻结清单。

## 决定性结论

**不建议把当前三个 target 一同付费并当作最终可运行 first 验收。** 当前 first scope 精确绑定 `acceptance:null` 的 parent carrier 和 Worker167/policy-disabled 字节。它是合法的待审源码材料，但即使得到原 signer 的 source-only 签名，也不能直接通过现役运行消费者。此前“后续显式重绑”的说明不足以表达成本影响：**现役 R6 没有允许把改变后的 first scope 自动套用旧 native decision 的分支。**

**必须重新审阅/签署改变的绑定，不等于签名本身必须再调用付费模型。** 原 signer/Registry 是本地消费者，不调用 Provider。可是当前 R6 的 `consume-review` 必须使用与完整 review scope 同 hash 的真实 native decision；不存在“旧决定 + 改 first 引用 + 免费复用旧 P0/P1/P2”的授权。将来能否用适用的原独立审阅路径完成窄增量，由 Main 按真实权限/原消费者决定，不能由本 Builder 宣称已可用或先调用。当前固定 R6 同 stage 还禁止第二次 reserve，不能直接重跑或重置账本。

## 原链实际怎样锁定

以下路径均相对 `budget100-continuation/`。

1. `cloud-cost-review-r6/runtime/cost_review_scope.py:226-306` 的 `load_scope` 固定每个 target 的 manifest/criteria/runtime-attestation SHA、permission 中的 target manifest map，以及 Main verification 中的对应 hash maps；`prepare:347-361` create-only 固定整份 scope 和原请求。`validate_decision:364-381` 要求 native `scope_sha256 == sha256(scope_raw)`，不是只看七个代码 SHA 相同。
2. `_consume:488-571` 在每个 signer 调用前重新 `prepared_request()`；先签全部 target，之后才统一 Registry refresh。不能在 parent 签后、first 签前更换 first manifest。即使调整 target 顺序，也没有“parent readback -> 回填 first -> 重用原决定”的步骤。
3. `tests/consumer-sources/hub_canonical_accept.py:213-221,267-306` 的 delivery identity 包含 `manifest_id + manifest_sha256 + active_root_sha256`。签名记录还包含实际 `reviewed_at` 和随机 `review_id`；不能预先猜实际 acceptance 文件名/hash。signer 的 `--validate-only` 不产生签名，亦不能解决未来 hash。
4. `tests/sources/research_supply_migration.py:233-250` 的 `resolve` 先核当前 policy 原字节，再转入 `resolve_first_transport:722-811`。`base_migration` 通过 `research_supply_versions.reference:67-73` 严格校验 `{path,sha256}`；其源码 SHA `2918dc49875cbbf71e2c7c9860a7bf90927a0ad14ef031e73904a8991f7a1c02` 与当前24 pin一致。
5. `first_base_epoch:896-913` 只解析 parent wrapper 的形状和两件 source delta，因此 `acceptance:null` 可以先作为源码 carrier 被构造。随后 `resolve_first_transport` 对原 V4、parent 和 first 各调用 `signed_receipt`；null 在原 `reference_shape` 即被拒绝。
6. `signed_receipt:105-150` 要求原签名、实际 Registry readback 和 ledger event，并要求签名 manifest 的 `consumer_migration_scope == expected_scope` 完整相等。不是“source hash相同即可”。因此换 parent wrapper 的 ref、policy ref 或 worker carrier ref，旧 first 签名都不再适用。

## 最小无循环顺序

1. **先取得成熟 parent 的合法独立接受及原 Registry 实际事件**；cashflow 可同批，因为它不依赖未来 parent 签名/Worker。保留当前 first 材料用于源码讨论/复用测试，不把它当最终 first 接受。若 Main 选择先付费审这两项，原 R6 `acceptance_targets` 允许1至3项，无须为“凑满三项”填 future acceptance。
2. 用实际原件构造 parent acceptance receipt，精确字段为 `{schema_version:"research_supply_migration_acceptance_v1", signature:{path,sha256}, registry_readback:{path,sha256}}`。再构造新的 parent wrapper `{schema_version:"research_source24_historical_parent_epoch_v1", scope:<原已签parent scope>, acceptance:<该receipt ref>}`。这不改变 parent 已签 scope，所以 **parent 不因外层 wrapper 成形而重签**；现役 signer 不自动生成此研究 wrapper，由 Main 从实际原件机械装配。
3. 将最终实际采用的 Worker manifest/activation、完整 profile 和最终 policy 字节先固定，再构造 first。first 的 `base_migration` 必须引用步骤2完整 wrapper 的实际 SHA；`policy` 是最终 policy 的 ref；`first_initial_transport.worker_qualification` 引用 `{worker_identity,research_profile,manifest_reference}` 的真实 carrier。保留原 material/descriptors，不改旧已签件。
4. 对这个新 first 的确切绑定走适用独立审阅/原签名/Registry。需要更新的 hash 链：`first scope -> target manifest -> runtime_attestation.manifest_sha256 -> permission.target_manifest_sha256s / Main verification maps -> review scope -> request/native decision`。不是仅替换一个文件名。现役 R6 的固定 `cost-source-independent-review` 已消耗后不可自动复跑（`runtime/task_ledger.py:250-279`）；后续实际审阅接续属于 Main/原责任链要明确处理的有限缺口，不是本文已提供了第二 paid 入口。
5. first 自己的签名是**外层 wrapper** 的 `acceptance`，不写进 first scope，因此此步不造成自引用循环。之后才按 `first_transport_admission:814-864` 办理与 source acceptance 分离的真实 runtime receipt、部署/无派发 proof，再按原链释放 admission。未来 runtime acceptance 不需要先存在于步骤1至4。

依赖链是 `已接受V4 -> 已接受parent scope -> parent实际receipt/wrapper -> 最终policy/Worker carrier -> 已接受first scope -> first外层receipt/wrapper -> 独立runtime接受`。按此拓扑有序，不必构造未来 hash，也不能把 unsigned carrier 原路径直接覆盖成 signed wrapper。

## Worker167 -> 168 的确切影响

**不能原位合法 rebind 旧 first 接受。** `first_worker_profile:696-719` 接受结构合法的168，不表示允许替换167；`resolve_first_transport:722-769` 同时要求 `scope.policy` 与当前 pointer ref相等，以及 carrier 的 `worker_identity/research_profile` 与 policy 相等。`initial_transport_marker:508-526` 又把 Worker identity、profile digest 和 migration scope SHA 放进实际请求 marker。返回消费 `research_development_supply.received_proposal:228-255` 精确核 version/package/source/manifest 四身份。

若实际下一包是168，需来源真实的 `policy.worker_version`、`policy.worker_identity.{version,package_hash,source_hash,manifest_identity_hash}`、适用 `research_profile`、carrier 的 `manifest_reference`，并随之重算 policy/carrier/first scope 的引用。即使 guard/profile常量未变，四身份和引用已变；无需重做旧全库，但必须有受影响绑定的真实独立接受。当前167源码接受只保留其历史适用范围，不能自动变成168接受。

**为了避免再次重绑，建议等真正要研究的最终包实际激活后，再冻结准备运行的 first target。** 这不是要求全项目等168或要求未来 DSH proof先存在才审代码；167依然可做源码讨论。但当前 Dinit 结果及167 activation 都不是 DSH兼容证明，版本168也只是条件描述，本文没有猜其来源/身份/可用性。

另一个已证字节前提：当前 `assembled-final/policy.NOT_ISSUED.json.enabled == false`。原 `research_development_supply_contract.validate_policy:33-57` 会拒绝，未来改 true 也改变 scope.policy SHA。Main 冻结最终 first 前应决定最终合法 policy 的完整字节；运行保持暂停可用独立的 registry/runtime admission 控制，而不是签后修改已签 policy。是否释放原链由 Main 按实际授权办理，本文不启用任何 policy。

也不能未经验证直接跳过 parent 改用现有V4：实际V4到当前 first 的24 pins有四件变化（publication/supply/projection/migration），而 first 要求仅三件。原 parent 的 publication 修复不能靠省略引用而消失。

## 反例与范围

`python3 -B binding_sequence_checks.py`：六项通过，使用 hash-pinned 原函数/原判断表达式，不构 SDK、不伪造实际签名。证明 null acceptance拒绝、parent回填后旧 ref拒绝、三种 first改绑被 `signed_scope`拒绝、换 target后旧 native decision拒绝、168结构可过但167 carrier绑定拒绝、disabled policy拒绝且启用改变SHA。首轮检查器缺AST行号的本地测试错误已在检查器中纠正；不是消费者缺陷。

代码身份复用：migration `69f8a21fe510022a03248a8e143141e19b902faf71f51a51213901b7f4ba7f04`；R6 scope `3cf427626bdb7f38538beb083d498d51dddeeb55cca95bad2eecb8c277870239`；原 signer `b8c2b871aabb7d056b78613704c1a62817ea30af94f7a64035b62e809118318d`。没有调整上述源码或评价规则。

**给Main的选择建议：先接成熟 parent/cashflow；不要把当前 first 的一次 source-only签名当作后续父回执/168/runtime的通行证。是否现在付费、或先完成可复用的原合法 parent 接受，留Main按真实原链和共享总帽决定；本文不签新阶段、不增加费用、不要求Owner重复批准普通步骤。**
