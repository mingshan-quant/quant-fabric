# Worker160 / 唯一007限定构建回证

状态：**BUILT_TESTED_LOCALLY_STAGED_PENDING_AMPERE_REVIEW_NOT_PUBLISHED**。
构建者：`01a11dea-f0ee-7b30-b370-23d916676a2e`。独核责任：Ampere；Main为唯一发布者。本回证不是独立签署、Hermes业务裁决或Registry接受。

## 接收与差异

本次仅接原Cloud catalog basename `~`兼容修复，复用Main较晚11:40进度和159已构建包；未重查Hermes或运行006。Cloud固定来源：

- payload：`e60ec8376c6e672c338030555149103325f96bce`
- metadata：`c754c40278d745746d187065006fed63aa3219d0`
- namespace：`evidence/windows-catalog-name-r5-20261009`
- Cloud manifest：`782c257410e94e719e2433095acb8a4d9335950d2210169011c7a983ce2824aa`，14件159395B完整读回。

72文件固定包中69件与159原字节一致，仅三件变化：

1. `qf_system_executable_custody.py`为Cloud精确原字节，SHA256 `fe403e147143970af2abc9423f880278361ad445606f155937f0a9e1032d11dd`。AST差异仅catalog路径命名、诊断和Native诊断schema；路径许可仅增加basename中的`~`。其他模块常量及函数保持，Native信任逻辑保持。
2. `qf_windows_private_maintenance.py`仅v6/006变为v7/007；不是使用Cloud历史v3/003 helper。
3. `local_worker_client.py`仅版本159变160及私有合同dispatcher v6变v7。旧合同拒绝逻辑及历史不改。

快照003字节保持且不产生快照payload。唯一新候选为`qf-ft-upgrade-capacity-20261007-windows-private-preflight-007.json`，明确只读、零模型、禁止交易/实盘/部署；本轮不派发。

## 固定身份

| 产物 | 字节或用途 | SHA256 |
| --- | --- | --- |
| `local-worker-client_windows_v1.1.23.160.zip` | 1460514B | `29d1e5c57fd2b21b046ea4f88d1c4a723ed45fede270c8964830848838b1a872` |
| `local-worker-client_windows_v1.1.23.160_manifest.json` | 99496B | `2e5ac279955f91d7a33b95c321ef46314d6ab100e4c5a57e23bf2ffd89d8005b` |
| `publish_worker160.py` | 原159逻辑的版本/hash绑定适配，未真实执行 | `61d4a4cb9172349dba75fb8204c698ca5315341e9e08144c528743b311aeecc8` |
| client | 160加载身份 | `8b1b5f38abbbc0fe08bb10bc625413a1c2ccbd40cb3e959ce6299636d3316180` |
| 007 payload | 唯一新维护候选 | `ccb02e6a2da241ffab35895af56395e5e357be2b8f0dad0ee31bcb404c86224e` |
| `maintenance007_common.py` | 原bootstrap/owner/scope/CLI四pin不变 | `0d267f93be59c9e2f9e3516d55fc9850377e298e1bb4c7268ae3084c7092eb56` |
| `run_maintenance007.py` | dryrun先于ingest；单次intent与UNKNOWN对账 | `85a71d45e30eee545b8eb3ace7e55cf802daca626f1338eae0195dd4d20523bd` |
| `collect_maintenance007_r2.py` | 固定007/实际ingest范围，只读并保全LONG | `bf233ee5e16dfc0076da9d559a399cf3acdcbf6ab44e821deca7d6a114c3e7d1` |

完整运行包、Cloud闭包、差异、调用器和测试证据在`DELIVERY_INDEX.json`逐件绑定；`READBACK.json`证明本地全文读回。恢复边界见`ROLLBACK.md`。仅本地暂存完成，未声称Hub已暂存。

## 有限测试及反例

2026-10-09北京时间11:56完成三组隔离回归，解释器Python3.13.3：

- 8项Cloud固定测试：原006路径精确重现与修复、合法~命名、危险路径拒绝、Microsoft发布者/catalog/member/ACL拒例、漂移、资源cleanup和异常保全。Windows API是fixture替身，不是原生调用。
- 15项dispatcher/任务身份检查：合法v7与不变snapshot分流；v3/v6及非字符串合同拒绝；错006task/改guard必须在claim前拒绝。
- 10项publisher隔离用例：控制成功、busy、generation缺失、两锁冲突、canonical/staging漂移、未合格review、半发布崩溃重入、已命名包重放去重。没有执行真实发布。
- 15项runner/collector测试：独核/hash/fresh/idle/上一dryrun/generation、单次UNKNOWN拒重派、错误回执、只读DB、原生诊断原字节及范围约束。
- 13项collector-R2测试：17件256KiB仅读16件共4194304B，第17件预读前拒绝；不足剩余bytes、错误size/hash、解析失败计费、TOCTOU增长、hardlink/symlink拒绝及去重。

以上为61项测试/检查的不同口径总和，不计经济成果。进程/网络/Windows DLL与范围外写入均由测试guard阻断，未记录意外尝试。

首次Cloud测试有1项AST pin失败，原输出保存在`tests-evidence/first-attempt/`。定位为Python3.13默认AST序列化省略空字段，Cloud固定pin使用旧序列化；仅在自有测试harness作用域显式`show_empty=True`后固定pin匹配，未改Cloud源码、测试或pin。闭包校验器首次遗漏旧/新Builder身份的允许变化，补入准确线程身份映射后通过；没有改变包或运行时。

## 下一接收及未获资格

请Main将本目录固定身份交Ampere完成适用包/007独核。Builder没有代签，也未核实Ampere已实际领取；本回证是供其接收的完整候选。Main应等待相应资格后才执行自己的发布，保留159及006旧证据。

调用器预期独核位于`review/results.json`及`review/maintenance-ingestion-160.json`，使用真实fullhash，禁止创建占位GO。后续仅由Main按原链执行；UNKNOWN必须先用收集器核实际commit，不得重新ingest。调用器固定Hub落点与同名`worker160-candidate`一致，不应以改路径绕过原pins。

本次未访问生产、未调用SSH、未发布、未claim/ingest、未调用模型、未新增经济结果；仅Git fetch读取Cloud固定交付。Main仓库两份未跟踪Harness候选未触碰。真实Windows加载与cached-offline信任结果、维护准入、付费资源和研究/实盘资格仍分别未由本构建证明。旧Hermes恢复LIMITED_CLOSED不重开。
