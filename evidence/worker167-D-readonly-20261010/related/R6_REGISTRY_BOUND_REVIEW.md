# Registry Next: Exact Bound And Forward Contract

结论：**凭现有本地固定源码及观察，不能证明最终三目标 stdout <=1,048,576B 且 state <=2,097,152B。不是已证超限，也不阻止普通stage材料准备。** 原CLI不存在可合法“预清掉已消费deliveries”以取得该保证的选项。若要消除当前晚读失败风险，应由原Cloud仅前向修R6 consumer捕获/读回/恢复，不重签、不重付费、不改Registry历史或旧reg。

## 固定源与实际余量

源：`cloud-cost-review-r6/tests/consumer-sources/canonical_delivery_registry.py`，
SHA256 `e2942c81be766ce56f1547e758338530669e7c74ffbf798df85e58c78cfa5aff`。
本次只读原副本及原观察，未import/运行Registry，未读大库，未造acceptance，未运行新测试。

既有 `REGISTRY_BOUND_OBSERVATION.json` 的程序算术：
- stdout-equivalent 1,036,674B，距1MiB余11,902B。
- 三目标敏感fixture 1,048,416B，余160B；这是敏感样本，不是实际最终三目标或保守上界。若测量仅为JSON编码而不含原print的末尾LF，实际还须计1B，不能默认忽略。
- state原件1,145,658B，距2MiB余951,494B；**该fixture没有给出最终state体积证明**。
- 上述为17:57:45 UTC观察，不是当前现场状态，不因此访问生产刷新。

## 现有去重/CLI到底能做什么

1. `acceptance_already_consumed:316-327` 以CANONICAL_ACCEPTED、true、相同acceptance SHA与delivery_identity跳过重复消费；`consume_acceptances:1043-1051` 已自动调用。它防重复追加，**不删除既有accepted行或缩小已投影集合**。
2. `append_event:567-596` 对event_id去重，mutable snapshot另按semantic_hash/path去重。这些也已自动执行；没有“再去重一次”即可腾出固定字节的保证。
3. `delivery_key:654-657` 和 `project:1184-1201` 按manifest_path+delivery_id（无path时identity）取latest。已有历史重复行已在这个投影层合并。不同path/ID不会仅因经济语义或内容类似而合并；不能重命名/删历史来强行压缩。
4. `project:1238-1248` 同一accepted行仍在canonical_accepted和deliveries内；new行还可能在new_unreviewed/pending_notifications内。仅acceptance_contract_violations限定最后20行；delivery数量、notified identities、其他主要集合无数量/字节硬上界。
5. 精确CLI仅 `--initialize / --refresh / --ack-notification`（1277-1286）。无prune、limit、target-only、compact-output、dry-run、read-only或skip-consumed-output选项。`--initialize` 是种子初始化，不是清账。`--ack-notification`（1155-1181）追加真实通知事实；投影只从pending_notifications排除对应new行，仍保留delivery并增加notified identity，**不会移走已accepted行**。没有真实送达不得为节省字节伪做ACK。
6. CLI即便省略 `--refresh` 仍无条件调用refresh；不是只读入口。`refresh:1256-1274` 会discover_new、consume_acceptances并写STATE/REPORT，不能拿“预刷新”冒充零副作用体积检查。

## 为什么不能从固定三目标推导总界

`manifest_paths:235-242` 面向REPORTS中的全部匹配manifest；`acceptance_paths:303-313` 面向原acceptance目录；refresh不受R6 acceptance_targets<=3限制。原锁只串行化单次Registry refresh，不冻结此前签署过程及全部外部manifest/acceptance生产者。点值加三条估算不是全体输入快照，也不是最后写入的上界。

**不含假签署的源码反例：** 保持本次三个目标完全不变，仅增加互不相同path/ID的正常未审delivery，project中的deliveries/new_unreviewed及未ACK时pending_notifications都会增长；数量无硬界。故对任一有限1MiB/2MiB阈值，都不存在仅由“本批至多三个target”推出的全局保证。该反例为源码推论，未创建任何文件、事件或acceptance。

