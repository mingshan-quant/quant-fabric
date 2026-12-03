# R53 产能及数据最新差额

核证时点：2026-12-03 11:36–11:42 JST。工程冻结 `8d0a449a963732f49a58b11b7a675677e054d5ea`。本次只读 #233 正文、#949 两页共143条评论以及 #233 自12/01起72条评论，工具输出只回匹配段。最后现场原帖为2302、11:29:14 JST，11:42再次增量读取未见后续原帖。新main只相对3be0d126变更bootstrap诊断SQLite关闭和对应测试；下列研究/采集源码未变。未接现场、未执行交易、未改GitHub。

## 一、结论与最新断点

**现在原冻结队列已经无未跑配方／合格未变留出候选；不能继续把“有配置页”当作“还有可执行新题”。先让Main从R2063导出原候选科学卡与父收据，读取同式24h兄弟行，再登记查重后确实不同的币池或机制。**

[Main2302，11:29](https://github.com/aba415319ming/quant-fabric/issues/949#issuecomment-7365534570)明确：
- 该范围无未跑配方／合格的未变留出候选，并非人工暂停；等新登记的不同假说或已验证新输入。
- 不能把该原冻结队列的空，推广成全厂所有研究方向READY=0。
- Hub同一回合准新开、对账PASS、三仓；11:27该回合反馈账无新事件。
- #1049合入8d0a449a、Hub冷验，仍停放未切，未出现新的实际研究消费者或数据扩展后效。

[Main2301，11:14](https://github.com/aba415319ming/quant-fabric/issues/949#issuecomment-7365279714)：30币新纸盘仅装机前验证，原四币纸盘未切；原发布路径三份有效候选都有原签包，无待签新候选。这是另一个有限范围空队列，不是全厂证据。

### 最新可复取24小时及细筛数

|项目|目前找到的最近Main原件|结论|
|---|---|---|
|单根完整24h粗筛|12/02 09:46原账2128：28,008净新增坐标，当前入围0；前一完整24h与全厂缺证|真实旧读数，不是12/03当前日产。[原件](https://github.com/aba415319ming/quant-fabric/issues/949#issuecomment-7330943856)|
|后续完整24h粗筛|12/02 11:54原账2144：两个相邻12h=30,214／20,898；相加51,112|相加只得这一单根24h；不能与重叠短窗再加，也不能作连续多天爬坡。[原件](https://github.com/aba415319ming/quant-fabric/issues/949#issuecomment-7333444725)|
|12/03最新完整24h粗/细筛/READY|2302未给数；未见更新完整表|UNKNOWN。不能继续向用户报“当前2.8–5.1万”或乘小时量推全天|
|最新明确细筛终态|2277更正：3441a1c2两档05:47–05:48完成DECIDED，每档60笔模拟；后继领取未证|两个费用档是同一原题的压力回放，不是两项独立策略。[原件](https://github.com/aba415319ming/quant-fabric/issues/949#issuecomment-7358640106)|
|当前READY|2302限原冻结队列无未跑配方／合格未变留出候选|原件没有全厂逐层数字，保持范围限定|

### 持仓量／多空比与策略卡

- **未核到Main新增的生产落盘原件。** #949共143帖没有OI/持仓量/多空比匹配；#233自12/01的72帖中只有别席建议，未找到Main的采集回执、源路径、哈希、行数、起止时刻、最后成功运行或消费者读回。
- 冻结`producer.pit_history.py`的正式采集种类是K线、标记价、资金费，选配指数/溢价K线；当前`alpha_factory.FIELDS`含原生K线的主动买卖量不平衡等九字段，但不含OI或多空比。词法层`open_interest`类型名不代表已取数或接到现役factory。
- **8199bd3d／R2063完整卡仍未新披露。** 当前帖延续37笔开发平仓、前视/递归、包号等摘要；没有完整30名单、原始expression、选池规则、周相位/退出/止损/持仓数量/杠杆的完整冻结声明与源文件。仍不能把旧历史一多一空策略当成它。
- #233当前审2仍写“Main核更大USD-M池PIT/流动性/成本”；没有60/100覆盖表的新回执。缺源仍UNKNOWN，不说它们未在机器上存在。

## 二、当轮可执行的最短动作：先读已有日/周兄弟结果

原factory默认在同一表达式上同时计算24/168小时。因此最短判别可能**不需要新回测**：从R2063定位原8199bd3d的 `PACKET.json`／`RECEIPT.json`，用packet.expression精确挑父收据内的两行。若24h已做，直接复用原结果与失败分母，别换名字重新记题。

Main在原环境取得这两个文件后可运行如下只读合同；这是可执行Python，不猜路径：

```bash
"$QF_PYTHON" - "$QF_PACKET" "$QF_RECEIPT" <<'PY'
import hashlib, json, sys
from pathlib import Path
packet_raw = Path(sys.argv[1]).read_bytes()
receipt_raw = Path(sys.argv[2]).read_bytes()
p, r = json.loads(packet_raw), json.loads(receipt_raw)
assert hashlib.sha256(receipt_raw).hexdigest() == p["coarse_original_receipt"]
assert r["block_id"] == p["coarse_original_block"]
assert r["spec"]["pool"] == p["pool"]
assert r["spec"]["capital"] == p["capital"]
assert r["status"] == "DONE"
rows = [x for x in r["output"]["rows"]
        if x.get("expr") == p["expression"] and x.get("rebalance") in (24, 168)]
print(json.dumps({
    "scope": "PARENT_RECEIPT_ONLY_SEEN_DEVELOPMENT",
    "packet_sha256": hashlib.sha256(packet_raw).hexdigest(),
    "receipt_sha256": hashlib.sha256(receipt_raw).hexdigest(),
    "expression": p["expression"],
    "pool": p["pool"],
    "window": r["spec"]["window"],
    "capital": r["spec"]["capital"],
    "fee_bps": r["spec"]["fee_bps"],
    "rows": rows,
    "missing_periods": sorted({24, 168} - {x["rebalance"] for x in rows})
}, ensure_ascii=False, sort_keys=True))
PY
```

输入须由Main从原包/父链提取并核同；没有这两个文件就明确首缺，不能构造“类似8199bd3d”。本命令只核粗筛原公式同成本结果，**不自动等同后来修改过止损/数量的实盘配方**；要比较现役，另需完整R2063卡与实际源/参数绑定。若原24h已失败，重开需新数据/实质实现变化，不能原窗再跑制造新题。

## 三、30/60/100 × 24/168 的具体命令合同与原生接线

### 最小输入包

1. 上述PACKET、RECEIPT和现役完整R2063策略源/参数声明；各有bytes、SHA256和源提交。
2. 原30名单保持不变；60/100分别在该30上添加30/70个**在开发起点以前已合资格**的币，以事前同一流动性规则排序。不能用整个回测窗事后成交额，也不能宣称原30本来就是“流动性前30”。若另做全新top30/60/100，明确基线已改变。
3. 三池同一开发窗、同预热/小时网格、逐币原K线/标记价/原资金结算时点与标记价，含退市/停牌/缺小时状态；原 `public_pit_root` manifest与精确资金费索引。
4. 冻结共同资本、费用及成交模型、相位、止损、数量政策、不可交易/资金不足处置。现有工厂q=.2时目标分别12/24/40仓，必须把这视为**整套策略扩池**；若要只比较“观察更多币”，另做固定6多6空的版本，不能悄改q并声称只改币池。
5. 所有已见窗/未见窗和排除窗沿现行runtime冻结文件；1/15–2/28、已读2025Q4都只作开发诊断，绝不重新贴OOS。

### 现有命令可以做什么

`tools/run_research_block.py`支持`--pools-file`和`--alpha-rebalances`，没有“只给一个表达式”的CLI。**可沿原候选所在的同一冻结generator页复跑/续算各pool，再仅展示事前锁定的同式六行；该页其他结果保全分母，不能只保这六行。** 原30已DONE的身份保留复用。下面所有变量从原收据/现场配置派生，不填想当然默认值：

```bash
"$QF_PYTHON" tools/run_research_block.py \
  --root "$QF_PIT_ROOT" --runtime "$QF_RUNTIME" \
  --state "$QF_COARSE_STATE" \
  --start "$QF_DEV_START" --end "$QF_DEV_END" \
  --pools-file "$QF_MATRIX_POOLS_JSON" \
  --generators "$QF_PARENT_GENERATOR" \
  --alpha-rebalances 24 168 \
  --capital "$QF_FROZEN_CAPITAL" --fee-bps "$QF_FROZEN_FEE_BPS" \
  --min-n "$QF_FROZEN_MIN_N" --warmup-hours "$QF_FROZEN_WARMUP" \
  --draws "$QF_FROZEN_DRAWS" --confirm-draws "$QF_FROZEN_CONFIRM_DRAWS" \
  --exact-settlements "$QF_EXACT_SETTLEMENTS" \
  --partial-quarters --workers 1 --max-blocks 1 \
  --budget-seconds "$QF_ORIGINAL_BLOCK_BUDGET" --dry-run
```

Main核对应的原生成器代码与坐标哈希、原状态根、排除窗和输入覆盖后，通过**原Host供给配置**登记这三个pool/原页及新身份；由原常驻唯一写者执行，不能在Host正在写同一state时另开写者。上例`--dry-run`只核计划，不计已跑；第一块实际完成并取得资源原件后再续其余池。不存在的数据会WAIT；不得删币让它凑成COMPLETE。

### 原生READY入口已经是什么

源码入口和字段已直接核：
- 粗筛`DONE→current_handoff`保`question_id/block_id/receipt_sha256/expr/rebalance`。
- `run_research_block.export_fine_book`核原收据与当前handoff、截断未来输入后出`PACKET/RECEIPT/futures/*`。
- `macos_resident_host.tick_fine`第636–704行调用原导出；`native_history_host.Monitor.publish_coarse_panel`第289–320行经原resident送包。
- `generated_history_supply.receive_coarse_panel`第279–350行，原锁下核字节后发布`coarse_panel={packet:{path,bytes,sha256},receipt:{path,bytes,sha256}}`。
- `_coarse_panel_refill`第354行起，自动生成base/cost2x两档。正式spec严格为 `backend=NATIVE_RULE_BACKTEST`、`hypothesis`、`data_use=SEEN_DEVELOPMENT`、`source_sha256`、`as_of`、`ready_at`、`inputs={plan:{path,bytes,sha256}}`；原journal的READY→领取→RESULT→DECIDED接续。plan的`counts_as_new_hypothesis=False`，重放不冒新假说。
- **不能把新公式手写进PACKET或伪造DONE/handoff。** 当前入口要求原科学收据中有同expression、rebalance及有效question；不满足者回粗筛原生成器登记。
- `pit_history register-native`的另一旧接口只收既有`QFHistoricalPanel`模板，且核固定2500资本等合同；它不是8199bd3d通用登记入口，不用它强塞这六臂。

通过/欠样/负结果/UNKNOWN分别保留。比较胜出照现S24/PIPELINE，不凭开发数为LIVE换包。

## 四、一个具体的新机制：不拥挤且顺势的交易，先做两臂

**研究命题（候选，先经原总账查重）**：同样的168小时趋势，在与持仓方向相反的已结算资金费、且价格没有同向溢价时才入场，能否在相同资本和机会网格上减少持仓成本/拥挤反转损失？

这是“条件参与”的机制命题，不把更多算子排列宣称独立策略。它也可能已被历史题覆盖，必须以规范表达/完整规则查原账再决定新登记或复用。

冻结初稿（用于原开发区间，不从Q4选参）：
- 仅使用决策时已闭合的1h数据；趋势方向=过去168小时收益符号。
- 资金费条件=前24小时**实际已结算费率之和**乘方向≤0；不能用8h固定假设、未来下一笔费率或未确认发布时刻。
- 基差条件=过去24个闭合小时`log(trade_close/mark_close)`的均值乘方向≤0；这只是交易价相对标记价的偏离，不叫现货永续套利基差。
- 两臂A为这项新研究的简单168h趋势、B加上述两个条件；不把A冒充现役8199bd3d。两臂都每日UTC00:00决策、同冻结30池、同目标持仓数量/总资本/退出/完整成本。B不满足则持现金，空过机会照记。
- 建议先用单组窗长判别机制；若并行24/48/72/168等网格，事前冻结范围、完整记搜索分母，按信息价值和真实计算成本选择，不禁止扩展。先核开发逐时信号无前视与费用归因，冻结后再用新未见窗比较。

**所需字段与目前可得历史**：现30池开发数据已具K线、标记价、精确资金费（Main既有5,472结算标记原件）；具体每币/逐时覆盖仍需MANIFEST读回。无需先等OI/多空比或购买L2。已看1/15–2/28及Q4可作诊断；没有获准把未见期打开的捷径。

**接线边界**：现alpha字段没有`trade/mark`价差和条件mask消费者，不能说此新机制已可READY执行。Main在已有同域生成器/原生规则路径加最小条件参与评估切片，绑定上述一条规则和完整失败分母，再经原spec/READY写者登记；直接从原数组生成临时手工账不算自动链。第一验点是原收据、信号截断反例、一次原READY/claim、两档结果与决定；再核新输入/不同假说是否确实替代2302的空队列。

OI与价格背离可作第二方向，但当前没有生产落盘原件，先缺字段：同UTC网格的`sumOpenInterest`/名义口径、事件时刻、实际采集时刻、首可见时刻、缺页/修订、交易价。若只拿最近短史，不宣称多年覆盖，也不推及多空比已接。先持久接现采集器，再提出可执行READY。

## 五、资源不是猜额度：一块实测即可给预算

已知旧现场资源原件：12/02原2141宿主18核/64GiB，Colima14vCPU/约15.58GiB；这是旧快照，不冒当前可用量。[Main2141](https://github.com/aba415319ming/quant-fabric/issues/949#issuecomment-7332884515)

源码可直接给的边界：
- fine传输是`64 MiB`总tar上限、最多512成员；每币4文件再加PACKET/RECEIPT，30/60/100分别122/242/402成员，**成员数容得下100，字节数仍须实际量**。
- 每个alpha Panel缓存上界默认1GiB，这不是整个进程内存上限；并发进程各有自己的缓存。
- 以一年8760h+744h预热、仅open/close/quote_volume三块float64阵列计，下界30/60/100分别6.53/13.05/21.75MiB；资金费、mark、特征缓存、Pandas、原生引擎、日志与恢复空间都没包含，不能拿这行定VM额度。

Main最小测法：
1. 原30父式/页、60、100分别串行一个同窗块；同版本、费用、draw预算、缓存冷暖条件固定。记录输入/输出/tar字节、实际wall/CPU秒、cgroup memory.peak、I/O、前后实际磁盘。重复基线只计诊断成本，不计新题。
2. 在同一Linux调度域对真正独立READY块测1路→2路；没有第二题不测试空并发，不把`--workers 18`当18个活跃job。原粗筛锁允许一个runner，跨block并行需要现有合法隔离槽/调度，不用两个写者争同state。
3. CPU预算=该同类块实测CPU/块×确实READY的块数；墙钟预算用实测同批并行完成数，不用小时瞬时速率乘24当完成量。峰值内存预算扣系统/交易/备份承诺，必要时停在原已验并发。
4. 细筛仍由原History按每份base/cost2x终态再接下一份；现`WAIT_EXISTING_FINE_CAMPAIGN`是实际顺序边界。先量等待/执行各耗时，别直接建议4并发掩盖单活动campaign合同。
5. 用原只读`run_research_block.py --state <原根> --verify`输出当天单根rolling_24h净新；细筛从原`qfthin_research.jsonl`读逐层数，绑定同一截止时刻。汇总跨根需全局科学ID去重；完整24h/短窗、参数坐标/持仓路径/独立命题分别报。

本云已完成原件核证、源码语义和上述命令合同；缺现役科学卡、父完整收据/数组和当前资源原件，因此未生成收益数、未登记新题、未宣称已补生产数据。

