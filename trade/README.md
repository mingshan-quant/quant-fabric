# trade/ 执行

职责：Hub 执行器、风险内核、Freqtrade 配置与部署。执行器不是 AI，只接受 Mini 注册公钥签名（见 [producer/INTERFACE.md](../producer/INTERFACE.md)）、通过宪法检查的制品；跨家族审查在合入时完成，不是运行时要求。

谁能写：非施工家族签 GO 才能合入；钱路改动最严。

待迁入（会影响实盘运行路径，**本 PR 不动**，单独列出等 Codex 一起定迁移与切换方案）：
- `executor/`
- `runtime/hub/`、`runtime/api/`
- `deploy/`（含 systemd 与 Hermes）
- `third_party/freqtrade/`

迁移前提：Hub 上节点实际加载的路径、tag 与配置已读回；切换方案带预测卡，并有回滚步骤。
