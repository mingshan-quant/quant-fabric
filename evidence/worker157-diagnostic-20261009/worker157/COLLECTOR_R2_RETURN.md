# Collector-r2: pre-read evidence budget repair

北京时间2026-10-09 09:11:48完成Builder离线验证。待Boole仅复验本差异；不是独立签署或原生资格。

## Defect and fixed boundary

来源：../worker157-independent-review/004-budget-reproducer.json，原件未改。
原collector collect_maintenance004.py保留，SHA256
56f2569ab7b9abda432622ec17285416326b2b1977c74dd33301fdb773406d9f。

17_unique_256KiB_reports：
- 原版实际17次读取、4,456,448B；第17次先读取再报small_report_budget_exceeded。
- r2实际16次读取、4,194,304B；第17件在内容读取前拒绝。
- 16件/4MiB总帽及2MiB单件帽均未提高。

新文件collect_maintenance004_r2.py：
1. 先校验件数、声明size的整数类型/单件上限和剩余总bytes，再允许内容读取。
2. 读取前预留size；hash不符、JSON解析失败等仍消耗预留预算，避免失败路径绕过总帽。预检失败可能保守占用预算，不返还以重读。
3. 本文件新增read_small_report：lstat与打开后fstat核实际大小/单链接普通文件及身份；O_NOFOLLOW，非缓冲读取严格至size，不做limit+1或EOF额外探测。
4. 读后核大小/身份/mtime/ctime/link及完整hash。文件在检查间增长不会造成超预算内容读取；变化按失配报告。
5. 去重、LONG原文与失败状态保留。selected_rows、first_ingestion、collect、main经AST核对原封不动。
6. 不改common、runner、包、manifest、payload、评价判据或原冻结；没有派发004。

## Tests and preserved failure

test_collector_r2.py，13项通过：
17件原反例、未耗尽bytes时件数帽、剩余bytes不足、0剩余bytes、虚报size、非法size/单件超限、hash失败扣账、解析失败扣账、打开前增长、读取中增长、重复及LONG原文、路径/hardlink/symlink防护、其他函数AST不变。

collector-r2-tests/summary.json与output.txt为最终结果。
attempt1-*保留首次测试失败：第三fixture声明200B但最小JSON203B，测试在构造阶段失败；仅把fixture设为300B，仍大于剩余100B，运行collector-r2未因此改动。
测试全为本机临时文件/模拟；SSH、Hub读取/写入、模型与派发均0。未调用真实collector main。

## Main / Boole handoff

请Boole按COLLECTOR_R2_INDEX.json中固定源与反例复验预算差异；004准入及runner独核保持各自责任。
接受后Main将新脚本放到原Hub worker157目录，替代命令中的脚本名，不覆盖旧版：
```sh
/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python -B collect_maintenance004_r2.py --intent-sha256 FULL_ACTUAL_INGEST_INTENT_SHA256
```
只有结果unknown时沿原限定只读对账加--reconcile-unknown，绝不由collector重派。
main/result输出命名保持原NATIVE004范围。已有同范围原件不覆盖；如原件已存在则报告EXISTING_CAPTURE_PRESERVED，不能把旧原件冒作r2新采集。
当前生产157已采用09:07、004未派发是Main提供的状态，本轮未联网另行核验。

本追加仅本机工件，未向GitHub、Google、Cloud或Hub外发；供Main转原Boole差异复核。COLLECTOR_R2_INDEX.json另封新工件及旧身份，不改既有索引。

