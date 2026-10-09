# Worker157 固定包限定独审

结论：`QUALIFIED_FIXED_WORKER_MAINTENANCE_CANDIDATE`。未发现本次限定差异中的阻断问题；这只支持固定157只读维护候选的source/package/publisher资格，不是Windows原生签名资格、私网搭通、Hermes/Registry研究接受或实际发布回证。

## 独核身份与范围

- package `a3090a23edf50207a1c7e39822386c9b14ffd2a6fe0f413f97964370a797f58e`
- manifest `f6d13a818e2501ed1310ebc7df32b61cafa12e85374c9c194edf329394c1b977`
- publisher `828b57501b3d6ef7abefebe31315a053e5fa03f247ed81c446c2db683e9ffc9a`
- client source `29420fa931ba3ce470771567e26ec030019efc4ec15668f101681276f102da42`
- Cloud固定manifest `6bf2de23a6f83261cc6b40f9bc1df6257597f22b603dd5de844a2e695bab2891`，metadata `aa8503434c285cd9eddc09ecf7cec4f324af9daa`、payload `94774aa73f5d640bf8eb246d9e78ea206644cb93`。本地留存11件共136780B逐项hash/bytes匹配；本轮未联网重取Cloud/Git。
- helper `1c552c292501da0de22b442829e04fdf8e6a17974ed5caea4ee27bb468d372cc`在Cloud留存、ZIP和runtime复制中完全一致。
- private004/v4 payload `eb57e425144f73e3e89728a2940e1cf63e3586859c0a989bc3ef3593f3ef61e2`，固定任务 `qf-ft-upgrade-capacity-20261007-windows-private-preflight-004`、合同 `qf-windows-private-preflight-20261009-v4`、local-01、1.1.23.157、priority30、六个literal-true保护。

## 差异通过

156与157包均72成员、CRC和manifest逐项bytes/hash匹配，无重复/大小写别名/路径逃逸/符号链接成员；同名69件逐字未变，仅以下三件改变。整个Worker没有重新总审；已有156资格只作为前像来源，不代本轮负例。

1. `local_worker_client.py`仅156→157版本及private-v3→v4路由；unknown、旧合同不得回落legacy。snapshot-v3原路由保留。
2. `qf_windows_private_maintenance.py`相对于Cloud件仅003→004、v3→v4；相对于156仅这两处及拒绝异常携带诊断字典。原固定query脚本、no-model/no-login/no-install、原claim/generation/manifest/source门槛未扩大。
3. `qf_system_executable_custody.py`仅Cloud诊断增量：WinVerifyTrust LONG原返回码、补充last-error、ABI/policy/cleanup信息；只有LONG==0及Microsoft发布者才通过。拒绝不启动query，不读取拒绝可执行体正文；第一异常不被close异常覆盖，失败close保留负证。真实Windows错误根因本轮未测。

snapshot003源hash `9517eed02a6fcaec79e5e9ad44c8d34115d4362bf9d2127edaafe6419e027e89`及manifest scope与156完全一致；157构建无snapshot003新payload。本轮未派任何任务，不将其旧completed反复重跑。

## Publisher通过与恢复限制

相对已资格156 publisher，AST去除明确身份常量/名字变化后控制流完全相等。review/results.json确切hash和四项身份、source_scope、blocking、非研究授权检查在真实代码60–67行；本独审文件可由Main按hash复制到该位置，旁线未代填candidate目录。

68–70行双合作锁仍在；fresh检查156源、idle、启动owner、非未来/陈旧heartbeat及同generation，多个阶段再次检查；85/95/97/114/120/124行前像/当前hash门槛保留；115行named硬链接原子no-replace；122行ZIP先换、126行manifest最后换；80–83行成功重放核named存在/单链接/hash，不重复切换。

独立运行27场景覆盖：idle/stale/future/busy/generation/owner/source、双锁占用、前像和stage漂移、named竞态、source_scope假签、named缺失/外来/硬链重放、中断事务及收据失败。正向只在临时文件系统执行真实publisher函数，路径全部重定向，不是Hub发布。

- manifest替换前失败可沿同原事务重放恢复，不重建新事务。
- named创建后NAMED_STAGED收据落盘失败，自动重放拒绝；须Main原事务核原bytes、链接及收据后处理，不删锁/前像/强造完成。
- manifest已换后最终收据失败，同样明确拒绝自动重放；已落文件与正式receipt分别核。
- 所谓原CAS是合作双锁内fresh/hash比较，不是非合作写者的原子 compare-and-swap；非合作在最终检查后写入、全主机威胁、电源故障/目录fsync持久性不在本次已证范围。不得把限定通过升级为这些保证。

## 独立实测

2026-10-09T01:01:04.637937Z–01:01:05.316467Z，独审进程实际运行：47源码/隔离adapter测试、11路由场景、7新增合同身份/保护负例、27 publisher场景，全通过。测试复用固定测试源码/既有publisher simulator，但由独立审阅者重算输入、隔离执行并追加busy-generation及7类runtime负例，不复用builder pass/签署结论。

审阅线程`01a11dcf-f121-79f2-8166-215268873800`与builder `01a11dea-f0ee-7b30-b370-23d916676a2e`不同，未参与实现。审核进程audit拒绝network/native DLL/subprocess/越目录写；实际违规尝试均0。所有固定输入结束重核不变，scratch清空。

证据：`input-manifest.json`、`input-postcheck.json`、`package-comparison.json`、三份独立diff、`unit-output.txt`、`unit-summary.json`、`typed-cases.json`、`publisher-cases.json`、`test-summary.json`、`run_review.py`。

## 独立后续

本轮Main陈述的Hub暂存、156fresh idle/SYSTEM源正确为转交现场事实，旁线未SSH验证。Main真正publication仍需按原门槛复核当前preimage/generation/两锁及精确review hash，所有拒绝保持。本轮未部署、未切canonical、未派004、未调用模型或GUI外发。

004进入原maintenance-ingestion的精确输入技术资格单列`maintenance-ingestion-004.json`和`MAINTENANCE004.md`；不是publisher资格前置。Lorentz新runner/collector、现场dry-run/入账去重/claim/WinVerifyTrust实际返回和Windows资格留独立followup，不因其未完反复审本固定包。不能将source资格当保护豁免、历史003重跑、资源/研究grant或生产采用。
