# 有效期证据与候选补丁独立交叉复核

复核者：cleanup隔离席；未参与有效期原型/补丁施工。仅审本次冻结差额，2026-12-03 23:53 JST。

对象：`expiry_probe.py` SHA256 `ddffea47a6926d5e859906d9b14842e4852bfa9d86034b40e9b529efa93d537e`；`entry_deadline_candidate.patch` SHA256 `303855b799e67e3d3cdae6b1dcb29a8cb0d3d9f7e8d02e013456ed87e02ab3f1`；原源码冻结 `bf49c2d0289faf9b133043571f0c9f0e344c8a52`。

**结论：限域通过作为研究证据与待Main采用候选；不签生产GO。没有发现阻断证据入仓的反例。**

## 21项实质

- 原型在导入前核7个冻结文件SHA256；`validate_manifest` 与 `entry_deadline` 直接导入真实模块，其余方法从该冻结源码AST精确抽取，不是手写重实现。
- `EntryGuard.allow` 抽取保留其原函数体、原control JSON读取、实际 `entry_deadline` 与仓位policy导入；夹具省略构造器且用给定时钟，能证明此层准入截止的门禁行为，不能证明Worker/Root/交易所完整集成。
- `due` 检查真实纯函数的到期、72h、在仓/挂单分支。当前caller只传包expiry这点，我另读原 `consider` 两个调用点核同；原型本身没有执行整个 `consider`。
- 模型时效使用源码中的 `_STRATEGY` class body，冻结测试导出/时钟与pandas行；`IStrategy=object`，没有官方SDK。测试足以说明对应条件不发入场标志且原持时退出仍返回；不能扩充为真实模型、策略收益或实盘退出已验。
- 结果JSON是21/21；它未跑候选补丁后的整个监管器，因此只能写“原函数反例21/21”，不能写“补丁整链21/21”。已有review明确披露了这个界限。

## 补丁范围

补丁只新增 `entry_deadline` import，并在 `consider` 的初判与锁内fresh复判两处为LIVE传 `min(package.expires_at, admission.valid_until)`。DRYRUN维持原 `record.get('expires_at')`；不改原包、签名、准入原件或期限，不强平，不撤单，不改仓位规则。现有 `due` 先查持仓/开放普通订单，锁内仍复核；现有合格后继准备/实际账户/未决原单检查仍在原调用链。

该修订能对齐“入场已因更早准入到期被禁止，而空仓换包仍等待较晚包expiry”的反例；若某现场包两期限相同，则无此差额。现场5143的完整签包/准入未取到，不能把此候选强行认作它的已证原因。

## 合入与采用边界

作为 evidence-only PR附带 `.patch` 可以入仓；原Hub执行源码不由本次证据PR改动。Main在原写域施工后，需要针对真实LIVE记录、锁内复判、选中后继资格与SQL/config切换跑受影响回归，再依原必审协议采用；不要求重复未变部分或补宽泛测试。

共同仍有的最终反馈 `PENDING_RETRY` 交接问题与此两处deadline传参不是同一修复。它不阻断该证据入仓，也不能由此补丁顺带声称已解决。
