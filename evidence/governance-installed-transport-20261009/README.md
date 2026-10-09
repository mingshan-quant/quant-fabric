# 治理R4真实安装隔离验证与timeout反例

2026-10-09北京时间09:48接收。此为原批准1.60元治理的零付费工程资格补证，不新建业务会话或资源分配。

独立核验者Lorentz未参与Cloud R4实现。实际Hub现役0.21.5的Python3.11.15、OpenAI2.24.0、HTTPX0.28.1运行9个假Provider用例通过；另一次零网络、无秘密、独立HOME的真实AIAgent构造/请求整形通过。完整原件与加载身份见REPORT.md、RESULTS.json及manifest，不能把fake transport次数当实际模型请求。

发现确定反例：实际stream请求的connect/read/write/pool为30/600/1800/30秒，超过R4原420秒限额；只改client.timeout未控制Hermes流式请求的覆盖路径。本例没有生产秘密/真实业务state。Main随后只读生产config中适用的两个非秘密数值字段，二者均不存在，详见PRODUCTION_CONFIG_TIMEOUT_READ.json；不据此假造已实际付费发送或最终生产wire。

原Cloud已经接收限定返修：沿其SDK支持接口绑定最终请求超时，保留原上限，不修改全局生产配置、不调大guard，不重跑已通过的无关范围。原批准仍为1.60元；全上下文峰值保守预留2.162688元仍超帽，2.17元修改未批准，两个未来资格pin保持null。解决timeout也不能自动变成可付费、Hermes签署、Registry消费或新研究预算。

本清单固定19件310183B，manifest SHA256 `6a5028247c2a0f2638917cf3d01cc5b5a23cf373d35741b01f260b502b1199bd`。EVIDENCE_INDEX保留完整Hub私有审阅索引；其中未入本包的合成SQLite、私有stdout/stderr及重复依赖不冒称已导出。固定Cloud源码依赖从commit `60b6234d837f01493030556a6b1dc3581b5c3898` 的 `evidence/governance-send-once-r4-20261009` 取得，manifest `766b2d1fbcdb31adcb6b6c1bcf603085c25c407dde440260ef69f83b92a056ad`。不重传安装环境或生产数据。

Hub原件目录：`/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/factory-governance-sop219-20261009/governance-installed-transport-review/`。本机保存与Git发布不代Google、Obsidian或Dots已经消费；由原发布链分别办理。Main已接收本反例，后继代码由原Cloud任务承担。
