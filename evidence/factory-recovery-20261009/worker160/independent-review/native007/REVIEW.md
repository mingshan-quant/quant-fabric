# 007真实终态限定独核

## 裁决

ACTUAL007_TILDE_FIX_EFFECTIVE_ACL_HELD_NO_NATIVE_QUALIFICATION。

外层failed，内层PREFLIGHT_HELD。R5的~命名修复已在真实Windows生效；
下一断点是system_executable_untrusted_write_acl。未取得原生维护或通道资格。
原始证据及语义闭合通过核验，不等于原生任务通过，不推翻此前限定源码GO。

## 固定原件

- Main collector：NATIVE007-6644-6656.json，88998B。
  SHA256：16e8b78ef5c9fe326718202525e81cfacb2045a9f46ae6bdeeb7ab66544315c0
- 原生报告：native-report.raw.json，8593B，按原UTF-8字节提取。
  SHA256：6a83d9de04f69e4dceab03b2332642b0e698a35a5ab64b477c0af31444ba0fb7
- terminal release原件：terminal-release.raw.json，1544B。
  SHA256：96cd23f5f7fe36076c86689d952cf3b82a50d0faf7ad5f265e2f3e9729f08447
- RESULTS.json：bb226fe11423fcc2ceb39bf76081b1d9b711d10beb7e4f3c2b7a036a38b01317

8条canonical行的原payload_json和projection SHA逐条核验；2份原报告与
evidence_index的大小/hash对应。declared payload hash保留，不伪造不可逆重构。
结果内诊断逐字段等于原报告；package/source/规范化manifest/claim/generation
与Hub VERIFIED attestation及固定独核绑定一致。所有断言可由同目录脚本复验。

## 唯一领取与失败

时间为北京时间，原UTC保留在原件：
- 6644：12:08:33.776271登记。
- 6652：12:11:33.356758，claimed/running共用一次claim事务。
- 6653：12:11:35.463535，原报告入账；报告created_at为12:11:34.083431。
- 6654：12:11:39.129629，唯一failed结果；任务同事务转failed。
- 6655：12:11:48.696980，terminal release证据。
- 6656：12:11:50.157850，沿原failed任务补释放记录。

claim=014e1353a8f542a5927fe197d11fda13；
generation=b18e66113bb14a09adcadf66b4b993f8；实际Worker1.1.23.160。
领取到结果5.772871秒；lease_fence_match，结果/释放共用同一result_id、
details_hash和attestation。范围内仅一次pending、一次claimed、一次running、
一次原结果；第二条failed是释放补记，不是重派或第二次执行。不扩称全历史审计。

## terminal release边界

release_id=4eb9e3b2fa31；current_task_released_result_evidence_truth已入账。
依据是已存在的failed结果和证据，不是超过600秒超时；age仅15.340134秒。
释放没有改成功、没有新claim，原件明确skip worker_state_reset。

collector的worker_observation仍带007/current_claim；timestamp为12:11:56，
last_seen为12:11:38。不能把canonical释放记录或can_claim_task=true解释成
Windows本地current_task已清空、子进程退出或新任务已领取。Hub报告本身也声明
无法检查本地子进程。这里验证的是终态释放原记录，不额外假签现场清空。

## 真正内层断点

同006的152字符catalog路径及member hash再次出现。v2全部路径predicate通过，
catalog_path已赋值，证明~规则不再阻断。FILE返回0x800B0100，CLOSE=0；
acquire/hash/enumerate/info BOOL均成功。补充last_error=122不覆盖成功BOOL。

按固定源码fe403e147143970af2abc9423f880278361ad445606f155937f0a9e1032d11dd
的控制流，_catalog_signature在_hold_catalog返回之前被ACL拒绝。
validate_acl的拒绝条件为解析出的allow ACE、非INHERIT_ONLY、mask与WRITE相交、
SID不在既定TRUSTED集合。该证据只定位拒绝谓词，不证明Windows权限确实异常，
也不证明拒绝是误报。实际失败对象、SID、ACE索引/flags/mask均未采集。

可能来自新catalog祖先/文件的首次ACL读取，或_hold_catalog末尾_check_held
对已持有对象（含原PowerShell祖先）的重校验，不能武断归为catalog文件本体。
catalog identity/ACL摘要/原始字节hash/FILE trust/MEMBER trust全部null；
member_hash_after=null；native_checks_returned_zero=false。后续信任尚未到达。
query pid=null、query_process_started=false。未执行维护查询或取得私有通道资格。

原件报告handles_closed/admin_released/catalog_context_released均true且无cleanup
错误；这是实际返回诊断，不是额外OS句柄普查。generic next_action不是重派许可。

## 下一原Cloud范围

交接见CLOUD_HANDOFF.md。只需补固定持有对象、首次读取/重校验阶段及拒绝ACE的
有界只读诊断，再据真实证据决定是否存在实现问题。不得猜SID放行、忽略ACL或
绕过Microsoft/catalog/member信任。007不重派；新的现场动作由Main另行统筹。

本独核未调用collector、未连接Hub、未派任务、未改生产/源码/信任门，Provider=0。
仅写本native007目录；Main原件和006原件读回hash未变。费用/治理仍无新签署。
