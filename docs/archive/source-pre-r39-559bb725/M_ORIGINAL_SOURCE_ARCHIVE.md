# m 单次 daemon 与原 cron 的源码归档

本层补齐已有消费者的 Git 来源：完整 daemon `938615…71fa`、单 daemon 采用器 `140115…2ecf`、原 cron 包装器 `5625c3…86b7`。它们按冻结原字节归档；[来源清单](../evidence/m-original-source-forward.json)记录原作者与非作者 Source 审查的完整摘要引用。本 PR 不修改 Root、Windows、定时任务或账本，不证明生产采用、真实成本消费或后继完成。

m 是 `gen13 / r19ft921m` 的历史有限绑定，首窗 `2026-10-21T21:30:00Z`、截止 `23:00:00Z`。归档保留其原有限窗口及未知旧账；它不是未来授权模板，不替换 `runtime/hub/self_operating_daemon.py` 的 d92 默认源码。后续运行须由原有权程序取得有效决定、资源和新输入，不能重放该单次采用器。

完整 196774 B daemon 由仓内已冻结 d92 全件与单次 m 片段精确重建为 `938615d47d063f44cfeb30fb998a1223f6e33233ad644d80699b8ee601df71fa`，避免再存一份完整 daemon。原构造器 `628e17…6bd3` 和预算片段保留为原 Source；其绝对来源路径属于原构建现场，不能当作本 clone 中存在的材料。离线重建入口只做固定字节替换、整件校验和新外部文件写入，不导入 daemon 或签发授权：

```sh
python3 -I -B -S tools/source_build/owned_v2/rebuild_historical_m_daemon.py --root . --output /absolute/physical/parent/new-historical-m.py
python3 -I -B -S tools/validate_m_original_source.py
python3 -I -B -S tests/test_m_original_source_contract.py -v
python3 -I -B -S tests/test_m_source_constructor.py
python3 -I -B -S tests/test_m_source_adopter.py
python3 -I -B -S tests/test_m_cron_control.py
python3 -I -B -S tests/test_m_cron_readiness.py
```

测试保留原作者 130 项构造检查、19 项真实微型子进程方法、19 项采用器 tempFS 方法和 cron 的 9+12 方法。每个 CI 替换在[转换清单](../tests/source_fixtures/owned_v2/gen13_m/CI_ADAPTER_TRANSFORMS.json)声明；服务元数据、历史结果、预算合同和注册表均为显式合成输入。测试没有复制 Root 原始 journal、私有配置、实际签名或账本，也没有以这些合成输入证明当前资源、身份或授权。完整模块加载使用原 project/API import fixtures，标准库和函数 globals 来自实际完整源码。

原采用回证 `SINGLE_RESTART_RETURNED / HOLD / FIXED_PYTHON_EXECUTABLE` 保留；当时 exe 原值未留，为 UNKNOWN。Main 后续实际进程与 WAIT 观察属于另一回证，不能把原 HOLD 改成成功或据此重启。持续运行和研究消费读[02唯一当前](https://drive.google.com/file/d/1qsrLm6tpgKmN-vxbxAIKIu2fqib5U1bl/view)。原 SOP2.19 与未发布的 2.20 候选身份不变。
