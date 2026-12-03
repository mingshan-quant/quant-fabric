# 30→100 币池：源码装载核验、存量缺口与最小承接

## 结果

最后一次只读核到的 `main` 为 `bf49c2d0289faf9b133043571f0c9f0e344c8a52`，原 ref 保存为 `pool_main_ref.json`。**仓库没有给出现场实际加载的 30 币名单；名单通过原 resident 的固定 JSON 与运行参数装入。**仓库中 `producer/node_research_current.json` 的 12 对旧配置不能代作现行 30 币证据。现有入口可以声明 100 币、复用历史采集和连续研究循环；源码并未把研究节奏硬锁成每周。

本席已交一个只读库存探针，以及一个 BTC 单日小样本的字节测量。若固定池由 30 扩到 100、原 30 全齐而新增 70 全缺，输入总长度为 1,368 小时，并以每 8 小时一次资金费作**估算情景**，新增数据约为 191,520 根普通/标记 1h K 线加 11,970 个资金费事件，紧凑 JSON 约 **27.01 MB**。这不是 Mini 原存量差额，也不是历史盘口成本补齐量。实际缺多少、下载多久仍是 UNKNOWN，所需原件列在下文。

扩池可以现在沿原生产链承接；本报告没有要求等到 12/10、再开服务或新增放行门槛。本席未访问 Hub/Mini、未改现场配置、未扩大下载、未触碰留出。现有 Hub 多规则接收与实际采集加载回证由 Main 沿原项接续。

## 精确源码位置与实际加载关系

