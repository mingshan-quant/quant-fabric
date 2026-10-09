# Worker161 / ACL诊断008固定候选

本次为构建者交付，不是独立签署。状态：**BUILT_TESTED_PENDING_INDEPENDENT_REVIEW_NOT_PUBLISHED**。Ampere承担适用源码/包/008独核，Main唯一发布及现场派发；本目录未托管Hub，未运行publisher或ingestion。

## 固定来源与最小改动

通过`git diff-tree`确认实际metadata文件为`evidence/windows-acl-diagnostic-r6-20261009/delivery-definition.json`，不是猜测的manifest路径。

- Cloud payload：`f308c919b1bdff287ee274eeeb0ec4d7358b33be`
- Cloud metadata：`1e20c4d54fcab10ee9e9560729135fdbb9be8f81`
- delivery-definition SHA256：`551f3978ed1cd0c1ae5ec51920aaa0751656583f0bcd602bf2de55325df5d411`
- 闭包17件207308B逐件大小/SHA吻合。

完整运行包72件，69件与冻结160字节一致。仅custody采用Cloud精确源码`916d8245541c3f430faa6138c15a449dbb308153da370caeb82effc159c8b1ef`；client仅161版本/v8路由；160现役private helper仅v7/007升代v8/008。Cloud历史helper `5ce13...`仅作为来源保存和差异对照，不进入运行包，未把17件整体覆盖到Worker。

ACL诊断新增实际held对象、stage、原生返回语义、owner SID及首个拒绝ACE的有界观察；`validate_acl`、TRUSTED/WRITE常量、catalog命名、离线签名/member与原cleanup政策保持。诊断不能授权执行。Builder AST检查曾误写方法名`_open_catalog`，实际为`_hold_catalog`；已修自有断言并保留`BUILDER_PRECHECK_CORRECTION.json`，没有覆盖任何源hash或放宽判据。

## 核心全哈希

| 对象 | SHA256 |
| --- | --- |
| 161 ZIP，1461984B | `473f0f7e1ee3248a996969c773cefc17ee1817ff238c082e7829c760b3e19da3` |
| 161 manifest，99496B | `d96f1a8e309820cc04040bc6c324f0988d01812cae216d57aeb9aa1d178d8308` |
| publisher | `21413bb7e3c1ab7ff03378412003e427191d3ca3fc1f13e509949ed6267b8869` |
| client | `b506ef7ec975306e1fa44c6445478e7ca0b8d68368acd85fb312b29ba877ff0a` |
| private v8/008 helper | `ad4bc7d845ed06d65d5b7824c901c0e917fa386b985a3b5e9891ac24a846f094` |
| 唯一008 input | `88017815a19e712b9b01f0cfcdaa98934cfb2254b0f5a34bd59a6b00e4250ae3` |
| common | `b45956ceb3a7ce84885887f699e34f39810350910a76f17786af9b0f81144d7d` |
| runner | `68037486ccb062839954fa9d32701b7cb30571917c55732afa45b77a16ea2cee` |
| collector-R2 | `d560445956ff96e50cd54de899e6c602e060ed11f071d4f66fce3000aab89516` |

完整依赖见`DEPENDENCIES.json`，包含72件运行闭包及原测试复用件hash；完整交付每件size/SHA见`DELIVERY_INDEX.json`，最终读回见`READBACK.json`。核心字节从build首次生成后未改。

## 限定回归

2026-10-09北京时间12:45完成，Mac Python3.13.3；沿已验证AST空字段兼容harness，Cloud原测试未改。12项ACL诊断测试、15项typed身份检查、10项publisher隔离用例、15项invocation测试、13项collector预算测试全部通过，共65项不同类别检查。没有重跑全项目或现场007。

覆盖解析/原生错误与策略拒绝分离、真实parser的合成缓冲区、owner/ACE拒绝、inherit-only/deny/read-only控制、异常不掩盖原拒绝、cleanup、锁/CAS/generation/崩溃重入、008去重与UNKNOWN拒重派、collector在第17件读取前拒绝并保持4MiB预算。所有Windows API/transport仅fixture，没有原生Windows资格或真实模型调用。

## 唯一008、依赖与后继

`PREDECESSOR007_TO008.json`固定前件007的6644至6656捕获、SHA和`system_executable_untrusted_write_acl`失败，~命名已通过。008是新的零付费诊断，不重派007、不复用claim、不产生研究grant。快照003和旧任务不重新生成。

runner复用原scope/owner/bootstrap/CLI四个精确pin、独立review全哈希、fresh161/idle/generation及dryrun先于ingest。其固定Hub落点为同run的`worker161-candidate`。`review/results.json`和`review/maintenance-ingestion-161.json`须由适用独立者产生；Builder未创建占位GO。调用器期待`QUALIFIED_EXACT161_SINGLE_READONLY008_INPUT_VIA_ORIGINAL_BOOTSTRAP`，不冒写Hermes/Registry签署。

Main完成适用独核后统一Hub托管、原publisher及fresh008的一次办理；出站查询仍在原维护helper全部身份/custody资格后才可能执行，本构建没有查询。UNKNOWN只读收集器对账，不重新派发。恢复定义见`ROLLBACK.md`。

本次费用增量0、模型调用0、研究grant0、经济结果0；旧007失败及费用状态保持。未写Git工作树、未checkout/commit/push、未SSH、未动canonical packages、未安装/发布/claim。Ampere独审与现场结果单独接收，不由Builder预签。
