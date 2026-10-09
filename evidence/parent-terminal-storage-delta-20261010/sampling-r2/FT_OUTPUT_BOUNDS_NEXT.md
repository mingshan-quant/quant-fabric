# 下一 FT：可证边界与最小 producer 差额

**结论：可只针对一个现役受支持的固定2026.8任务补有限上界；当前不能给出完整任务 allocated 上界，仍 HELD。** `FT_SOURCE_FACTS.json` 固定实际167 ZIP及成员身份。下文 `W` 指其逐字相同副本 `../storage-managed-sampling-candidate/base/local_worker_client.py`（SHA `5ed8620f...`）；`DIO/LIVE` 指同一旧候选 `runtime/qf_research_d_io.py` / `qf_research_d_live.py`，不是现役已部署声明。ZIP 内模块使用成员名与行号定位。

## 仅限定下一任务

现有 `freqtrade_min_backtest` / `freqtrade_structured_backtest` / `structured_backtest` 三个别名均走一次 `_run_structured_backtest`（W:10683），不必连带参数矩阵、FreqAI、新2026.9或任意未来策略。一个经济回测仍包含 `list-strategies` 和版本检查等子进程，不能称只有一个 writer。

固定 market/pairs/timeframe/timerange、原 input manifest/member rows、实际策略文件及其依赖身份、缓存策略和启用的 sidecar；本次没有下一任务的实际 bars/trades 最大值，不拿历史242笔当上界。当前 DIO:187 起已限2026.8、禁自动下载与多种路径覆盖；但尚未禁 `strategy_file_content` / `strategy_file_base64` / `strategy_file_content_base64`，W:8094/8177仍有 inline 策略写入能力。W:9420的另一路 `cost.requested(params)` 确会拒绝这些字段，不能将该条件分支的拒绝泛化为全部2026.8任务已拒绝。可在这一个任务的原参数 producer/校验处固定或拒绝这些覆盖，毋须审所有未来策略。当前 live HOLD 未放行此路径。

| 路径 / 原生产者 | 已证与不能外推的边界 | 最小补点 |
| --- | --- | --- |
| 输入 artifact，W:1804；ZIP `qf_research_artifact_transport.py`:300 | manifest 每件1MiB、bundle128MiB有下载写前检查；解包≤256成员、声明展开量≤1GiB。bundle+展开+两份manifest仅为1,210,056,704B逻辑分项，不是任务总量/allocated。row_count比对在物化后。 | 原输入 producer 将实际固定ZIP成员大小/数量、bundle长度、rows及缓存身份提供给已有 bounds/reserve。当前物化在 STARTED 后，不能到那时才声称预留已足。按实际输入收紧，计目录/簇舍入、marker、错误保留。 |
| 策略 / config，W:8042、8094、8177、4981 | 固定字符串/配置序列化可算实际字节；内置样例源码1075B，但不是下一研究建议。167ZIP的 `strategies_to_deploy/*.py` 数为0，不代表Windows实际目录空。inline payload 当前无统一写前硬限。 | 只固定所选策略/import及真实序列化config，禁该任务不需要的inline/自动wrapper；读取实际部署选择，不凭ZIP空目录造策略身份。 |
| bars/trades/export，W:9417；ZIP `qf_research_cashflow.py`:20-23、138、176、203、467 | `--export trades`和命名zip已固定；10,000 trades、32MiB archive、64MiB report、1M nodes是下游拒绝限额，不限制引擎已写出的文件。timerange或bars本身不证明trade/order行数和字符串长度。 | 只补所选2026.8 engine导出生产点：最大trade/order数、字段编码长度、成员个数、实际压缩/元数据最坏增量，或在该原生产点加写前计数边界。当前ZIP不含足够引擎实现，不能给假数。 |
| metadata/features，W:1561、5676、5710 | metadata下载 `response.read()` 无本处字节上限；最多一个feature sidecar不是字节上限，另有runtime audit。 | 按本任务已固定bundle/sidecar实际大小，在原下载/写入处检查上限；禁未选分支，不把可选功能一律变成新前置。 |
| 原生 capsule，ZIP `qf_native_execution_artifact.py`:139-160；W:9376 | 完整capsule生成后、写文件前检≤36MiB，这是有效的该文件逻辑写前限；32MiB archive、1MiB meta、256KiB audit读取限本身是原FT产出后的检查。 | 沿用36MiB限额；W的 `_queue_evidence_outbox`（约2299）会复制原件，单capsule+一次队列副本可达72MiB逻辑量，另计JSON/簇/目录。原失败不删、不把cleanup未知当退款。 |
| light evidence/control/outbox，W:6731、2928 | 报告JSON先写、上传后更新重写；外层完整JSON及队列meta没有在这里统一写前cap。 | 原finalize/queue序列化后写前查精确byte长，计保留原件、队列副本、atomic临时共存峰值和已有pending。不能用SDK/回传cap替代磁盘cap。 |
| log/stdout，W:748、3754 | Worker日志默认16MiB/5备份不是现场固定硬上限：max_bytes配置无上限，单record可超出；压缩旋转有临时共存。`capture_output=True`后只保留末12000字符，非流式内存/磁盘限制，也不约束FT自己的日志。 | 绑定实际log配置、单record限和旋转峰值；现有子进程调用点用有界capture/明确FT日志生产路径。不要以输出尾截断声称写入有界。 |
| cache/temp，W:9558附近；DIO:139、245、280 | task级D路径、TEMP/TMP等及cache目录已路由；`--cache none`可缩小本任务面，但不等于无临时/库缓存，目录路由不等于字节限。 | 所选任务固定cache none（若适用），审其确实会触达的cache/temp生产点及完成/失败退出最大保留量。不要新增全机writer平台。 |

## 原消费者如何接，不再增加抽象凭据

1. 原任务/input producer 从这一个固定输入和所选策略/引擎取得上述有限字节与文件数，填原 `D_storage_request` 的 bound及可复验 `bounds_source`，在 reserve/STARTED 前生成。原 LIVE:179附近 `bounds_cover` 当前仅核声明/覆盖字段，下一补点是验证这个固定来源及数量，不是再添一个无人签发的 true。
2. 使用实际卷 allocation unit，将各逻辑文件上界换成 allocated 上界，计目录元数据、同刻副本、atomic/temp峰值和旧pending风险。簇/峰值未知保持 UNKNOWN。监视后kill若无最大超调/退出写入上界，不能单独证明硬2GB。
3. 保留原2,000,000,000B业务日规则和完整scope一致性缺口。任务输出上界与8scope一致性是两件事；本次补P2没有提供全写者闭包，也没有让 `coherent_context` 变true。

Main已接的1B声明/8192B反例只证声明没有执行边界，不推出“每次输出必须OS quota”。依据原 `../../SOP_2.19_CANDIDATE.md`:215 与 `../OWNER_SOURCE.md`:56，必须守实际persistent/allocated业务日增长与失败保全；方法可以是这个固定任务的可证有限生产量，不必先证明任意未来策略无写入。源不够时只保持相应执行 HELD；无依赖Hub准备、固定输入/纯算术可继续。未运行回测或新任务。