以下行号均指[冻结 main](https://github.com/aba415319ming/quant-fabric/tree/bf49c2d0289faf9b133043571f0c9f0e344c8a52)。本席保全的 16 份源码均已逐文件核同该提交的 Git blob；完整路径、blob、SHA-256 在 `pool_source_pins.json`。

| 用途 | 文件与行号 | 实际配置字段或行为 | 当前证据边界 |
|---|---|---|---|
| resident 固定配置入口 | `producer/macos_resident_host.py:5–6` | `HERE = 脚本所在目录`；读取 `HERE/RESIDENT_FIXED.json` | 不知道现场 HERE 的实际绝对路径和当前字节 |
| 采集根和并发/批量 | 同文件 `783–806`、`1267–1277` | `pit_archive.root/source_sha256/files/workers/batches/interval_seconds`；`closed_day_feed.start_utc/symbols` | 缺实际配置、加载 SHA 与最近成功回证 |
| 每日筛选子集 | 同文件 `869–878` | `pit_archive.closed_day_screen_feed.start_utc/symbols`；若设置，须是每日 feed 的前缀 | daily 全池与 screen 子池可能不同，不能只看一个 symbols 字段 |
| 粗筛币池 | 同文件 `328–337`、`368–430` | `pit_archive.coarse_blocks.files` 钉住 `HERE/pit-coarse/COARSE.json`；其 `pools` 逐组转成 `--pool` | 缺实际 COARSE JSON；没有源码常量可直接认定当前 30 名 |
| 粗筛数据/研究窗 | 同文件 `338–364`、`374–383`、`396–430` | 配置选择为 `research_volume` 或 `research_config_source: PINNED_BUNDLE`；固定包 `config/node_research.json`；COARSE 含 `start/end/fee_bps/capital/warmup_hours/alpha_rebalances` 等 | 缺实际配置来源、开发/留出边界、原资金费索引 `FUNDING.json` |
| 原周度前向 cohort | `producer/pit_history.py:490–530` | 原冻结输入的 `data.fixed_30_constituents` 或 `pool` | 字段名含 30，但不是所有研究币池共用定义；不能改写原已冻结实验身份来宣称扩池对照 |
| 旧 12 对配置 | `producer/node_research_current.json:162`、`655–668` | `legacy_node_recipe` 明示保留旧身份；`pairs` 为 12 对 | 不是现场 30 币来源证明 |
| 研究脚本输入 | `tools/run_research_block.py:344–366`、`585–605`、`1534–1554`、`1571–1584` | `--pool/--pools-file → spec.pool → panel_from_pit.load(symbols=pool)`；`--alpha-rebalances` 是可配置的正整数小时周期 | 可用 30/100 相同窗口；当前该入口的观测基础为 1h，不据此冒充 15 分钟执行器已落地 |
| 原矩阵装载 | `tools/panel_from_pit.py:338–447` | 按声明 symbols 读原 manifest、SHA 原对象与精确资金费索引；缺数列入 `uncovered/no_candles` | 不允许因缺币就把 100 的分母缩成已下载数量 |

现有每日 feed 检查是 `0 < len(symbols) <= pit_archive.files`（resident 第 802 行）。扩到 100 时 Main 要同时核实际 `files` 与 `symbols`；它不是硬编码的 30 币上限。`workers/batches` 的实际值、现有占用和失败重试决定吞吐，本席不猜现场值。各固定包与配置 SHA 必须随原加载机制同步更新并回证；只改一份未被读取的 JSON 不等于已经扩大实际供给。

## 历史资格、下架币与动态 Top100

`producer/pit_history.py:214–252` 枚举官方历史归档前缀并保留原索引页，包含当前已下架的历史符号；缺合同类型先记 UNKNOWN。`255–277` 的当前 exchangeInfo 快照只作当前观测，不能向历史回填上市/下架资格。官方归档入口、种类和字段在同文件 `36–42`：`klines`、`markPriceKlines`、`fundingRate`；价格特征可另行声明 index/premium，不能无理由混入本次下载量。

历史资格已有标准入口 `core/producer/research_generator.py:279–336`：`pit_universe/v1`、`source_kind: historical_events`、覆盖完整性、`eligible`、`known_at`、`effective_at` 和 exchange/market/quote。时间可用性取 `max(known_at,effective_at)`，超出 cutoff 的未来已知事件排除；原上市与下架转换保留。因此，保留下架币历史原对象与在对应历史时点允许其入池是两件都要留原证的事。

**在已核的 alpha 粗筛实际路径中，尚未找到自动执行“历史 30 日成交额前 100”的消费者。**`tools/alpha_factory.py:1175–1208` 读取静态 pool 后调用 `vec_panel_screen.eligible`；后者 `151–157` 核前 24 小时成交量完整正值与当前有效开盘价，不是历史 Top100 排序或上市事件掩码。不能把把 `pools` 写成 100 个名字说成动态点时资格已经接好。

如果采用点时滚动 Top100，Main 的最小实现/回证应仍在原候选生成入口内：在每个原决策时点，用当时已知资格和过去成交额形成名单，保存当时名单/排名输入哈希。需覆盖候选历史总集合，历史 union 可能大于 100；排名还需当时其他合格币的成交额作比较。历史不足时留缺口，不能用今天的 Top100 倒填整段。真实 quote volume 位于原 kline 第 7 列（从 0 计），`panel_from_pit.py:69` 的 `extras.quote_volume` 已给入口；该文件 `404` 的基础 `qvol=volume*close` 是代理，不能不说明就替代真实成交额。

## 小样本测量与条件数据量

原件 `pool_public_sample.json`；可复核计算 `pool_size_measurement.json`。仅取 BTCUSDT 的 2026-12-02 UTC 已闭合一天：普通 1h K 线 24 条、标记 1h K 线 24 条、资金费 3 条，共三次公开只读请求。保留请求参数、原返回字段和 connector 用时；没有再扩展币种或时窗。

| 原件种类 | 样本条数 | 紧凑 JSON 字节 | 平均字节/条 |
|---|---:|---:|---:|
| `/fapi/v1/klines` | 24 | 3,437 | 143.2083 |
| `/fapi/v1/markPriceKlines` | 24 | 2,953 | 123.0417 |
| `/fapi/v1/fundingRate` | 3 | 379 | 126.3333 |

| 明确假设下的情景 | 普通/标记 K 线合计 | 资金费事件（仅按 8h 情景） | 按上述行宽外推的紧凑 JSON |
|---|---:|---:|---:|
| 新增 70 币 × 1,368h | 191,520 | 11,970 | 27,008,310 字节（27.01 MB） |
| 全部 100 币 × 1,368h | 273,600 | 17,100 | 38,583,300 字节（38.58 MB） |

1,368h 必须是**含所需预热的完整输入长度**，不是默认六周开发净窗口。本席没有原精确窗口，不能确认这项假设成立。原粗筛默认 alpha 预热为 744h（`run_research_block.py:361`、`1547`），应按原公式需求和已声明配置取数；如果原 1,368h 未含新增 30 日排名所需历史，数据量必须相应增加。资金费间隔按币/历史区段原事件取值，8h 不能套成所有币的事实。

上述字节不含 ZIP、CHECKSUM、selected 副本、额外价格特征、衍生矩阵、研究输出或多机副本；也不含历史 bid/ask。它是序列化规模参考，既不是归档传输量也不是内存峰值。三次 connector 耗时 161–291ms 不能当 Mini 吞吐或完成时间。真实下载 ETA 目前不报数。

## Main 必须承接的现有原件缺口

| 原件（只需公开配置/数据部分） | 最小字段 | 消除的 UNKNOWN |
|---|---|---|
| 实际 `RESIDENT_FIXED.json` 与本轮 loaded SHA | 上表 pit_archive 与 coarse/closed-day 相关字段、实际 HERE/pit root、当前 source SHA | 哪个现行配置正在供给、每日全池与筛选子池 |
| 实际 `pit-coarse/COARSE.json`、研究配置、可选 `FUNDING.json` 原 SHA | 30 名、100 名或拟定滚动规则；开发/留出/预热/成本/资金预算；source pin | 同窗、同规则、同预算的真实对照身份 |
| `pit_root/manifest.json` 原件与 SHA | `schema/config/symbols/tasks`，每任务 symbol/kind/start_ms/end_ms/state/coverage/originals/selected | 每币各数据类型实际存量、缺口、已下架历史是否保全 |
| `HERE/runtime-state/HOST_STATE.json` 的 pit_archive 段及 `PIT_LAST_COLLECT.json` | attempt、started_at、finished_at、before/after manifest SHA、batches/tasks、失败/重试 | 一次真实采集的时间与原存量增量；据此估后续时长 |

这些是同一 Main 现场承接中的原件导出，不要求新增监控服务。resident 现成开始/完成字段见 `macos_resident_host.py:1008–1031`、`1275–1277`；collector 现成任务状态与归档累计字节见 `pit_history.py:678–710`、`779–786`。ETA 若要报，应从同类任务实际新增原字节/墙钟时间及剩余任务构成推导，并公开重试及归档边界差异；不能由本席单币 JSON 行宽推导速度。

## 可立即复用的最小入口

随附 `pool_inventory_probe.py` 是 stdlib 单文件、只读 manifest 的存量盘点。池输入 `pools.json` 为 `[原30名单, 拟比较100名单]`，与原 `run_research_block.py --pools-file` 的格式相同；不会请求网络、载入整块行情、产生交易或写源文件。已用最小合成形状检查确认保留下架成员、保留缺件分母、缺剩余字节/ETA 仍为 UNKNOWN；这不是现场存量测试。

```bash
python /path/to/evidence/cost/pool_inventory_probe.py \
  --manifest /path/to/exported/manifest.json \
  --pools-file /path/to/exported/pools.json \
  --start YYYY-MM-DDT00:00:00Z --end YYYY-MM-DDT00:00:00Z \
  --output /path/to/evidence/pool_inventory.json
```

日期必须替换为原输入起止（含所需预热）。输出给每个池的完整成员分母、按数据类型的任务状态、无覆盖任务的币、原对象哈希去重字节、原 coverage 行数与 gap 标记。行数是所选对象覆盖的原记录，未按请求窗裁剪；月归档与 daily repair 可能重叠，不能把相加行数冒充唯一有效小时。`remaining_download_bytes` 和 ETA 无实证时保持 null。

已有比较入口是冻结 checkout 内 `tools/run_research_block.py --pools-file ... --dry-run`，同时传原 `--root/--runtime/--start/--end` 与原研究参数。`--dry-run` 只列次序不写账，不声称完成收益比较；不足整季度时是否使用原 `--partial-quarters` 要保持同一已声明窗口身份。真正的最快对照是复用原一条固定公式和原持有期，分别通过 `panel_from_pit.load` 与 `alpha_factory.factory(alphas=[(原公式, 原族)])` 计算 30/100；保留原数量/复利政策及所有成本，不开大网格、不重选赢家。现没有实际名单和窗口，本席不会虚构一个可用现场命令。

日内/多规则持续供给沿原 collector → 同一候选/研究账 → 原回证与执行消费者并行推进；缺一个新币历史只会在该扩池候选中如实显示，不应据此把已具备输入的规则停掉。扩池数据准备、30/100 同窗比较、Hub 现有规则连续消费是可并行的同一链条工作，不以固定日期替代实际进展。

## 交付状态与下一验点

已可交审：本报告、公开测量原件与计算 JSON、16 份源码 hash 核验表、只读库存探针及最小形状检查。下一可控动作是 parent 将这些文件并入独有证据 PR；Main 待承接上表实际 loaded 配置/manifest 原件后，直接运行库存探针，并回报原链已加载的扩大币池与多规则消费证据。**本席没有可验证的现场 ETA，不再承诺未经原回证支持的时刻。**
