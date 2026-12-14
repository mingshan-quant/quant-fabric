# 历史取证

现役接续从[AGENTS](../AGENTS.md)进入，规则读[根SOP](../SOP.md)，恢复按[REBUILD](REBUILD.md)。本页只定位旧原件，不进入默认必读顺序。

核具体争议时，按下表的固定提交与原路径取所需文件，记录来源和当时条件；不要沿旧页里的“当前”、旧入口或外链继续执行。取证后回现役入口与原队列。历史中的失败、UNKNOWN、原话及作者身份不改；归档不撤销仍有效授权，也不恢复已经失效的资格、服务或证明。

## 固定来源

下表是取件地址，不是旧手册的继续阅读入口；可在隔离副本按 `git show 固定提交:原路径` 读单件。

| 原件用途 | 固定提交 | 原路径 |
|---|---|---|
| 原导入、候选与取证材料 | `953039b6d9741f0029e42eed7b3328ba97aabf25` | `archive/`、`candidates/`、`evidence/`；逐件身份按同版清单核 |
| 历史发布与旧导航来源 | `6959856e05ef37fe73bd5867a85218bdd028ccdd` | `docs/RELEASES/index.json`；旧 `docs/HISTORY.md`、`docs/ENTRY_SOURCE_INDEX.json` 仅作来源核对 |
| R53 入口、规则前像与合并依据 | `a5a8332e6f1e581c5822b92b2c5aa7f21b238e3c` | `docs/archive/entry-pre-r53-9a8a0d9e/`、`docs/sop/R53_MERGE_DIFF.md` |
| 旧 Windows 接口合同 | `d2f3c247dbced0cfd10532d7f83d0738b2d144c0` | `producer/INTERFACE.md` |
| R55 前旧权威切换说明 | `cb261e7c55000c2e9958168c53d0c5a7f32c0577` | `docs/VERSION_RELATIONSHIP.md` |
| 已退役的入口、权威校验及其专测 | `5b07bf6d618958ff76143b4b004e5a6ee745ec8c` | `tests/` 及同版工具；不作为现役验收 |
| 本次退出当前树的四份历史说明 | `93bd1dfdcb2d9de495c4e48e33d922e53aa83192` | `docs/EXTERNAL_STORAGE.md`、`docs/ops/mini-local-n1.md`、`docs/ops/r51-access-install.md`、`governance/branch-retirement-plan.md` |
| 已退出当前树的入仓与 TEST 原令、旧检查和配置材料 | `0e4e9a6cd412542a10a84c014899349515bbe6ad` | `docs/MISSION_SOURCE.md`、`docs/ops/r55-owner-test-adoption-owner.md`、`docs/ops/r55-owner-test-adoption.json`、`docs/reviews/current-live-review.json`、`schemas/config/research_mechanism_registry_v1.json`、`executor/continuous.template.json`、`tests/requirements-mini-readiness-ci.txt` |
| R08 停止后历史快照的一次性参考生成器与专测 | `79364c63a68c2ad12f2b4db0c1b57468a965fb2f` | `tools/r44_isolated_history_reference.py`、`tests/test_builder_only.py`、`tests/test_reader_metadata_four.py`、`tests/test_af5_builder.py`，以及同版 `tests/test_af5_retained.py` |
| 重塑前的轮次取证与研究证据（#1137 重塑第一批） | `d6e995802930c0b7135616e672be35db09f4f350` | `tests/evidence/`（661 件）、`docs/research_evidence/`（291 件）；退出前现役代码、测试与入口均无引用 |
| 四小时趋势纸面候选的冻结策略与渲染器（#1190 归档第一批） | `3bfc53f895c2354c74493da264298d5fe58a5861` | `producer/frozen_trend_paper_strategy.py`、`producer/frozen_trend_paper_config.py`；全仓无引用，不在 Mini 安装清单，所需冻结组文件不在仓内 |

原三树的 R44 记录核过 5,077 路径、155,865,829 逻辑字节；这是当时保全范围，不等于本次重核、物理回收或当前采用。旧 Worker/Root RUN/Native12、旧2.20候选及旧权威切换材料都不因可恢复而重新生效。

真实交易、费用、反馈、研究分母、去重和恢复资料仍按当前消费者保管；Git 文档退役不删除节点原账。源码重建、发布、装载和业务后效分别取证，TEST与真钱、接收与应用、NO_CHANGE与改善分别记录。未覆盖的历史阈值按对应原话与节点原件核，不从摘要补造。

## 项目原话与经验来源

只在核具体授权或历史反例时取对应原处。现行规则仍读根SOP；历史摘句、整理稿与转发来源不另立政策，也不恢复旧数额、资格或额外重开条件。

| 仍需定位的内容 | 原处与边界 |
|---|---|
| 现行目标、授权、暂停及修订的原句来源 | [11月原句摘录](https://github.com/aba415319ming/quant-fabric/issues/233#issuecomment-7250658418)与[后续直接原句及修订关系](https://github.com/aba415319ming/quant-fabric/issues/233#issuecomment-7251562934)同读，按SOP总则第2、7项核范围。11/23五项中的原话保留范围由11/29新令修订，其余未撤授权与边界继续有效；转述、起草关系与当前实际加载缺证不补猜。 |
| 11/06回撤前源、11/12取代关系及10月工程预算 | [原摘句](https://github.com/aba415319ming/quant-fabric/issues/233#issuecomment-7250658418)与[采用纠正](https://github.com/aba415319ming/quant-fabric/issues/233#issuecomment-7251562934)同读。其中旧数额及已取代条款仅作历史取证；工程预算不由交易条款自动取代，原数额不证明当前实载，未独立见原会话的来源关系仍UNKNOWN。 |
| 11/28同账户划转、币安现货/合约及Hub职责的来源 | [PR849原话转存](https://github.com/aba415319ming/quant-fabric/pull/849#issuecomment-7241819311)。保Claude云会话语音转存身份，不冒别席独立取得原会话；账户内划转不扩大为对外提现。 |
| 历史经验原件定位及六处适用条件修正 | [旧整理稿](https://github.com/aba415319ming/quant-fabric/issues/233#issuecomment-7251153309)与[原审7采用纠正](https://github.com/aba415319ming/quant-fabric/issues/233#issuecomment-7251562934)。原稿不是最终规则，R335/R395/R322/R267/BACKUP/R275差额沿原项采用修正；原日期缺证、未验后效仍保原状态。 |

## 2026年11月决定索引

- [11/06—11/29 实盘授权、币安账户内划转与原话保留范围的修订](#项目原话与经验来源)
- [11/29 原话与经验迁出后的 Drive 清退回执](https://github.com/aba415319ming/quant-fabric/issues/233#issuecomment-7254240582)
- 11/30 [研究出题、组合与互督换卷的决定](https://github.com/aba415319ming/quant-fabric/pull/903) · [历史留出核查与前瞻验证](https://github.com/aba415319ming/quant-fabric/issues/228#issuecomment-7281375719)
- [11月互督记录](https://github.com/aba415319ming/quant-fabric/issues/228) · [12月开卷时承接的未决项](https://github.com/aba415319ming/quant-fabric/issues/949)
- [11月互督卷全文审读范围与回路纠错的原件索引](https://github.com/aba415319ming/quant-fabric/issues/228#issuecomment-7284885448)
