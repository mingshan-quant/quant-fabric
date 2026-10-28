# AF6 future optional cost window — candidate only

已生成而未 Root 采用。真实本机冻结 2026-10-27T07:21:27.977574Z，窗口 **07:35–08:30Z**。原建议 07:25–08:30 为 65 分钟，违反原 `Q.MAX_WINDOW_SECONDS=3600`；本件 55 分钟合法。不延期策略包，不回填 07:11:16 entry / 07:14:02 exit。当前 747 gate `isolated_new_run_binding_or_status / UNKNOWN_OR_FAILED` 单独保留，成本不能修复、隐藏或绕过它。

## 唯一候选载荷

`candidate/cost_decision_rule_v1.json`、`cost_quote_v2_config.json`、`cost_quote_v2_unit_evidence.json`。三件都只是待 Root 核验的声明；`enabled:true` 是原可选配置语法，并不表示已安装。配置 `units:null`；第三件仅引用原固定 SDK/metadata，既不是实际证据，也不是单位已验回执。所有 pin 见 `FREEZE_EVENT.json` / `MANIFEST.json`。

相对原 0981456 规则只改 rule_id、declared_at、source.window_id/run_id/package_sha256/starts_at/ends_at/policy_sha256；config 只改对应 window 和 decision_rule_sha256。`DIFF.json` 给逐叶完整差额。原 target93、公式、ceil 1e-6、2倍压力、0.01上限、至少2个闭合 buy/sell、UNKNOWN金额单位、阈值/参数/数据/OOS不变。同决策/无实质差额仍 applied=0；G2 不授予。

## 有源合法性

- source62 `executor/cost_quote_runtime_v2.py:105` `configuration` 只核 DRYRUN、run/pkg/strategy/pair、完整配置和真实前窗 mtime/ctime，不读 PREPARED/RUNNING 状态。`open_observer:334` 每次重读，已有实例写前亦核同配置原字节。无需改 record、runtime、proof、进程或帽。
- source62 `freqtrade_native_supervisor.py:484` `observe_once` 在原 gate 保存后（599），且 snapshot存在、reconciliation=PASS（600）才 import/open/capture/observe。失败时既不采样，也不会借成本将 UNVERIFIED 变健康。原 `R44_INSTALL_098_COST439.py:14` PREPARED 是该 Main 一次脚本特定限制；原 `R41_COST_WINDOW331.driver.py:12` 已有 RUNNING 专用前窗挂载路径，不需新服务。
- `cost_window_seal_v1.rule:39` 要求规则及config的Root owner、0600、hash、真实mtime/ctime都在 declared 与 start 之间；`finalize` 只能窗口结束+20秒后以新鲜真实 native snapshot 封口。覆盖仅完整保留参考，非所有市场报价/成交。
- `SOURCE_COMPATIBILITY.json` 对实际621全27 manifest核五相关文件，W字节与执行62相同；控制592只overlay A。这是源兼容证，实际新采样的 loaded/file custody仍由 Main 核。没有运行时代码差额。

## Main 原路径的最小采用次序（本件无 Root 执行器）

1. 实时仍早于07:35，精确AF6 record/原签包/06:30–08:30窗口、执行62/控制592/full27、同parent/child及原资源、当前gate故障独立核实。不得宣称本件恢复RUNNING。读取当前实际control目录原owner/no022，不改目录权限。
2. 唯一目标 `/opt/quant-fabric/14_ledgers/research_consumer_v1/f70eefd8ac507dd6b4043e9b5a6d963b759551228c7ad3c846c24ad513825fc6/control/`。沿原331成本锁+create-only路径；确认3文件及store尚不存在，未知或部分存在仅查询，不覆盖、不清理。
3. 原 `cost_quote_v2.lock` 内先 O_EXCL unit声明、fsync，调用原 `U.load_price_only_units` 真读三SDK源及固定exchangeInfo原件/受保护副本并必须PRICE_ONLY；再 O_EXCL规则、最后配置，逐件fsync及Root实际原字节回读。调用原 `R.Observer`/`Z.rule`核真实物理前窗custody。配置最后是已有观察器的唯一可选启用点，不向它提供新的HTTP请求。
4. 原metadata正本逻辑路径、物理副本 `/opt/quant-fabric/14_ledgers/research_cost_source_v2/r41-203-binance-futures-exchangeInfo.raw.json` 及SDK三pin完全沿 `U.METADATA_PIN/SOURCE_PINS`，禁止任意路径/重造内容。父 ProtectHome 下真实可读性需核。缺失/错pin/晚安装只等待；不要伪造单位。
5. 若07:35前无法全部落盘，**本件不再可安装**。保留本候选，另作真实当时冻结的新未来窗口；不得改本件时间、回写mtime、延龄或把旧单加进样本。

## B 原消费链与尚未成立项

Root原 `cost_quote_status_v2.collect/attach` → 已有受保护HTTPS status → B `refresh_hub_status/feedback_state.status_source` → `consume_cost_quote_v2` → `cost_application_preparer_v1.read_current/_parse` → 原 runtime prepare/reserve/runner/result delivery。`_fixed_target` 与 `validate_frozen_rule` 已以本件规则实测通过。不是让B读Mac文件或手造status；producer签包/签名不改，Root规则依原受保护custody+原认证HTTPS传输，不另造签名或认证方案。B实际已加载版本/完整新窗seal/新鲜真实unit/原target本地原件/原nonce预算与保留OOS/唯一Hub回执均待实际，不由代码测试代签。

原容量仍 MAX_WINDOWS2、SAMPLES256、EVENTS32、14MiB；55分钟不保证有连续容量或因果quote≤5秒覆盖，不删旧样本腾位、不改变窗口/阈值适应结果。当前gate失败可导致整个窗无样本；不足完整双边参考必须WAIT，不能借首旧单凑数。成本应用、真正模拟后续闭环、G2均未达。

## 验证与复现

本机 bundled Py3.12，168/168、0skip：新增12 + 原window46/units30/seal35/wiring34/edges11。真实原Native方法风险失败、gate写失败、optional错误/容量边界均保留。测试全合成，不访问Root/Windows/网络/密钥。早期因本地验证镜像缺两个fixture/import而失败的日志保留，补齐原同字节依赖后重跑；没有删assert或改生产源。

运行 `run_tests.py`（无参数；只本候选临时目录）复现。`verification_repo` 是固定原源码及测试依赖镜像，不是新发布包/服务。`freeze_candidate.freeze_now` 无CLI、无安装/网络，仅生成字节；当前交付已冻结，勿调用它覆盖本件。actual_model/raw/fees UNKNOWN。
