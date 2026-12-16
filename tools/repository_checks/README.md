# 仓库检查

[路径清单](path_manifest.json) 登记源文件的职责、迁移状态及基线保护范围。[清单检查](path_manifest.py) 报告未登记路径、悬空条目、复查期限和待核对的无引用线索。归档前还要核实仓外消费者。

[基线门禁](baseline_gate.py) 核对受保护路径及本次变更的[声明](baselines/README.md)。新声明放在 `tools/repository_checks/baselines/`。既有记录保留提交时的文件名、测试路径和证据。复查时应回到原始提交核对。

工作流从受保护的基准提交读取门禁。兼容目录中的 `judge/` 由文件映射还原。记录格式检查通过后，效果和回放仍须独立复核。授权与实际执行以当前主线的 `AGENTS.md` 为准。
