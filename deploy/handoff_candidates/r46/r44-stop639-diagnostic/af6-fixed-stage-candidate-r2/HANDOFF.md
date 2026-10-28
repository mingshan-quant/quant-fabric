# AF6 post-cold Main adapter R2 — default OFF

仅Main工具差额；Root735冷证不重跑，原738失败/CALL/source保留。未Root/W/实际安装启动。执行62、控制592与全部业务record/profile/原账不变。

`source/ordinary_stages.py`相对冻结AF6 R1仅三处：
1. `proof_bundle`核child `memory_bytes==768*1024**2`，与740原old/cold共同805306368一致；没有改变真实资源。Main driver AS672MiB、parent128MiB/noSwap/25%/32保持。
2. `zero_target`用已被P.record_row精确核为AF6-r2的`r['account_gate_scope']`三个字段environment/exchange/account_id编码，查本targetscope，不再保任何旧account literal。完整history/financial guards不变。
3. 安装暂存名为`native_runtime.r44-af6-r2-once.tmp`，保留旧AF5/R1名字原物，不清理/复用。

`source/driver.py`物理目录固定为`EVENT/R44_AF6_EXEC62_FIXED_NEXT_STAGES_R2`，MODE只认install/start/loaded/parent。driver内原AS672不改。`generate_fixed.generate`入口也只认这四后续phase，prepare/cold在任何生成IO前拒绝；原六源/schema/proof/receipt验证完整保留，重新固定两个变化source的templatepins。

context/prepare/probe_adapter/original_prepare_483c/original_adopt/original_cold全部逐字同R1。context的旧STAGE变量只声明、无任何读取；本次不改该原件，物理执行目录实际由driver.STAGE决定。原PROBE/原ADOPTION/原work目标路径不变。原OnceNativeStart完整AST及原N构造注入不变。

采用清单：独审→Main新R2物理目录stage六source+SDK及新生成driver（不覆盖旧R1）→从原Main已核真实输入复用actual-controller原manifest/custody及718record/COMMITTED，复用actual history reference+735九冷证pins→`generate('install',actual,seal)`。只有实际安装成功读回receipt后再逐次generate start/loaded/parent，不预填未来回执。所有未填MODE/SEAL/record模板仍None，缺证拒。Main需重新核当前冷proof有效期；R2不刷新任何旧时刻/TTL。过去无副作用不等于重跑旧source，只有新R2后续phase候选。

已知Main718 actual binding3279/f865ba5e78dfa6213451a582d769a2e31048b9fc8ade3c9b6dab4005fc1d04f4；COMMITTED11336/6a520c88a3812d1e2028ab6e98d3d5e4cd8f308503b67407dde74a3e37768b57。这里列原pin，不伪造两个原件bytes或新seal。740 old/cold参数原证存evidence，仅本机对照不入运行6source。

测试实际135/135，0skip：
```
python3 -B -I tests/test_r2_contract.py       # 10
python3 -B -I tests/test_af6_candidate.py     # 30
python3 -B -I run_regressions.py             # 95
```
原125复用时只更新合成cap768、传入已核r2 scope结构，以及生成器改为install输出/拒prepare-cold的预期；未删原安全断言。新增实际740正例、其它cap拒绝、原Main/parent帽不变、同r2初始化拒、缺scope拒、旧scope不误认为新target、最小三处源码同一性。prepare/cold/旧helper字节同核。没有生产生成目录或实际调用。

actual_model/raw/fees UNKNOWN。仅SOURCE候选，Main独审/当前fresh proof/真实后续收据未由本机测试代签。
