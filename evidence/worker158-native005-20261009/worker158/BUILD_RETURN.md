# Worker158 / 单次005构建交付

北京时间2026-10-09 09:49；Builder 01a11dea-f0ee-7b30-b370-23d916676a2e。
状态：**候选已固定、局部回归通过；未独签、未发布、未派发、未获Windows原生资格。**
Main集成；Heisenberg负责新custody源码独核，适用独立者另核package/publisher与005原bootstrap限定资格。任一源码阻断未闭合时保持候选，不部署。

## 来源与最小差异
Cloud metadata bcc58e8dec33ecfc1d40c90643f27effe0efcf4e；
payload 95fdd5f6d38b3025997f16524e552430ba8f33d9；
namespace evidence/windows-catalog-custody-r3-20261009；
manifest 920756f0cd7005e333ce03ca71e87422a21f0ed6541f674275ecfb9809a74ab1。
Cloud完整11件/157355B已按清单核验，放本目录cloud，不代表独核通过。
基于157固定72件包，69件原封不动，无新增成员。仅：
- local_worker_client.py：版本157→158，私网contract v4→v5。
- qf_windows_private_maintenance.py：保留157的实际源，只把004/v4变为005/v5。
- qf_system_executable_custody.py：采用Cloud精确daad8f24af2c8e6a30cd3d63616b29dde7d889402df5735cffa9c6825e82c076。
Cloud附带旧v3/003 helper仅作比对，不进入新包。snapshot003模块不变，不发snapshot/003/004。旧157、原生004及失败历史未改。

## 固定构建
- zip：69db32095b5ede5eff291e45ca87c9f33da9c80a86904cc97876b656f7696400
- manifest：3ecddbfecb4901608696f40fed636d190c1f7c9418b4ec413ef378236ff7ba3e
- publisher：d0fef04f1128dfaf779cba51d589335815a0f5dd6ac69f71136b096368e14da4
- client source：ea728aaa94828d776b69158cd7cc44c3101121ff16637ff10d0f604b93eff164
- 唯一005 input：0a127d0568b3d0aa3141403571d94a3a8af7a8cfe582f3b84a9b59f6dc5afb31

publisher复用157已验逻辑，仅替换本次/前像精确身份及作用域文字；保持双锁、原canonical CAS、fresh157 idle/generation、逐步复查、原崩溃/重放处置。未执行真实publisher。
005 runner复用原bootstrap/owner/scope/CLI full pins、独立package review和单input review绑定；fresh158包/source/idle/generation、先dryrun再ingest、单次持久intent，UNKNOWN必须原canonical只读对账，禁止重派。
collector沿实际ingestcommit有界读固定005；使用已修R2读取前件数及字节预算：16件/4MiB，单件2MiB；保全LONG、原始projection与declared hash差异，不臆造旧metadata逆转换。
这只是可供Main使用的候选，不产生任何新研究资源或金融资格。

## 本次相称自测
- 新catalog17项Native API doubles：通过，0 DLL/PowerShell/网络。
- 新身份/route及拒绝15个断言：通过，旧v3/v4与错task拒绝，005正确分发只是mock。
- publisher10个选定隔离情景：正例、busy/generation、双锁、CAS/candidate漂移、中途崩溃恢复、未合格review拒绝、成功重放不重复写。其余157有效测试按索引复用，不全包重跑。
- 005调用器/收集器15项：全部通过；synthetic review只在自动清理的scratch，不是有效签署。
- collector预算13项：通过；17×256KiB只读16件/4194304B，不读取第17件。旧157超读4456448B缺陷证据保留。
- 真实bootstrap/SSH/Hub/Worker/模型/QQ调用均为0（本158构建范围）。无生产写入，无Main Git runtime改动。
测试语义、代码兼容、Windows native、生产采用各自分离。

## Main使用入口（本次未执行）
将独立者签定的精确本目录闭包放到Hub同层worker158之后，由Main核合法资格并操作：
1. publish_worker158.py --review-sha256 <独立review/results.json完整SHA256>
2. 等真实158加载且idle，独核 review/maintenance-ingestion-158.json（VERDICT见maintenance005_common.py）。
3. run_maintenance005.py --review-sha256 <005限定独核完整SHA256> 完成dryrun。
4. 同一review再加 --ingest，若已有intent/UNKNOWN必须停止并对账，不换身份。
5. collect_maintenance005_r2.py --intent-sha256 <真实ingest-005.intent.json SHA256>；UNKNOWN时只读增加 --reconcile-unknown。

本目录没有真实review/results.json、publication或ingest文件。005未派发。各脚本完整SHA在DELIVERY_INDEX.json；构建与测试原件在build.json、diff、tests-evidence、invocation-tests、collector-r2-tests。
构建不是独立签署，不帮自己的包签通过。Main/独立者实际接收状态待其回证。

