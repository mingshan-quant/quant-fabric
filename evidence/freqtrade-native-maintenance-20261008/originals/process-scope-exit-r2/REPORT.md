# ProcessScope/health R2 定向返修

状态：PASS_LOCAL_TARGETED_REPAIR_ONLY；待Hubble独核，不是Windows现场资格或生产采用。只修改原两模块及两份新测试，不改client/core/API/provider pins/VERSION/旧tests。

## 修复

1. bounded_process最后每个thread.join、thread.is_alive、stream.close以及scope.close fallback均捕获BaseException并到达metadata assembly。只记录首个适用异常对象；后续清理失败不覆盖该对象，也不允许成功返回。第一次取消发生在final join/stream close时同样附actual process_result。保留root returncode、timeout及已存在tree exit receipt。
2. ProcessScope.close立即把scope标为closed，包括CloseHandle失败时。launch在Popen之前拒绝closed/reused scope，Windows missing Job也提前拒绝；没有先spawn再补救。此为公开API顺序风险的fail-closed修复，不声称发生过真实Windows泄漏。

原接口 `require_tree_exit=True`、receipt schema和2秒清理预算不变。异常携带tree_exit_confirmed=true只说明已有退出观察，不代表本次函数成功返回；core仍必须走正常成功分支及其原验证。

## 原件与反例保全

R1源码按原字节保存在本目录preimages：
- qf_process_scope.py：e2ac242182acba49dd812235fa824f7005341389c1452f0ac6055aad4895c222
- qf_freqtrade_candidate_health.py：e5a2bda241ea1e9db0a51090a3f3e7d08cddcd2588173915587351e59987f9a1

Hubble原RETURN_TO_GALILEO_MAIN.md、independent_review.py、results.json、tests.log均未改，原路径/hash记录于本目录results.json。R1报告不回填成通过。

新断言对保全R1执行三项定向negative controls：原OSError/KeyboardInterrupt被final join覆盖、final join首次异常/取消丢metadata、closed-before-launch未在Popen前拒绝，均按预期失败。共2个断言失败子例、4个缺失metadata/异常类型不符子例；这是缺陷归因，不记成GO，也不是Windows现场执行。

## 验证

- tests/test_process_scope_exit.py：21项通过。
- tests/test_health_bounded_process_exit.py：22项通过。
- 合计43项、0 skip；较R1新增8项，覆盖上述问题及scope-close fallback、stream-close首次/二次异常、最终存活查询异常、POSIX closed与missing Job。
- 本轮未重跑旧health13或全库。新suite仍含3项真实POSIX检查，其余相关Win32行为为doubles。
- health中仅bounded_process函数AST变化；保留原源码/receipt证据，不导入API或运行FT引擎。
- git diff --check通过；无网络/生产任务、部署或签署。

## 新固定身份

- ProcessScope：25827740b11bd9bf08c5fec0059569a714e4f84501f4ee7cc8bf03d0efd1c326
- health：3d3d188505cb798fd65e8e4a8da1e15f6c23bd40dca0ad20293ee71a503ea07f
- process tests：1638c51783c1913c90ede121063cb96a83ff9aa9c81d93c5f3fd8df84d36b1d4
- bounded tests：2dcb59aa97902aa34e15b7bbc4c6ed04d5fabb53487e9d4c05351827764d1be5

Hypatia新provider pins由Main传递，本作者没有修改。新module必须经后继新包采用；当前144与旧冻结证据保持历史原样。未冒称OS沙箱、实测Windows或Hermes接受。

