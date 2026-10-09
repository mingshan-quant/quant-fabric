# R6 LENGTH 窄诊断

结论：已证“思考用尽 completion 上限而没有裁决”，不是响应丢失、br 解码失败或 Provider 拒绝。推荐先修真正按目标选源，再将受控 thinking 配置绑定到新 stage；不重启旧 stage，不靠增加重试次数解决。

## 本次已证

已核 Main 非秘密原件 9087B / `73c48c1ca44d47b100c795b0b213e4aff8cd7e1329566385b7f4172c9dd7140d`。

- session `20261010_030237_fc09c7`，1 物理请求，HTTP200，表示层/协议均完整，terminal LENGTH。
- prompt 109622 = cached2176 + miss107446；completion16384 = reasoning_tokens16384；total126006，最终 content0B。
- wire431388B，thinking enabled / effort high / max_tokens16384。SDK 170B final_response 是未完成占位，不是模型决定。
- 原风险新增2228224微元，总6619136微元保留；busy已空不等于费用已清。旧 consumed stage、旧 UNKNOWN、原 failed/terminal 全不覆盖。

16,384 是一次 completion 总额度，不是“推理16k之外另有最终答案额度”。本次分项 usage 直接证明额度全部用于 reasoning。大而过宽的审阅范围是可改的输入负担，不据此声称409415B单独必然导致失败，也不把 bytes 当 token 数。

## 真正按目标选源

原 bound request409415B，SHA `e2e35c94c5613c3b1615cd6ddb66df991a2f442f2fcf2730733adb54c82134a7`，与实际 execution-start 一致。其中七源码361009B，其余48406B。

| 范围 | 完整直接源码 | 字节 |
|---|---|---:|
| historical-parent-source-epoch | supply.parent-r4 + publication |112801|
| historical-cashflow-replay | qf_research_cashflow + qf_native_execution_contract |44211|
| 两成熟目标并集 | 上述四件 |157012|
| 本次并未接受的 first-transport | current supply + material_projection + supply_migration |203997|

`cost_review_scope.py:246-250` 强制全七件；`:309-333` 全文装入；`:103,113,129,176,326,371,535` 又将全七件写进 criteria/manifest-controls/runtime/Main验证/prompt/决定/层回证。因此仅删 acceptance_targets 中的 first 或仅改变 prompt 标题，不会减掉这203997B。也不能只删三段正文却仍声称审过七件。

最小正确变化：保留七件作为固定 source catalog；按本 stage 的目标计算实际 reviewed subset，闭包/角色映射显式固定。所有上述 source_hashes 消费点同步绑定同一 subset，未审 first 不自动 PASS、更不获得接受。P0/P1/P2标准和 unresolved=>HELD 不变；适用性按真实目标说明，而不是降低检查标准。

注意 parent 的 `publication.py:12` 按原模块名导入 supply，应绑定 parent-r4 bytes，不能因同名偷换成 current supply。两件 parent 还导入 `research_development_supply_contract`：复用源24已固定的真实 contract/独验依据，若相应性质依赖其正文就补该必要原文；四件是“直接目标源码”，不是宣称所有必要依赖已经闭包。cashflow两件之间有明确本地依赖，未发现它们直接导入 first 三件。

仅作字节对照：保留全部旧48406B非源码，两成熟目标约205418B；parent161207B；cashflow92617B。它们不是已合法 prepared request，未重签范围、未计入待补公共依赖，也不是 token 预测。

## 有源 thinking 选择

已取实际声明 commit `f97608f178d1ffeca59860195ab7da295f7c8e5f` 的公开源码；chat helper SHA与现役九pin完全匹配。另两件 provider profile / reasoning_effort 的 commit来源及hash在本目录，尚未做Hub现役插件原字节比对，不能冒作现场runtime接受。

纯转换和原 guard 反例见 `PURE_COUNTEREXAMPLES.json`，7检查通过，未构造SDK：

| Hermes配置 | 该固定源映射 | 当前R6 guard |
|---|---|---|
| effort=high | enabled + high |接受|
| effort=low | enabled + low |拒绝 reasoning_profile|
| effort=medium | enabled + medium |拒绝；官方映射仍high，不是降档方案|
| 仅effort=none | enabled、无effort字段 |竟仍被当前默认high检查接受，不能用来关思考|
| enabled=false, effort=none | disabled、无effort字段 |拒绝 reasoning_profile|

