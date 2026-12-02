# R52：产能口径与USD-M metrics离线候选

基线：`aba415319ming/quant-fabric@35d7d264d68c827184eb39d2f78a59c6f2d30438`。
证据采集：2026-12-02 18:43:06–18:43:16 UTC；最终离线重放：18:55:15 UTC。
此包只有有限实验、原始公开样本和结果。没有生产采集器、安装动作、常驻/定时任务或交易动作。

## 已证结果

1. Main两份不同观测时刻的相邻12小时去重粗筛坐标可加为44,727与51,112/24h；较后两个一小时为7,919/8,610。窗口不同，不能直接相斥；2.8万未找到原件。原帖子正文/时刻在`evidence/evidence.json`。
2. 冻结代码`run_xs`传单窗单池，一个job；原batch规则使requested workers=18仍active workers=1。alpha同进程。它是计算层可改之处，不足以解释完整日量/证明全机闲置。
3. 同数据/同成本合成函数实验，4个30符号job从1进程1.255秒降至2进程0.682秒，求值CPU1.205→1.229秒，四份语义结果SHA均同。300符号同配方求值CPU7.557秒、单进程RSS峰约195MiB。短实验只有计算层意义，不可推Mini18核64G日产，不计生产新增。
4. 官方2025-01-01与2026-11-01 BTCUSDT metrics ZIP均HTTP200、CHECKSUM核同，各288行，合计576行；包含OI、OI价值及4项多空/主动买卖比。两份原CSV均乱序，已在离线适配中规范化。
5. 原PIT解析真实样本拒`pit_archive_columns`；原alpha Panel拒`alpha_extras_unknown:sum_open_interest`。准确说法是“已查消费链未接这些字段”；没有证据断言整个生产盘没有数据。
6. 同一合成开发窗首次`ret_1h`与首次`log_qvol`各为一个合法新科学身份，原`commit_new`净新依次1、1，第二题重跑0。没有经济资格或统计独立胜出。不能把“时段已被用过”整体等同窗口污染。

## 下载不等于历史点时可得

REST查询窗口与公开档案覆盖不是一件事。现行官方OI统计文档为最新1个月，全账户比/大户比/Taker比为最新30天；历史metrics档案仍可下载更早样本。两次API只读探测返回451，原错误保存，没有重试或代理绕过。

**576行只证明现在可取得这些字节，不证明六字段在历史决定时都已公布。**
- `event_label_ms`仅为档案的`create_time`标签。
- `observed_at_ms`是本轮请求完成时刻。
- `historical_available_at_ms=null`：历史实际公布、处理延迟和修订可用时刻缺证。
- 2025样本的HTTP Last-Modified为2026-11-26；不能把现在下载的修订档案倒填为2025实时可见原件。
- 官方API现行说明中，OI/多空账户比timestamp标周期结束，Taker比timestamp标周期开始。未证明历史档案逐版本映射，不能照标签直接联表或把所有字段统一加/减5分钟。
- 大户账户与持仓比还要核统计人口/分母，Taker比聚合要用同单位买卖量，不能把多期比率直接平均当合计比率。

**新字段进入主研究代码前**，应冻结逐字段时钟与publication lag、修订版本、人口/分母、缺数、数据身份和实际读者。无法证实的历史可用时刻维持UNKNOWN；只能明确列为回顾性开发资料，不能报干净PIT或未见证据。归档中无记录不自动填0。

本候选`observed_asof`只按实际观察时刻提供读者，已测试拒绝历史倒填及过旧数据。它不是对历史publication lag的替代证明。

## 生产状态

| 项 | 状态 |
|---|---|
| 本地保存两个公开原ZIP和官方CHECKSUM | 已做 |
| 离线校验、排序和576行规范化 | 已做 |
| 无钥离线消费者与拒绝反例 | 已做 |
| 生产安装/固定版本读回 | 未做 |
| 全量符号/日期覆盖 | 未证 |
| 常驻增量采集 | 未做 |
| 连续两日增量落盘和实际读回 | 0日/缺证 |
| 新字段被现役研究主代码消费并产生原trial结果 | 未接/缺证 |
| 经济资格、G1改善 | 未授予/未证 |

