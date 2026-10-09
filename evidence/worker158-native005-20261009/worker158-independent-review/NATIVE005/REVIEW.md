# NATIVE005 实际结果语义独核

## 结论

**固定回证内容与执行身份绑定通过；Windows原生custody资格仍为FAILED/HELD，不放行。**

外层结果不是成功：canonical `results`及任务终态均为`failed`；内层为`status_ok=false / PREFLIGHT_HELD / FIXED_EXECUTABLE_NATIVE_CUSTODY`，首因`system_executable_catalog_path_rejected`。证据已存储且producer attestation VERIFIED，只表示来源及内容绑定，不表示内部预检、私网或工程接受通过。

未重派005、未修改候选或生产、未运行模型/网络/付费调用。本次新增经济结果为0，不能把维护诊断当经济证据。既有源码/包限定技术GO不冒充此次原生资格通过，也不因本失败撤回不受影响的其他工程范围。

## 原件与实际运行

- Capture：`../../worker158/NATIVE005-6573-6592.json`，68677B，SHA256 `de8549e0c876d2cfcf8068a1227e82701ab12d153e50e50be739d266aa40cee9`。机器结果保存绝对路径。
- 原始UTF-8 report：7234B，SHA256 `0fddfe837f87066663bd3e254bc3ac45ad75bc6ff9056d831e54549c4189457a`。重新计算与index、上传回执一致；解析对象与原文一致。
- intent：`390a80d56c1ad0d9e737747e8f7f073fcdf92c7f5c049be17f6463ba0486ecb7`。本地intent、dryrun/ingest结果及capture绑定一致；dryrun/ingest成功不能代替任务成功。
- canonical 6行：6573 pending；6585同一事务的claimed/running；6586证据索引；6587结果failed及任务failed。**不是6次任务执行**。本采样范围只见1个claim、1份结果，result fence为`lease_fence_match`；不外推到采样之外的全历史。
- Worker1.1.23.158，SYSTEM SID `S-1-5-18`；PID7840来自capture的worker observation，generation `138ebb4dac1a4662a68186265c4148f5`与claim/原件/Hub来源绑定一致。结果后观测task和claim为空。
- 包hash `69db32095b5ede5eff291e45ca87c9f33da9c80a86904cc97876b656f7696400`、source `ea728aaa94828d776b69158cd7cc44c3101121ff16637ff10d0f604b93eff164`匹配已核158。manifest文件SHA `3ecddbfecb4901608696f40fed636d190c1f7c9418b4ec413ef378236ff7ba3e`与canonical JSON identity `4539576238cd536f4cbede526ae5855d73e5abab9de8a2fcdfc6284112beb98e`是不同口径；两者均已复算，不误报身份冲突。
- 北京时间10:07:08.145919 ingest commit；10:11:15.472592 claim；10:11:19.280013 report；10:11:25.840258任务failed；10:14:24.127839 capture。原UTC分别保留在机器结果和原件。

## 分阶段判读

| 阶段 | 原件事实 | 可以得出的结论 |
|---|---|---|
| EXE FILE trust | LONG -2146762496 / `0x800B0100`，CLOSE=0 | 精确NOSIGNATURE允许进入已核catalog备用路径；不是系统损坏证据 |
| catalog admin/hash | acquire、两次hash调用均BOOL非零；实际32字节member hash | 已从原held EXE执行catalog hash计算，不是仍停004旧FILE分支 |
| enum/info | 两者均BOOL非零，API exception=null | 找到了候选catalog context并成功取得info；不能说没有catalog |
| path predicate | `catalog_path_rejected`，path字段null | info返回后、hold catalog前被路径规则拒绝；真实返回路径未记录 |
| catalog trust | catalog FILE/member trust、identity/ACL/raw hash、hash_after均null | 未到达这些检查，不能断言可信/不可信或完整前后hash一致 |
| query | pid/start time null，query_process_started=false | 未启动PowerShell查询；不是查询已完成但无结果 |
| cleanup | EXE handles_closed=true，admin/context release=true，三处cleanup_errors空 | 本次已报告清理成功；不是故障原因，也不扩大成任意中断恢复通过 |

member hash为`aa8081b5700150d9bd06ac161f164b257f022b122f055b2707c64ec44b7517a1`，大写member tag一致。它是catalog成员hash，不是完整EXE原始SHA256；后者字段仍null。`content_read=true`的限定依据为`NATIVE_CATALOG_MEMBER_HASH_ONLY`，没有导出原始可执行内容。

hash尺寸探测的supplementary last_error=122伴随BOOL成功；源码并不把last error作为主返回，不能将其单独改判为本次首因。原始LONG、BOOL、附加last_error保持各自语义。

## 路径规则与ABI：确证/假说边界

**确证的诊断缺口：**固定custody `daad8f24…`第314行先执行`catalog_path(info.path)`，315行才赋`catalog["catalog_path"]`。因此任何该predicate失败都会丢掉当时返回的路径；null表示未写诊断，不表示API未返回路径。

当前predicate要求固定CatRoot子系统直属目录、规范字符串、总长<260、文件名只含ASCII字母/数字/下划线/横线/点、stem长度1..124且无连续点。8项纯字符串对照保存在`RESULTS.json`：普通同根名通过；同根含`~`、花括号、125字符stem和device前缀拒绝；错root、ADS及parent escape继续拒绝。前三类可满足一般Windows文件名的词法限制，但**这只是该白名单可能比实际安装目录命名更窄的反例，不证明这些名字实际存在或已签名，更不证明005返回了其中任何一种**。

ABI原件显示PTR8/LONG4/WCHAR2、TrustFile32、TrustData88、TrustCatalog72、CatalogInfo524，与源码x64尺寸断言一致；info调用也成功。当前没有可确认的结构大小ABI反例。未知返回路径仍可能涉及格式、长度、目录、文件名字符或解码；不能凭猜测认定ABI无误的全部细节或认定必然ABI错误。

**最小后继给Main/原Cloud：**先保留005失败和消耗；针对该固定源码补“验证前有界、可转义的API原返回路径/长度、规范化对照及精确拒绝predicate”诊断，原信任门不放宽。仅记录非秘密catalog元数据，不读凭据/额外目录；原始路径缺失无法从当前capture逆推。若得到真实路径后证实正常installed catalog只是表示形式未兼容，再按精确有证差异及正反例调整，不允许任意路径，不根据猜测签通过。该建议不是再次005派发、扩权或新诊断运行授权。

## 维护网络与后续责任

原件明确：`network_sandbox=NOT_CLAIMED_JOB_IS_PROCESS_CONTAINMENT_ONLY`；没有查询、Tailscale登录或外部连接，`private_channel_qualified=false`、`windows_tailscale_login_qualified=false`、channel NOT_TESTED。不能从WinTrust cache-only flags推全进程零网络沙箱已证明，也不能从本结果推Tailscale未安装、未登录或sshd故障；这些均**未测试**。

附带通用`next_action=retry_or_escalate_by_rule`和空failure_reason不覆盖准确first_cause，也不授权重派；两者应由消费者按原任务禁止盲重试的边界解释。本失败不构成成本消费者代码的前置，Main/原Cloud无依赖工作继续。

Main是本次结果接收者，源码诊断返修由Main交原Cloud原写面；本评审未向其发送网络消息，不宣称返修已领取。机器原件`RESULTS.json`及复核脚本`review_native005.py`可仅用已存本地文件重现结论，无需Windows或模型调用。