若事先取得所有实际输入的完整固定集合、准确原序列化模型及直到消费结束的既有有效写者约束，理论上可计算某一次上界；本次仅有已汇总观察，不具这些条件，也不新增扫描/冻结平台。最后stdout由 `print(json.dumps(..., ensure_ascii=False))` 输出，state由 `atomic_json:151-160` 缩进/排序写入，二者须分别按实际UTF-8字节计数。

## 交原Cloud的最小前向契约

仅改R6 consumer及必要adjacent pins，原signer/Registry合同、共享账、Provider决定和三目标身份保持。不是现在实施，也不是要求另建资格平台。

1. **有界原输出捕获。** 对固定原consumer的stdout/stderr使用明确有限上限、运行时计数和deadline；上限纳入新固定source/config身份。完整输出保留原字节、byte_count、SHA、exit状态；超过上限只可保留明确标注incomplete的有界前缀/终态，不能把前缀当完整JSON。不能像现R6先让stdout无限落盘、退出后才按1MiB读。停止捕获/进程超时不等于原副作用不存在，必须进入PARTIAL/UNKNOWN对账。
2. **收窄为原Registry读回，不泛化执行。** 正常完整stdout仍严格解析，并与有界读取的原 `14_ledgers/canonical_delivery_registry_state.json` 比较同一投影；原文件身份/no-follow/漂移、Root、exact manifest、每个acceptance原路径/hash、canonical_decision/status/source及唯一匹配均保留。stdout/state原件hash分别记，不能以compact重新编码hash代替原字节hash。若并发刷新使两次状态不一致，如实HELD，不拼接。
3. **两个可度量有限界。** 最小近端差异可将Registry专用捕获/解析界与现state的2MiB级界协调，stderr另设小界；最终数值由原Cloud基于实际输入给出并冻结，不能声称“改成2MiB即获得无限未来保证”。预先只读当前STATE超过预算时在签署前停；未超限仅是预检，仍须运行中有界与晚失败恢复。若STATE本身超限，明确HELD_REQUIRED_FORWARD_BOUND，不静默裁剪deliveries或再开新registry。
4. **显式无重签恢复。** 保留原review-consumption/formal-consumption/per-target intent和terminal，建立前向附加readback-recovery记录，不覆盖旧失败。恢复只核原决定、原已签acceptance及当前原Registry匹配，禁止调用hub_canonical_accept、SDK/Provider或删除/改名intent。若原签署输出丢失，只能通过原受控证据入口找回**已有**receipt的确切身份；找到0个、多个或无法证明对应本次native decision/P0/P1/P2时UNKNOWN，不能补造。
5. **区分各个部分状态。** 全部原acceptance已存在且Registry已消费：允许纯读回附加接收，无需再refresh。原acceptance已存在但Registry尚未消费：只在Main明确授权并确认旧consumer不再运行后，限定调用原Registry的refresh（它仍可写入且发现全域目标，非只读），随后逐项核验；从不重签已尝试目标。部分target尚未签：本恢复路径不得补签或称整批完成，交Main/原Cloud按已有边界另作明确接续裁决，不自动循环。
6. **成功分型诚实。** 完整stdout与stored-state相等的正常消费，与“stdout不完整但原签署及Registry实际读回全部被证明”的恢复接收，使用不同附加状态；后者不得声称旧stdout完整或原terminal成功。不匹配/超界/仍有运行中consumer/缺目标保持PARTIAL或UNKNOWN。签署数量、Provider次数、stage占用和旧风险不因恢复增加/释放。

必要窄反例供作者：边界B/B+1及LF；stderr超界；Registry已写但stdout超界；三签中途崩溃；无stdout但已有唯一原receipt；歧义receipt；Registry尚未消费；读取期间state漂移；重启恢复不能再次进入signer。只需受影响fixture，不重跑全29/整套Worker。

**本次决定：** 没有无需改源码且基于现有证据即可保证双界的原合法options组合。优先把上述有界捕获/逐目标读回/不重签恢复交原Cloud；不要以本结论取消普通stage准备，也不要为取得体积余量改旧delivery/假ACK/伪造acceptance。167在途任务完全未访问。

