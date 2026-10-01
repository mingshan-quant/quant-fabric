#!/usr/bin/env python3
import hashlib
import sys
from datetime import datetime, timezone
from pathlib import Path


out = Path(sys.argv[1])
content = f'''# LOCAL01_CODEBUDDY_TASK_CONTEXT_READY

生成时间 UTC: {datetime.now(timezone.utc).isoformat()}
接收者: local-01 CodeBuddy
唯一归口: 阿里云中枢 cloud-hub-01 / Hermes
当前拓扑: cloud-hub-01 -> local-01
local-02: 仅 append-only 审计历史，不得启动、注册、领取任务或进入日报当前阻断面

## 唯一剩余 P0

`SYSTEM_WORKERHOST_ADMIN_UAC_AND_UNATTENDED_BOOT_PROOF`

Hub 已证明 local-01 当前在线、身份匹配、可 claim、TLS 与 node-bound credential 正常；剩余事项是一次管理员 UAC 操作，建立唯一 SYSTEM WorkerHost，并证明注销、无人登录和重启后的自动恢复。当前观察到的 startup owner 为 `task_scheduler_worker_host`，但 durable supervisor proof 仍为 `SUPERVISOR_PROOF_PENDING`。

## 禁止重复动作

- 不重新安装 V1.1.23.47 package。
- 不旋转 credential，不替换 CA，不修改 API endpoint。
- 不创建第二个 WorkerHost，不保留 USER_STARTUP_FALLBACK 作为并行 owner。
- 不发研究任务，不重跑失败 governance canary，待本项完成后由 Hub 自然发出唯一 supervisor-proof canary。
- 不触发交易、forward dry-run、live_small 或实盘。

## 当前唯一身份

- worker_version: `1.1.23.47`
- package ZIP SHA256: `fde88a733c4873ff3386b653834cea3930c830f221be6908704594d9ed4e172b`
- source SHA256: `c8079df3535cc58f05fa979458d48aa58ba5d84c8a08d403e8fc31fe378f4858`
- manifest identity: `207163be0ca4136a75210173b3cb7c8d1e0e960e85d6a50908f68cc5fe8da5ba`
- TLS CA SHA256: `a2505b71aac3eaf562e59c25b208ea0df7927f83286ec6257d8852f096803c11`
- startup owner target: `SYSTEM WorkerHost / Task Scheduler`

## 一次 UAC 操作要求

使用发布目录中的 `Install-WorkerHostScheduledTask.ps1` 或等价的正式安装入口，以管理员权限一次执行，要求：

1. Task Scheduler Principal 为 `SYSTEM`，LogonType 为 service account，RunLevel 为 highest。
2. 触发器为启动时；删除或禁用同名旧 USER_STARTUP_FALLBACK 与重复登录触发入口。
3. 只保留一个 WorkerHost PID 与一个实例锁；不得创建 5 分钟周期重启。
4. 保持现有 package/source/manifest/credential，不打印任何 secret。
5. 回证 task XML/hash、Principal、Trigger、instance/PID、heartbeat、poll/claim 能力和重启/注销后的恢复结果。

## Hub 复验合同

Hub 将检查：

`SYSTEM WorkerHost -> V1.1.23.47 identity -> heartbeat -> poll -> claim -> handler -> result -> evidence -> canonical absorption -> lease continuity`

只有该链和 supervisor-proof canary 均 PASS，Hub 才会把双机终验从 `PARTIAL` 改为 `ACCEPTED`。此前保持 `verified_positive=0`、`forward_candidate=0`、`live_small=NOT_READY`。

## 非阻断信息

CodeBuddy 报告 local-01 Hermes 为 v0.19.1，Hub 无法直接读取 Windows 本机。该版本差异当前不阻断 Worker API、TLS、heartbeat 或自然调度；如需升级，请另行使用官方 tag、快照、doctor、QQ round-trip 与 rollback 证据，不要与本次 SYSTEM WorkerHost 操作混合。
'''
out.write_text(content, encoding="utf-8")
h = hashlib.sha256(content.encode("utf-8")).hexdigest()
print(f"path={out}\nbytes={out.stat().st_size}\nsha256={h}")