Main已有PIT与粗细筛域在做，本包只交反例和独立候选，不修改其在途写域，不另起生产队列。不能以“文件已存”替代实际消费者与原trial输入绑定；连续两日增量读回用于验收持续采集，不是合法开发实验的等待门槛。

## Main承接与验收

1. **产能：同窗机上测量。** 固定源版本、输入、任务集和费用/执行/Null工作量，在同一实际墙钟窗收齐READY供给、各层净新终态、逐试CPU（含子进程）、整机/容器CPU与内存及等待原因；核实18核64G对应的实际可用配额。串行与有限并发对照用相同任务集，重复求值不计新增。验收交原收据、计数口径和首个限制，分别报坐标数、去重科学身份数、已完成细筛数与CPU成本；身份数不充作独立经济机制数，日产只认完整滚动24小时原账。
2. **数据：接现有采集器与schema，再跑实际消费者。** 绑定安装源版本、manifest类型、原对象SHA和原trial输入/结果，逐字段保留事件标签、实际观察时刻、公布可用时刻/lag、修订版本、统计人口/分母和缺数规则。回填可用时刻缺证则保持UNKNOWN，只作明确标注的回顾性开发资料；不得追认PIT。若有可合法取得、字段含义可核的更快持续源，先用小符号集完成增量→读回→合法开发实验，不必等两天；持续采集的“连续两日增量落盘及实际读回”随后独立验收，本包对此仍是0日/缺证。

## 文件

- `source_contract.py`：校验实际导入的6个Git blob；不随包复制仓库源码。
- `metrics_adapter.py`：离线ZIP/CHECKSUM/元数据核同、保小数字符串、排序、重复冲突/缺值处理、实际观察时点读者。
- `reproduce.py`：离线重放两份原ZIP、现有消费者不支持反例、同窗异身份及原去重器反例。结果写到显式空输出目录。
- `capacity_experiment.py`：固定合成计算负载。写显式输出目录；不接原账或生产数据。
- `results.json`：本轮实际复现和计算结果，含时刻、环境、源SHA及生产状态。
- `evidence/evidence.json`：六次公开请求URL/起止/HTTP头/状态/hash、CHECKSUM、API原错误、必要Main原帖。
- 两个`.zip.base64.txt`：原ZIP字节的base64，仅为Git文本传输；重放时先解码并核官方SHA256，不用重新下载。

## 复跑

从发布checkout中的本目录运行；`--checkout`另指已有无钥冻结源码checkout，六个必需源文件必须与冻结提交的Git blobs逐字节一致，否则拒绝。Python3和NumPy是依赖，本轮版本Python3.12.16/NumPy2.3.5。输出目录在仓库外，第一次重放必须为空；`-B`避免生成`__pycache__`：

```sh
cd /absolute/path/to/review-checkout/docs/research_evidence/20261203_gpt_six_item_review/capacity

OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python -B reproduce.py \
  --checkout /absolute/path/to/quant-fabric-frozen-checkout \
  --out /absolute/path/to/new-r52-replay

OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python -B capacity_experiment.py \
  --checkout /absolute/path/to/quant-fabric-frozen-checkout \
  --out /absolute/path/to/new-r52-compute \
  --workers 1 --symbols 30

OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python -B capacity_experiment.py \
  --checkout /absolute/path/to/quant-fabric-frozen-checkout \
  --out /absolute/path/to/new-r52-compute \
  --workers 2 --symbols 30
```

性能比较只比较同符号数、同种子、同费用/执行/数据/Null工作量；脚本报告求值CPU秒与包含造数的墙钟。多进程每个RSS峰不相加冒物理峰。结果中的合成重复求值不计生产新增数，12个同族表达式/参数坐标不冒12个独立经济机制。

此处命令是交Main的无钥复算入口，不要求Owner执行。包本身没有安装/上线步骤。

## 官方定位

- [Binance USD-M Market Data](https://developers.binance.com/en/docs/catalog/core-trading-derivatives-trading-usd-s-m-futures/api/rest-api/market-data)
- [Binance public-data](https://github.com/binance/binance-public-data)
- [Python process_time](https://docs.python.org/3/library/time.html)
- [Docker CPU/memory资源语义](https://docs.docker.com/engine/containers/resource_constraints)