原 SDK 的普通会话配置已支持低档及关闭，无需新Provider/client或重写SDK。关键是 R6 `native_governance_shared.py:64-70` 硬编码 high，`shared_peak_send.py:86` 锁死 enabled/high。Cloud应对**新固定stage**增加精确 reasoning profile 绑定，让构造参数与最终物理wire检查一致；旧stage仍按旧策略。关闭必须检查实际wire为disabled，不能默认缺字段即关闭，不能夹带high。

官方支持 low/high/max及关闭，medium映射high；low只能降低思考力度，不能保证最终输出额度。关闭可避免“全额度花在独立reasoning字段”这种形态，但不保证代码审查质量/非空结果，不能自动当合格裁决。[DeepSeek Thinking Mode](https://api-docs.deepseek.com/guides/thinking_mode/)

JSON object可减少格式失败，但不保证非空或不LENGTH。当前guard允许json_object，固定provider明确不支持json_schema。不要凭空传SDK构造参数；沿实际已支持的请求参数路径绑定json_object，再保留本地严格决定schema/hash/层验证。[DeepSeek JSON Output](https://api-docs.deepseek.com/guides/json_mode/)

## 推荐顺序与最小写面

1. **先做scope选择修复，保持必要源码全文。** 若Main优先最短成熟闭环，cashflow44KB直接源码+其原始证据是最窄下一scope；parent另按真实112KB+必要contract闭包。也可先选四件并集的一次stage，减少调用数，但任务认知跨度仍较大。不是把同一全七件请求重复付费两遍。
2. 将确定性证据组织成小型逐检查witness：原件ref/hash、具体断言、实际测试/反例结果与源码位置。哈希/引用/精确算术/闭包由原pure validators验证；模型仍读需要判断的完整选定源码并给结构化P0/P1/P2决定。报告/摘要不能替代未审的必要源，不能把测试PASS转写Hermes接受。
3. **优先比较 role-scope + low**，仍保留16k整体上限；若Main选择独立确定性审查证据上的非思考裁决，应将这项方法/profile明确冻结并接受同样标准，不用失败后的隐藏fallback。未证明其审查质量前，不能声称配置调整确保成功。
4. 新stage沿原100共账显式预留，一次最多1物理请求，禁自动重试。旧 `cost-source-independent-review` 已耗；`task_ledger.py:266` 明确拒绝已耗stage。现役枚举/consume硬编码仍须Cloud做有限新stage接线，不能复用旧ID、清consumed或改旧账。新scope/criteria/runtime/permission/hash不得沿用旧签后bytes。

必要代码范围仅：`cost_review_scope.py` 的选源/控制/决定一致性；`native_governance_shared.py` 与 `shared_peak_send.py` 的新stage profile构造/最终wire精确匹配；`task_authority.py`、`ledger_recovery.py`、`task_ledger.py` 原机制中相应新stage枚举/单次预留/consume绑定。不是改七件业务源、不是改原签署者标准、更不是新调度平台。已有费用保全/同账恢复测试复用，仅补受影响反例。

同16k保守rectangle每新请求仍预留2.228224CNY，不因low/off、cache或短正文擅自打折。两个显式scope若各一次，新增上界4.456448，总保留上界11.075584；这只是共享风险算术，不是批准两次调用或实际账单。Provider usage不等于独立结算，不退本次风险。

## 后续核对字段与边界

本次prompt/completion/reasoning/cache分项、finish_reason、最终bytes、wire设置、session/request hash均已到。后续只需同口径记录这些字段并增加实际reasoning profile/response_format、选定source集合和作用域身份；余额变化/实际账单继续单列。immutable模型版本或fingerprint若原响应没有就写未知，不由model alias推断。

receipt的user content_bytes421142与preview409415+marker的直接字节算法并不相等，可能是采集编码口径；本轮未读私有wire正文，不能擅自归因为额外注入。该差异不影响已证usage耗尽机制，后续Main可按原采集函数澄清，不能用本地bytes推算实际token。

本目录只保存公开源码、非秘密元数据、纯反例和建议；无reasoning正文、无Hub调用、无Provider/SDK构造、无签署。最终接收者为原Cloud和Main，本轮不代发或重启任何阶段。
