# Worker159 / 唯一006 整包适用独核

## 裁决
**LIMITED_PACKAGE_PUBLISHER_AND_EXACT006_TECHNICAL_GO**。本轮未发现受影响范围内的阻断问题。复用158整包/005及本轮SOURCE已验范围，新增验证仅覆盖159身份与006调用链。
这是技术资格，不是实际发布、激活、领取、Windows原生资格、Hermes/Registry签署、经济结果或新增预算。所有生产动作均未执行；Main为唯一实际发布/派工责任者。Hermes W3维护不是本独立链审阅前置。

## 固定身份与字节覆盖
- DELIVERY_INDEX：12d289633a295114dcfc347e6de59b7d4343fb008e62611c2d28027df1e88434；55件 / 2852967B，逐件核对。
- Hub暂存回执：3ab00b9d49fca7f3a1cf0c1e4463e7bc382b532b6d58f9b62f2c5c79ac723f0c；其2026-10-09 11:03:22北京时间记录与55件本地固定身份对应，四pin一致。本独核读取并核回执，没有另行SSH采样；暂存不是canonical发布。
- ZIP：56ad629ffdfa1211df4c2cdef5e17e8de13a08032eed9b811b824e2180f89d80。
- manifest：0e1447f16fb8ae748f81dda29b0aee8db6228ea8f4f5571967b8cd4f193f6d74。
- client：8b2fca9d1f7abdd269c748ebde48bd7ef16c5ecdd3b473015e2b87d66715c932。
- custody：0c6f48fb5375b8c9e08a14e180d1b1369f0f21df2ce884fc98e298285a838133。
- 实际006/v6 helper：16f33a5e2ee065d098525c011b7992c9a4bc1b1a42ebc66c16c4ce4fddd91083。
- publisher：874f4c7bfcc8ba75387b46f081018674740121af71b554b4ba96b3ee4bf6c5f7。
- 唯一006 input：560dbb9c1e1c6d9c7d0bd69f91c875cea666599c269364d34c13b0e7c090b36f。
- runner：6c4468dd04e6358eb6c53b9ef6f595fed4444445198425b7fb81c4e539fc84f5。
- common：4f74dbc288b832ef4f8908da93fd4109998071346279edb90b6d49d1c94ed8b8。
- collector006 R2：4e91d4de944a3c505d2bb3a58939acc0ec3a18752aec623f3ff988655de21001。

ZIP直接核72个唯一成员、CRC、大小及逐件manifest身份。与固定158 ZIP对照：69件同字节，3件变化，无新增/移除。client仅158→159及v5→v6；实际helper仅005→006及v5→v6；custody精确等于SOURCE已独核Cloud R4。snapshot003及其余冻结内容未改。Cloud附带历史v3/003 helper不是包内实际helper，未被误用于部署。

manifest仅改适用版本、来源、包大小/hash、时间、下载目标和维护身份。zip_sha256与package_hash均已等于实际新ZIP；MANIFEST_ALIAS_CORRECTION保留158陈旧别名来源，不回写158。旧manifest_id/历史updated_at不是本轮身份依据，以完整manifest/hash及实际运行身份为准。

## 入口、资格和去重
固定Hub目录必须保持 worker159-candidate，不能沿用worker158目录。
使用 /opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python -B，禁止 -O / PYTHONOPTIMIZE。
原root=/opt/quant-fabric；source=codex-factory-maintenance-20261009。
四项原pin与158、SOURCE及Hub暂存回执一致：
- scope：f4e029c922dccd9ecda4c3bdf95d4ceef31d98ce07be7c77326fa9611f6b42d3。
- owner：0e8511608bc1e65c891c3ae4a9544dfe10223315180dd844ff286e15248aea97。
- bootstrap：38d1260c56f1e7b416d01d05d23b4380895f80f9445dd63d5cc93c001bec294b。
- CLI：da3a3e243ea74582085cdfa0052455d6a268715cb8f902d348cc0f514a60bb65。

唯一task=qf-ft-upgrade-capacity-20261007-windows-private-preflight-006；
contract=qf-windows-private-preflight-20261009-v6；
worker_system_observability / local-01 / 1.1.23.159 / priority整数30。
六个保护字段实际为literal true；helper保持 is True 检查。research_only不授予研究预算。

publisher/common/runner/collector在明确固定身份归一后与158/005已验版本AST一致。锁、原canonical前像、generation、部分发布对账及intent持久化未改。runner仍要求包/输入/四pin、同身份成功dryrun、159实际加载且fresh<120s、task与claim均空、scheduler启动owner及generation一致；持久intent先于调用，未知结果不自动重试。原Worker claim/fence校验随69件不变范围与helper原逻辑保留。

## 新独立验证
独立编写9项断言，复用原隔离fixture适配层，不将builder测试冒充独核：
1. 原解释器/bootstrap命令、唯一006路由和六标记。
2. intent后KeyboardInterrupt保留原intent，重入零调用。
3. 同调用锁竞争在生成intent前拒绝。
4. dryrun后generation变化、claim占用、双generation冲突均在调用前拒绝。
5. dryrun intent字节漂移及旧005输入替换均拒绝。
6. 旧资格、Builder自审身份、包身份漂移、四pin漂移和签署/资源字段膨胀均拒绝。
7. collector只收006，旧005引用不混入；原始内层失败诊断逐字保留，重读不重复派发/覆盖capture，fixture数据库字节不变。
8. 报告hash读取失败仍消耗预算，第三份2MiB报告不再读取。
9. publisher正确绑定158基线与159新目标，generation与错误版本拒绝。

结果：9/9通过；零native、零真实bootstrap、零网络、零模型、零生产写。原SOURCE的8项诊断测试直接复用。未重新全盘验catalog/trust或整个Hermes。
审阅归一程序首次误将CLI哈希中的005替换为006，已修正审阅器并保留原diff及PACKAGE006_HARNESS_CORRECTIONS.json；候选未改。归一不是运行时替换，原四pin始终原字节。

## Main执行边界
Main使用本轮分段机器原件，先按原维护权限发布，再等待实际159激活，随后单次dryrun/ingest；本独核不执行这些步骤。
发布前须fresh核真实158、无task/claim、generation、原canonical包与manifest、合作式双锁及无竞争写者。publisher自身部分门使用assert，不能优化运行；双锁不是对不合作写者/断电的完整原子事务。若named对象或最终receipt写入失败，按原事务对账，不删收据盲重试。
发布后必须确认159实际package/source与generation，再使用固定006资格。任何UNKNOWN、timeout或skip先对账同intent；不清票、不换claim、不重派003/004/005。
collector保留16报告/4MiB总读取预算、单件2MiB，失败不退额度。只读对账用 --reconcile-unknown；回传job终态不等于内部preflight成功。005原路径仍UNKNOWN，006合成反例不用于倒推005根因。
Main将新实际006原件交后续适用语义复核；维护网络/Tailscale/sshd、研究与真钱资格均不能从技术GO推定。

## 原件与接收
- PACKAGE006_INPUT_VERIFICATION.json：完整身份、72/69/3及逻辑等价证据。
- package006-inputs/invocation-tests/independent-results.json、independent-output.txt：9项独立隔离结果。
- package159-results.json：供原publisher读取的独立技术资格。
- maintenance-ingestion-159.json：绑定包review SHA、唯一006和原四pin。
- PACKAGE_006_RESULTS.json：汇总、hash及边界。
本轮只写worker159-independent-review，无候选/生产/Google写入；没有声称Main已部署或Dots已消费。

