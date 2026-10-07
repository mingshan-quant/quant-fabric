# G1 R2 AST兼容增量与现场回证窄审

日期：2026-10-07 UTC

## 裁决

有限GO：R2只修复已经由原现场确认的Python3.11/3.12 AST表示差异，未放松固定源码或方法语义身份。原数据端此次完整材料工程消费得到固定回证支持。不是正式runtime/Source24准入签署、独立OOS、策略回测、成交或收益结论。

R1的静态/小样本有限GO仍限原范围；它不追溯变成R1现场通过。R1现场exit2及未执行全量方法的失败保留。R2无需为本审查再跑现场。

## 固定身份和影响范围

- 仓库：aba415319ming/quant-fabric
- R2 payload：f514328c42ba35bd17f1c8d22ec1bcad53877352
- R2 metadata：9f3a2cd7eab9858d672ef25ba7e9b2ce8975d5f9
- 路径：evidence/g1-full-material-consumer-r2-20261007/
- manifest SHA256：0bd98c017a336f4164285fff3b27b64d72e94964d7cc30bcacb61427508acc7a
- 新consumer SHA256：0c62a8849d722e683b914728097bcc0a5a22bdd3066602228673dd42630a6a99
- 现场commit：7cdadd7b717cd6104cc787affb0ff394ddff0938
- 现场路径：evidence/onsite-integration-20261007/full-material-r2/attempt01-private-view/

本次直接取回6份必要R2文件、manifest及13份现场材料，共20份；Git blob均由实际UTF-8原字节独立重算匹配，未将本地多出的EOF换行冒作原件。完整24件/355760B清单由固定manifest给出；原现场probe在加载consumer前逐件核24件大小/SHA。14件runtime中13件沿用R1同大小/SHA，仅consumer改变。未另取全套不变源码、未重跑R1的25项或作者suite。

候选合同、输入job、七原件引用、原helper、费用/风险、参数均未改。完整rendered源码仍固定为8a4e72696b9ef3857bb7fda1ca3f7e567117a1006b80e99a51d40ccdce9f60de。

## AST增量独验

11项窄观察通过，包括以下正反边界：

1. 本地Python3.12.14原始六方法AST为294b00fb1772d5cf869fff5b3fb3553f543f6af21b098d9b389e6f9b49a7ad93；只从深拷贝删除空FunctionDef.type_params后为0119442470ef1042471c99e3db6d7e4d80eff26a488044cc4dc87976f4dde1a5
2. 模拟3.11缺该字段的AST，得到相同语义身份；这是本地表示模拟，实际3.11运行证据另来自原现场
3. 非空、None、tuple形式的type_params拒绝，未默认为空
4. 方法语义改变、未知新增AST字段、方法重排、重复方法均拒绝，未通过泛化删除字段来消除变化
5. 完整rendered源码增加注释等字节变化仍被源码pin拒绝
6. 输入AST在验证后不变；规范化副本从未编译。实际执行仍由原generated_methods/evaluate提取，提取返回的原始AST必须与同解释器诊断相等
7. 除已审查consume调用拼接和新增method_identity外，原有函数AST全部相同；旧数据/摘要/错误/父系边界未变

没有本地执行市场数据、生成方法、SDK或现场命令，没有修改生产实现或hash以适配测试。未发现本增量的阻断反例。

## 真实消费回证绑定

ONSITE_RUN.stdout的两条JSON与独立ACTUAL_ISOLATION、ACTUAL_CONSUMPTION逐对象完全相同。外层returncode0及systemd成功退出记录一致。时间为2026-10-07T03:04:55.385466Z，PID3612762、uid65534；consumer测得0.7826101258397102秒，systemd记录服务运行978ms。

七输入实际读取、运行前后原件hash/大小完全一致；现场CLOUD_DELIVERY_MANIFEST与已核Cloud manifest逐字节相同。八份original源码收据与manifest同pin。四份0600原件的临时只读副本合计114507B，逻辑路径/hash同原件；清理回证为4副本回收、0原件删除。没有把只读副本当成新数据或更改原权限的证据。

此次回证支持：

- futures9984、mark9984、funding1248原成员全部读取和校验
- 固定候选六方法在全futures/mark行执行，rows_lost=0
- 240预热后窗口/全特征有效行均9744
- futures_lag1、mark_lag1、basis_value有限行各9983；basis_compression、futures_direction各9982
- 预热/窗口后的入场标志long800、short106；此前raw为814/109。它们是生成方法的标志，包括当前volume门，不是成交次数、持仓数、独立机会或收益
- 实际Python3.11.15/pandas3.0.5/numpy2.4.6；现场原始AST及规范化语义AST均为011944…，完整rendered源码pin仍相同

本审查核回证关联与源码，不重新计算完整特征/信号向量；回证内五特征和四信号vector SHA保留于site-binding-results.json供原链使用。

## 实测隔离、配置意图和未证明项分层

同一实际进程记录8项全真：非root、独立netns、INET socket创建被拒、项目写被拒、configs不可列、ledgers不可列、root Hermes目录不可列、NoNewPrivs。probe源码与前后pin回证一致；只有全部通过才加载固定consumer。

RUN_INTENT声明30秒启动时限、512MiB、TasksMax16、CPUQuota100%、清空环境和只读bind等。它是启动配置意图，不单独证明所有live cap实际生效。

SYSTEMD_PROPERTIES在unit回收后读取，出现ExecMainPID0、inactive/dead、MemoryMax=infinity、PrivateNetwork=no等默认值，不能作运行时资源上限证明，也不能据它推翻同进程实际隔离观察。STOP return5明确unit已not loaded，不是consumer执行失败。没有为补cap再运行。

因此准确缺口仍是运行中cgroup/资源上限的独立读回；这不等于已观察到超限或本次工程结果无效，也不被本报告补写成通过。

## 不扩大解释

结果保持NOT_QUALIFIED、DEVELOPMENT_EXPOSED_NOT_INDEPENDENT_OOS、financial HELD、historical fees UNKNOWN。funding仅完整事件保留，未按持仓归属现金流；真实Freqtrade informative merge、正式父系/语义prior keys、原授权准入/资源接受仍未完成。无订单、PnL、Worker、Provider、001改写或002释放。

本审查未重跑数据或现场、不安装依赖、不加载凭据、不触碰此前停止的SDK R7动作。它只闭合AST兼容增量及这次已发生的工程消费证据。下一研究缺口不能由机械触发数或此技术GO替代。

附件：independent-ast-results.json、site-binding-results.json、github-fixed-readback.json、prior-representation-diagnosis.json。Git原件路径和完整SHA在readback中，报告不含原行情、请求正文或秘密。
