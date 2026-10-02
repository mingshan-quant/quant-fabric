# R3 限定技术复验

结论：**本轮指定范围通过，R2 反向身份缺失发现已关闭。** 仅执行现成 20 项测试及 worker_generation、runtime_instance_id 两个反向缺失反例；未增加外围检查。原 R1/R2 报告未修改。

## 实际结果

- 现成测试：20/20 PASS，failures=0、errors=0。
- worker_generation：task 缺失、result 有合法值，返回 UNKNOWN_IDENTITY_OR_STATUS_BINDING，identity_binding_missing=true。
- runtime_instance_id：同样反向缺失，返回 UNKNOWN_IDENTITY_OR_STATUS_BINDING，identity_binding_missing=true。
- 两个反例均确认 production_acceptance=false、economic_evidence_created=false。
- 完整复验进程正常结束，exit=0；这是测试进程成功，不是工具对缺失身份返回 exit0。本轮未新增 CLI 测试。

修订代码位于 tools/engineering_task_receipt.py 第 121 行：`identities_missing |= bool(left) != bool(right)`；新增 `test_reverse_identity_missing` 位于 tests/test_engineering_task_receipt.py 第 104 行。

## 实际 SHA-256

目录：`/Users/dengmingshan/Documents/阿里云分布式量化项目组/.codex-work/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r72-research-continuation-20261002/main-docs`

```text
tools/engineering_task_receipt.py
ddf9c71d70aa6ea5b4228492f1c64c384c8950816cc2083f429d18d1eb531bcf
tests/test_engineering_task_receipt.py
6934579c9b16d02dab6a601f8bc34518e0be3c38faa9b4870aee5d02d275ca43
```

复验前后哈希一致。使用 python3 -I -B，从 /tmp 执行；合成关联输入，CPU 限额 15 秒、文件描述符上限 64，测试进程禁用 socket 创建。未修改两文件，没有全库复验、SSH、外发、生产访问或 Git 写操作。

本结论仅关闭指定技术反例，不是 Hermes/canonical/生产验收，不证明实际 Hub/Worker、窗口有效期、原 fence 或经济 Evidence。本轮限定复验完成并结束。
