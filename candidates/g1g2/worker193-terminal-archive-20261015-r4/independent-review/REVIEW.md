# R3 -> R4 限定独核

裁决：**LIMITED_SOURCE_GO**。本次窄增量无未解决阻断；不是Windows实际资格、原件归档执行许可、运行恢复或整Mission签署。

## 固定身份

- DELIVERY_MANIFEST SHA256 `33402ca1a6bbe70988b31ce41339b2613dae96925786597afa9148ce21b667a9`，10个声明成员逐件核同。
- 执行器22485B，SHA256 `7a0a92893587a567d78d1e7f123dc5d1a0b9e21710a8aec0618f2c0501f6d05f`。
- 原R3执行器20695B/d9ab1c71...实际核同；gzip解出delta JSON后，按其prefix/replacement/suffix从原R3重建，与新脚本逐字节相等。不是重发或重审整个原包。

## 受影响结论

1. 第304—322行限定key确实不存在；None、空值、相对路径乃至有效显式路径都不能混入缺键分支。四个已知候选叶只作已知反例检查，不被宣称为真实/穷尽outbox。仅FileNotFoundError可保持未知；PermissionError不会被当作不存在。
2. 原同任务filename、顶层/payload/identity匹配、partial conflict original在无hold时的保护不变，并已在真实临时目录复验；原alias及扫描界限仍拒。无关7953/UNKNOWN原件保持字节不变，不要求结清。
3. 默认/原archive-original保持原强路径；缺键仍HOLD。两个新flag与原archive flag互斥；资格模式无rename/receipt写入。
4. 原proof/terminal/release/details、claim/gen、精确state SHA/shape/Dcopy、193 source/pointer、byte0锁、native handle/noReplace及immutable_receipt定义AST不变。execute仍保留全部相关调用、config/pointer重读及最后source CAS；无绕过Task查询、SDK/Provider导入或重启路径。
5. 新回执明确UNLOCATED_UNSETTLED_PRESERVED、original_outbox_roots=[]，ordinary release/settlement/runtime/restart/claim/send全部false。归档模型只移一次、回读后两receipt；重复因archive存在拒覆盖。config/pointer/Dcopy/source/锁/flush否定均拦在rename前。

独立21组受影响结果全部符合预期，详见AFFECTED_RESULTS.json。作者原11项及新9项日志复用、不再执行；不与独立21组相加冒充原生验收数量。真实目录扫描和显式OS模型已区分；details/native接口在模型中不作现场资格证明。全部测试只写independent-review夹具，未构造Native Windows、未调用Hub/QQ/Task/Provider。

扫描仍有界：限定分支最多四次调用原扫描器，每次4096项/32MiB/10秒；不是四叶合用10秒。原README未宣称共享上界，此事实不新增阻断，也不改写运行/费用边界。

## Main后续边界

Main可按原权限先核实际同身份--qualify-terminal-original；真实资格后是否请求同原件一次归档仍由Main办理。缺少未来成功归档receipt不阻塞本source GO。实际句柄共享/ACL、Windows rename/flush/readback、当前绑定及真实原件结果必须另取原生证据；本报告不预签。

原R3 HOLD、原Task E_ACCESSDENIED/查询不可用及权限边界保留，不要求补config、不猜cwd、不换查询路径。新195 rollback NO_GO继续独立成立。归档回执不得扩成outbox清空、普通release完成、重启/领取/发送许可或研究/预算grant。
