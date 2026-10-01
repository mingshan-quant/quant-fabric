分布式量化协作组 local-01 工蜂包 V1.1.23.47

唯一后台 owner：QuantFabric WorkerHost local-01

安装目录：C:\quant-fabric\workers\local-01

首次接入：
1. 校验 Hub 正式 package 与 manifest SHA256 后解压到新的不可变 release 目录。
2. 使用既有本机受保护 bootstrap 材料写入 worker_config.local-01.json；公开 ZIP 不含 token。
3. 配置 hub_api_url 为 https://47.239.19.85:18080，并使用包内 cloud_hub_worker_ca.pem。
4. 执行 Install-WorkerHostScheduledTask.ps1 -NodeId local-01 -ConfigPath <受保护配置路径> -StartNow。

运行契约：
- Task Scheduler 只监督前台 WorkerHost，不监督会立即退出的 wrapper。
- WorkerHost 以前台子进程方式监督 worker，子进程退出后有界退避恢复。
- AtStartup 与 AtLogOn 只用于主机恢复；无 5 分钟重复触发。
- MultipleInstances=IgnoreNew；worker 同时持有单实例文件锁。
- 正常任务、result、evidence 提交完成前不执行版本 handoff。
- 新版本先进入不可变 release 目录，再原子切换 active_worker_release.json。
- Hub 以实际 runtime source hash、package manifest 和 runtime generation 验证身份。
- 首次 HTTPS 注册以 bootstrap 凭据完成后，Worker 自动请求随机 node-bound 凭据、原子写入本机受保护配置并重新注册；此流程不经 task claim。
- bootstrap 凭据只允许在 pinned HTTPS 上传输，不能领取任务；随机 node-bound 凭据成功注册后才可进入 heartbeat、poll 和 claim。
- Hub 会在首个 canonical node-bound 注册后仅创建一个非交易 smoke canary；其 result 与 evidence 是恢复验收，不是交易或研究任务。
- 旧 Worker、Restart 和 Watchdog 计划任务由唯一安装器审计并退役。

调试：
- start_local_01.ps1 -Mode foreground
- background 模式统一委托 WorkerHost，不再直接 Start-Process worker。

交易边界：
- 本包不携带交易 API key。
- 自更新、连续性 canary 与启动治理检查均为工程任务。
- 不因包升级启动 forward dry-run、live_small 或真实交易。
