# F2/F3 Offline Candidate Material

状态：COMPILED_LOCAL_MATERIAL_ONLY。实际编译完成时间 2026-10-10T20:37:03.315418+00:00 / 10月11日04:37:03 BJT。不是 Cloud catalog、任务、授权或经济结果。

## 直接交 Cloud 的素材

交付子目录：`scratch/material/`。9件payload共80411B，另有MANIFEST.json。
MANIFEST SHA256：`552c0943f371f1f79f2b8c655e02ad0a4904597c1b374111d0e75fe40f1310df`。

| 素材 | 文件SHA256 |
|---|---|
| F2.execution-contract.json | ea0262bf6955d3b13aeead4737809991ab2ef987f16c3f32bb2f98c795a76f57 |
| QFPriceMomentum168R1.py | 389117c14cbefe077dc79cea8d64a818f2de997bb0e61400c9c2848ab722dfd3 |
| F3.execution-contract.json | 4f29d08e12b732797e1d7cb3f353a83fda42146198068dc195f47b5d744894d3 |
| QFShockReversal168R1.py | 6191963149a964b501ae058b70788b5cc96dbd022dd20971b659a9e4348a3fc3 |

- F2：close lag1后的168h收益方向，组合回看169根。
- F3：close lag1的一小时收益，用排除当前样本的168根rolling-z，组合回看170根。
- 两者均为完整原`deterministic_hypothesis_dsl_v3`合同，不是仅自然语言模板。原F1的风险/禁用live-deploy-dry_run约束保留；新价格信号不声明informative/sidecar输入。
- 文件hash与语义hash不同。原DSL语义hash：F2 `f8dfcc9633325797b63db8b0e9d67e097b58808bc9bec5cfeeab36b12c63fa92`；F3 `ce075df70cc566b5e23ff6e52580f37043bdfb1101a47c1ed8e6140ace78f632`。
- `INPUT_MAPPING.json`绑定固定数据/成本来源、时点、列映射及缺项。`SOURCE_INDEX.json`记录原件和helper SHA；两个纯编译/静态可行性模块按原字节随包保留，未改Cloud源。
- 生成源码没有被import或执行；没有pandas/numpy/Freqtrade/SDK、数据行、收益、DB、Provider、dispatch。

## 实际检查范围

只执行原 `validate_execution_contract`、`render_strategy_source` 和 `reject_provably_impossible_entries`；另外从原interface AST读取root-key声明检查字段集合，不导入其依赖。
22项定向检查完成：15项PASS、7项预期拒绝。含两份合同零规范化漂移、重复生成同字节、源码语法/类/嵌入合同一致、240预热覆盖；拒绝解除live禁用、lag0、rolling baseline0、非法类名及abs<0不可能入场。
可行性结果只是`NOT_PROVEN_IMPOSSIBLE`，不证明实际有交易、获利或独立机制收益。没有信号/订单/现金流模拟。

OS实际为macOS sandbox-exec：网络入/出与fork拒绝，父目录写入拒绝，只允许本新目录下scratch写。进程清空环境，Python3.13.3 `-I -B`；Python audit进一步限制读取原件和模块/副作用。实际边界见VALIDATION.json。
首次因查询尚不存在的scratch目标被自检拒绝，尚无编译器import；ATTEMPT01.json和BOUNDARY_DIAGNOSIS.json原样保留。用同一未改沙箱证明scratch-only创建后，改查现存目标并在新子目录编译成功。不是放宽网络/生产边界。

## 原接口接续，不造授权

Cloud可将两份完整execution_contract和对应源码作为原流程的素材；先核包hash，不把本包直接当validate_catalog输入。
真实新policy/risk_limits尚未绑定，所以 `research_proposal_interface.strict_validate`、完整materializer和task gate **未调用**；不是已过新policy资格。必要max_lookback分别169/170，240是已有数据预热，不是伪造的新policy上限。
`hypothesis_execution_gate.validate_task`会进入`load_or_refresh`注册视图路径，故本轮不运行。
原catalog消费前由原Cloud按实际schema绑定真实新policy/template、规范父系或允许的新机制分类、语义去重、数据到新任务身份、完整成本/最新stress、issuer/grant/Registry/资源。parent、grant、task、issuer均未生成。
数据manifest仍是旧throttle12身份；复用数据字节必须走原允许的新绑定，不改旧manifest，也不把F2/F3伪挂为basis父系。
旧成本声明不直接充当最新双倍不利成本；资金费/计算/项目成本未知不填0。Host175与原资源producer由主线处理，本包不制造其通过证据。
这不是其他研究的新前置；开发样本仍为DEVELOPMENT_EXPOSED_NOT_INDEPENDENT_OOS，经济结果null。

## 只读核包

在`scratch/material/`：
```sh
jq -r '.files[] | "\(.sha256)  \(.path)"' MANIFEST.json | shasum -a 256 -c -
```

本机实际构建命令已保存在ACTUAL_BUILD.json；构建器create-only，现有输出拒绝重入，不需重跑。
构建器的OS自检只适用于本机macOS，不是Hub runner。Cloud复用的是已生成素材与原纯编译API；Linux应沿其既有隔离入口，不把本地诊断冒充Host/engine资格。
