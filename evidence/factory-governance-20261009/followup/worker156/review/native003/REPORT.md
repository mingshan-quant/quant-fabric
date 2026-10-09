# Native003 限定独立回证

固定原件 NATIVE003.json：141821B，SHA256 `98e8aaa320b1b0ea206f7900c4de2e2c300262787ea43a72b4a05b2582f0b7b4`；观察时点北京时间2026-10-09 08:12:07。未再次读取canonical或派任务。

- Snapshot：6506→6510领取/运行→6511证据→6512 success/completed；内部 `SNAPSHOT_OBSERVED_NOT_ACCEPTANCE`。18项metadata、3份原文73826B；scope_complete=false。Harness README/status均links=2，元数据保留、正文未打开，不能宣称材料齐备。保护正常生效，不应绕过hardlink防护。
- Private：6508→6513领取/运行→6514证据→6515 failed；内部 `PREFLIGHT_HELD`。固定系统PowerShell在 `FIXED_EXECUTABLE_NATIVE_CUSTODY` 阶段收到 `system_executable_offline_signature_rejected`，查询进程未启动。真实156运行已证，但private native资格未通过。
- 两件均对应156同一package/source/generation、Hub VERIFIED及lease_fence_match；原输入字段与已限定两input一致。结果details按真实JSON序列化可复算，结果/终态/evidence关联一致。此结论不是Hermes签署、Registry正式接受或Dots消费。

## 给原Cloud的具体反例

固定源码 `qf_system_executable_custody.py` 第166行将WinVerifyTrust所有非零返回压成offline_signature_rejected；本次没有HRESULT，无法区分信任链/离线资料/签名类型/文件完整性等原因。第177行cleanup失败也可能掩盖首次异常，属于应补覆盖的诊断边界，并非本次已发生。

建议保留首次签名返回的有符号值与十六进制HRESULT、verify/cleanup阶段、可安全取得的文件身份及已完成的custody校验；cleanup独立记录。禁止无条件放行、关掉保护或无证反复重跑003。补有效签名、签名缺失/损坏、离线信任资料不足、cleanup失败隔离反例，再按新固定身份办理适用native验证。原Cloud源码仍归原Cloud；本审阅不修改。

结果包装器仍给 `retry_or_escalate_by_rule` 和“public data unreachable”通用说明，与本次本地prelaunch失败不相符。Main应按诊断返修/条件等待处理；本原件不证明已自动误重试。

## 范围与读取器纠正

旧rowhash AssertionError按Main回报记录为读取器假设失败，非任务失败。outbox声明digest与投影digest分别保留，不能删光_v8后复算旧metadata已覆盖的任务投影。本人capture实际保存的是FileExistsError：采集脚本检查后发生改动，试图排他创建已存在报告，失败而未覆盖/写账；不伪造为本地保存了AssertionError堆栈。

Private未查询成功，因此当前Harness/Freqtrade/Tailscale安装与实际路径不能由它确认；snapshot内旧盘点不得升级为新现场事实。D盘预算、物理盘映射、持续吞吐未证；两件是维护任务，新增经济结果0。原证据文件大小仅为输出工件字节，不是总写入量或日产能。

下一接收者：Main协调原Cloud完成窄诊断返修。本回证只落本地review，未外发；后续实际领取由Main核。完整绑定及程序核验见results.json、finalize_native.py。旧包审阅和旧owner不变。
