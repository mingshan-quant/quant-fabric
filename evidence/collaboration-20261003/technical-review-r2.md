# R2 限定复验实际结果

复验完成时间：2026-10-02T18:25:22Z。按最新要求立即保存并结束，不新增测试。R1 报告 `/tmp/qf-collab-receipt-review-20261003.md` 未覆盖、未修改，其原 Findings 保留。

## 结论

**已完成当前两文件的定向复验。四类 R1 具体反例的修正有效，但身份类仍复现一项反向缺失边界，不能宣布身份 fail-closed 已全部闭环。** 原文件测试 19/19 PASS，failures=0、errors=0；最终独立 harness 与 CLI 复验均完成，退出码为 0。该 harness 的成功表示预期观察结果被复现，并不表示所有实现行为合格。

用户告知代码已冻结 `37f2e72`。本复验未运行 Git、未独立核实该提交号；以下结论绑定实际读取文件的 SHA-256，不将提交号声称为已验证证据。

## 尚需处理的同类反例

**[P1] generation/runtime 身份缺失仅单向检查。**

位置：[tools/engineering_task_receipt.py:117](/Users/dengmingshan/Documents/阿里云分布式量化项目组/.codex-work/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r72-research-continuation-20261002/main-docs/tools/engineering_task_receipt.py:117)，相关范围第 117-121、135-140、153、179 行。

当 task 有 generation、result 缺 generation 时，已正确返回 UNKNOWN。反向输入却仍进入终态观察：task 完全没有 worker_generation，result 有合法的 32 位十六进制 worker_generation；双方 target/node、result_id、状态均匹配、历史完整。实测：

```text
task 缺 generation / result 有 generation
state = TERMINAL_RESULT_OBSERVED_NOT_ACCEPTED
identity_binding_missing = false
CLI exit = 0
```

同样的反向缺失在 runtime_instance_id 上得到相同终态观察。原因是 `identities_missing |= bool(left and not right)` 未覆盖 right 有值、left 无值，无法建立双方绑定却报告 binding_missing=false。现有测试第 98-102 行只覆盖 task 有、result 缺的方向。

这是原身份类范围内的缺失反例，不是本次实际 Hub 失败结论，也不要求对“两边均未声明代次”的可选字段另创强制协议。最小建议：已出现的 generation/runtime 绑定任一侧不足时均应 UNKNOWN/非零，补充反向缺失测试。

## 四类定向复验

| 类别 | 实际结果 | 判定 |
| --- | --- | --- |
| 公开字段异常与不披露 | 嵌套 event/node/status、非法 evidence_id/target_node 均返回 UNKNOWN_PUBLIC_SCHEMA_INVALID；合成秘密标记未出现在回执；相关 CLI exit=3、stderr 为空 | 原反例关闭，未再出现 hashability 异常 |
| 目标、节点、结果 ID、代次 | 缺 node/target/result_id 返回 UNKNOWN；目标冲突、合法不同 result:SHA、generation 不一致返回冲突；task 有代次/result 缺代次返回 UNKNOWN | 原反例关闭；上述反向缺失仍未关闭 |
| 终态/结果映射 | completed/success、failed/failed、partial/partial 进入观察终态；三乘三矩阵其他六组全部冲突；cancelled/superseded/archived + success 返回 UNKNOWN；failed/success CLI exit=3 | 声明的三组映射按实现复验通过，不签 canonical 映射验收 |
| 截断历史 | 原合成账本 4096 字节预算返回 WINDOW、exit=3；16384 字节预算发现旧错误节点结果并返回冲突、exit=3 | 原窗口反例关闭，不再给 exit0 |

秘密测试只使用合成标记，没有访问或输出真实秘密；这不是任意输入下秘密不披露的形式化证明。

重复结果：完全相同结果仍去重为一条；同 result_id、不同 timestamp 保守冲突。测试已更名 `test_pure_function_determinism_not_restart_proof`，不再将纯函数确定性称为重启证明。未据此声称实际 admission/fence 重放已验完。

NaN、Infinity、-Infinity 均实测 parse_errors=1，`observe()` 返回 UNKNOWN_SOURCE_UNAVAILABLE_OR_CORRUPT，未再因这些常量在 digest 阶段异常退出。

## CLI 与实际窗口边界

12 个合成临时账本 CLI 案例已完成，包括合法基线、四类反例及身份缺失边界。合法基线 exit=0；缺 node、failed/success、嵌套公开字段、非法 target、截断窗口均 exit=3。反向 generation 缺失的 exit0 作为上面的未闭环发现保留。

仅模拟用户所述“窗口截断且 result 缺 generation”的结构：task 有 generation、result 缺 generation、历史截断，返回 UNKNOWN_IDENTITY_OR_STATUS_BINDING、exit=3、history_fully_examined=false。未读取实际生产结果或原始 Worker 证据，不能将该模拟当作生产验证。

所有最终独立关联测试都断言 `production_acceptance=false`、`economic_evidence_created=false`、`current_execution_validity_verified=false`。不要求新增 TTL 测试，不声称窗口有效期或原 fence 已核实，不自签 Hermes/canonical/生产验收。

## 版本与执行边界

最终完整复验前后两个文件哈希一致：

```text
tools/engineering_task_receipt.py
86c9058703e70ca181024709ce1ea8028c12f8e16ac9709ef5ca17ab3bc5bd4a
tests/test_engineering_task_receipt.py
b0968bef2506fa8dac9ce8196612e48fb59017cd76b79e67fd8d765966c15e4d
```

执行使用 `python3 -I -B`，工作目录 `/tmp`，合成账本位于自动清理的临时目录；CPU 限额 20 秒、文件描述符上限 64、每个 CLI 超时 5 秒。harness 禁用 socket 创建；没有 SSH、外发、网络请求、Git 写操作、全库测试或生产修改。未写入被审阅文件或仓库字节码。

早期诊断 harness 对 UNKNOWN 分支直接读取不存在的诊断键，导致 harness 自身未完成；其错误未算为工具缺陷。随后使用可选键读取，完整重跑上述定向测试并核对前后文件哈希，最终运行正常结束。本报告以最终完整运行结果为准，不以早期未完成运行代替证据。

状态：限定 R2 复验已完成并保存；身份反向缺失发现未修复。未验证项目整体、真实 Hub/Worker、提交号、有效期、原 fence 或任何 canonical/经济验收。按用户要求，本轮到此结束。
