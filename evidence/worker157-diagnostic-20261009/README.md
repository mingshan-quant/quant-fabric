# Worker157真实采用与004诊断回证

记录：2026-10-09 09:24北京时间。源件保留各自UTC时间，不将本说明当作同一采样时刻。此为原PR9的现场集成增量，不是整批正式接受或经济成果。

## 已实际发生

- 09:05:19按原维护发布器发布Worker1.1.23.157；09:07已自然进入SYSTEM运行，generation `9cda48e8d3254ee9b1c4f593d64ae362`、PID13360。包SHA256 `a3090a23edf50207a1c7e39822386c9b14ffd2a6fe0f413f97964370a797f58e`，包manifest `f6d13a818e2501ed1310ebc7df32b61cafa12e85374c9c194edf329394c1b977`。72件中69件复用、3件改变，没有重装Freqtrade或手工重启工蜂。
- 独立核验覆盖固定维护候选、实际发布器、单次004输入及有界结果采集。原采集器预算先读后判的反例保留，R2在读前执行预算，17th拒读；不是放大预算换通过。
- 004由Mac集成调用原Hub维护入口登记，随后Worker自然领取/执行/回传：commit6551，claim6553，evidence6554，FAILED result6555。不得把本次Main触发冒称无人治理后继。原003及旧失败未重跑。
- 004完整原件见 [NATIVE004-6551-6555.json](worker157/NATIVE004-6551-6555.json)，SHA256 `39691f977c6cef5cf471b89903d5a05fa0f68144f2cf72eb7e0206f70edf234a`。内部5288B证据SHA256 `0d21e3394169302e04b1768a9b4765a51987b04c4ae46fc463124eb7835e952e`，真实157身份及claim/fence验证成立。

## 实际失败与责任

固定System32 PowerShell在 `FIXED_EXECUTABLE_NATIVE_CUSTODY` 失败：WinVerifyTrust返回 `0x800B0100 / TRUST_E_NOSIGNATURE`；FILE选择、离线策略和ABI尺寸已经落盘，`catalog_evaluated=false`。该结果仅证明本次FILE校验未找到签名，不能推出系统文件被篡改、catalog也无签名、Windows未登录或Tailscale不可用。未读EXE正文、未启动PowerShell查询，句柄关闭成功；私网/软件查询资格仍未获得。

原Cloud任务 `01a0fea2-92db-7268-a6ac-326d6661102f` 已接限定签名语义/路径返修；本机继续唯一集成，不与Cloud改同一实现。不关闭信任校验、不扩大任意执行、不原样重试004。下一固定候选需保留正确允许路径与应拒反例，经适用复核后才可另办维护验证。

## 其他增量与未完成

- 新批准治理限额仍为CNY1.60、一个会话、最多8物理请求、并发1、零自动重试，到北京时间10月10日08:00。已批准不等于费用硬限/机器grant生效。费用R4只获离线守卫限定技术GO，真实付费请求0、机器新分配0；CNY2.17/单请求的变更未获答复，不作授权。相关独核保存在 `resource-delta-review/r4/`。
- Hermes现役0.21.5保留。0.21.6候选的保留数据和R3/R4恢复各有适用验证，但本包所列技术原件不代生产启动资格。稍后PM/store增量另附原件，不回写本manifest冒充早已覆盖。
- 回收本批已验证且可再生的R23展开副本：同口径净2,707,132,416B；压缩恢复源、失败记录保留。这是一次局部回收，不是整项目净释放。原回证将集成方接收写成user accepted的歧义已追加纠正，未伪造Owner新批准。
- 新经济结果0；Hub限定Freqtrade2026.9已用，工蜂正式研究仍2026.8，D盘2026.9仍候选。Harness新安装、实盘优势、正式研究切换及无人经济后继未由本次证明。

## 完整性与接棒

`manifest.json`绑定29件原件，共171524B；其SHA256 `c66906d5bef7b2533a8cf2c108406658b7d2647c52fd5816e74d5db993b1eeef`。本README是索引，不替代原件。运行源码同步在 `runtime/worker/`，对应测试 `tests/test_signature_diagnostics.py`。Mac测试首次TMPDIR别名反例与改用真实 `/private/tmp` 的结果均保留，不改防护迎合测试。

Google01、Hub、Git、Obsidian和Dots实际消费应各看后续发布/读回收据；本文件创建不等于全部已同步，也不签署Hermes/Registry正式接受。已有08:31云盘对象仅覆盖前批，不能宣称包含本次004。
