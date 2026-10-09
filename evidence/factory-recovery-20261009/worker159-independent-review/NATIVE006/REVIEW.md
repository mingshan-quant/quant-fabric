# 006实际终态独立语义核验

## 结论
ACTUAL006_DIAGNOSTIC_EFFECTIVE_NATIVE_CUSTODY_HELD。

原链完成真实接收、领取和失败回传，新增诊断在Windows实际生效。
外层任务failed；内层PREFLIGHT_HELD，失败阶段FIXED_EXECUTABLE_NATIVE_CUSTODY。
不是安装失败、不是经济结果，也不是catalog信任/维护通道已通过。
未修改信任门或费用，未发布新包，未派发/重派任务，未安装或调用模型，未触碰Hermes HOME。

## 实际身份与时间
业务时间北京时间，原UTC保留于原件：
- ingest intent：2026-10-09 11:24:15.090848，原UTC03:24:15.090848。
- commit6622：11:26:06.927756；SHA256 ad7a7666fa94d57c58efccfbe9b1c6675b56fdf45f0db91e427dce52ffb6e1d4。
- runner RETURNED_CONFIRMED：11:26:08.455552；实际113.364704秒，未超120秒。
- claim/running commit6624：11:26:32.998154。
- 原报告created_at：11:26:34.179568。
- result/task failed commit6626：11:26:39.554260 / .554426。

同一claim=e405c581ed864c77b96af1cf513295b2，generation=f692f92935224062ad74f34632de9f50，Worker1.1.23.159。
Hub结果attestation=VERIFIED；package/source/generation及报告内claim/generation哈希互相匹配。规范化manifest身份与原始文件SHA口径不同，已按实际规范化算法复算一致。
本次限定6622–6626窗口只见一次pending、一次claim/running及一次failed，不把该窗口扩称全历史重复事件审计。lease_fencing_required=true；未修改lease或claim。

## 证据采集
独核先做有界只读观察，初次canonical尚为6621，保留该在途采样。后来Main明确委托单次原collector采集后，核固定common、collector及intent哈希，用原API venv、非优化Python执行原collector一次。
仅生成其原目录报告，不执行publisher、runner、ingest或安装。

原collector输出：NATIVE006-6622-6626.json，6 canonical rows / 1 report。
SHA256：8b59222f558b0ece08e8e15bd6613d7eba040ae062e2cd4e2698ead3de4f472f。
原Hub位置：本批worker159-candidate/NATIVE006-6622-6626.json。
本地同字节副本：本目录同名文件。

intent SHA256：7f6cba38fe960ae2afe72fbbb60b868aa78d280920093b2a9d971f8c15dda697。
8484B原报告SHA256：29836848c64e44a0f816ac459469b248259d8baa5c277f8865f0af5f53b22353。
已核报告内容hash、原始UTF-8、canonical入账身份、result/evidence绑定及本地005原件未变。没有把不可逆的declared projection hash重构为伪原件。

## 确证的拒绝原因
实际原生CatalogInfo返回完整152字符路径，没有截断：
```text
C:\WINDOWS\system32\CatRoot\{F750E6C3-38EE-11D1-85E5-00C04FC295EE}\Microsoft-Windows-Client-Features-Package~31bf3856ad364e35~amd64~~10.0.26100.9457.cat
```
UTF-16LE representation SHA256：
173f5cda81bbf645e0b330e76cd654b1ed7bb43f367f44fad18435b80fc6ce54。

全部通过：string、长度<260、无NUL、canonical spelling、精确installed subsystem父目录、无dot-dot。
唯一失败：filename_matches_original_cat_rule。
basename共85字符；原正则不允许的字符仅为波浪号~。已提取固定custody纯路径函数，用这份真实返回值复现同一拒绝；没有执行native或修改公式。这里的因果来自006真实路径，不是synthetic路径假设。
005没有捕获路径，仍保持UNKNOWN，不追溯把006路径写进005原件。

## Trust、ABI与cleanup边界
- FILE verify=0x800B0100/TRUST_E_NOSIGNATURE；FILE state close=0。
- catalog acquire/hash/enumerate/info均BOOL nonzero；首次hash的supplementary last_error=122不能覆盖成功BOOL，被原样保留。
- member hash=aa8081b5700150d9bd06ac161f164b257f022b122f055b2707c64ec44b7517a1。
- 原生ABI记录pointer8、LONG4、WCHAR2、CatalogInfo524；本次返回了结构化完整路径，没有证据把当前失败归咎ABI。
- catalog_path=null仍是验证后才赋值的旧字段；新observation已捕获实际路径。null不代表没有catalog。
- catalog_file_trust、catalog_member_trust、catalog身份/ACL和后续memberhash均未达到；catalog_evaluated=true只说明进入该分支，不说明信任通过。policy内初始catalog_evaluated=false也不能取代实际分支字段。
- handles_closed、admin_released、catalog_context_released均true；两级cleanup_errors为空。这是原件报告的释放结果，不宣称额外OS全量句柄检查。
- query_process_started=false、pid=null；未取得Tailscale/sshd登录、维护查询或远程通道资格。
- 报告通用next_action=retry_or_escalate_by_rule不是本次新的派发许可；原单次intent和003/004/005仍保留。

## 下一接收者与最小返修边界
Main接收本反例，原Cloud保持custody实现写面。应针对实际installed catalog文件命名规则处理这份~反例，并保留精确目录、原生来源、held handle、ACL、cache-only Microsoft/file/member trust及cleanup要求；不能用任意路径放行或仅允许~就签整体信任通过。
本独核不修改候选、不签未来任务。修复后先固定源码和相称正反例，实际资格沿Main原链另行办理。
当前经济增量0；费用未改、005未改。Main接收本报告不等于Cloud/Dots已领取，后者须真实回证。

