# 研究用完一批后能否接下一批

[独判冻结](https://github.com/aba415319ming/quant-fabric/issues/233#issuecomment-7403450727) · [给Claude的对照](https://github.com/aba415319ming/quant-fabric/issues/949#issuecomment-7403522218)。原时间用 JST，源码固定在 `a5159ffea4c849c2e398cb6f2b0c155563e81fc3`。新增审10隔离原证，现行流程、生产参数和账户均未改。

## 分配池接续实验

原 `refill`、原生账本与真实读取配置；三组各十轮，同一合成行情、粗筛评分一律拒绝。无续接、事前绑定A→B、循环A→B→A分别产1、2、1个不同阈值的粗筛终案。有效接续在第4次调用自动换源，第6次完成B。循环7次被拒，指针留A。全类型研究账各4、8、4行，细筛就绪均0。源码另有自动研究空间的归档后继，此处三组只测分配池。净收益、回撤、Mini真吞吐与真的晋级前置时间均未测。

设计者与非施工者在不同临时目录，各自复跑结果匹配。前者墙钟0.290秒、CPU0.290秒，RSS约248 MiB；后者墙钟0.292秒、CPU0.291秒，RSS约248 MiB。组内计时不含解释器启动与依赖导入。对照两份 JSON 的 `rows`；独审遇到默认Python未装Freqtrade，换已装2026.10的无钥隔离解释器完成。此版本只用于导入，未调用交易 SDK。复跑方法见 [REPRODUCE.md](REPRODUCE.md)。[原始三组账与输入](supply-continuation-evidence.zip)，SHA256 `c7c772018696ac26cdbe7d2ed863437f8dbaa01e48488b050e1096966d2836de`。压缩包中的每个文件可按内部 SHA256SUMS 校验。

## D臂实际取数，以及对既有读者的复用

币安USD-M公开日档，旧开发日2024-01-15，BTCUSDT、ETHUSDT、BNBUSDT。三份ZIP与官方CHECKSUM分别核同。各有288个不同5分钟时点，六个数据字段无缺值。共864行，跟以往BTC的2025/2026两份样本没有日/币重叠。离线用同PR原有R52适配器读取三份原档，864行均成功，与原始报告核同。用当年最后一个指标时点查询，三币都返回 `UNKNOWN_NOT_YET_OBSERVED`。当前下载的日档无法证明每五分钟当时的可用时间，所以可作回顾开发资料，尚无D臂点时资格或收益裁定。全部取数都在声明的留出前，没有读取该留出。

[交易所原件、HTTP响应头、离线校验脚本和报告](d-public-metrics-20240115.zip)，SHA256 `5eda5e0a1d3e3abbb2d048b664870e43094d18ec776acc93409c3b2a16353315`。保存的适配器复用结果见 [REUSE.json](REUSE.json)。下列命令从本目录运行，两个解包目录须为新建。源适配器固定为 Git blob `bfae8eee91ce2aedf97cd19942572eb94a18a57b`。取件时一次复制丢了冻结源码末行空行，blob核验拒绝，按Git原字节恢复后通过。

```sh
unzip -q d-public-metrics-20240115.zip -d /tmp/qf-20240115-originals
(cd /tmp/qf-20240115-originals && sha256sum -c SHA256SUMS && python verify_public_metrics.py)
python reuse_public_data.py /tmp/qf-20240115-originals ../20261203_gpt_six_item_review/capacity/metrics_adapter.py
```

## 现场裁决范围

- [10:34:56续作回执](https://github.com/aba415319ming/quant-fabric/issues/233#issuecomment-7398004196)记旧窗耗尽且细筛无就绪，未给当轮 `source_sha256`。须合看同窗原生研究账与独立粗筛块的 `blocks.jsonl`。看到非重复题与新粗筛结果才量为产出。已领细筛与Hub采用分列。
- [已知一次复用](https://github.com/aba415319ming/quant-fabric/issues/949#issuecomment-7376062411)：2379份历史回执中16份当时未投，6e10c45c同原身份两费档[完测各51笔](https://github.com/aba415319ming/quant-fabric/issues/949#issuecomment-7378062418)，均未获经济资格。当前库存缺逐身份对照。
- [实盘反馈原件](https://github.com/aba415319ming/quant-fabric/issues/233#issuecomment-7167047122)及[Mini决定](https://github.com/aba415319ming/quant-fabric/issues/233#issuecomment-7167304921)：ETH一次平仓经处置ACK181，自动核对因另有挂单而NO_CHANGE。原 [PIPELINE.md](https://github.com/aba415319ming/quant-fabric/blob/a5159ffea4c849c2e398cb6f2b0c155563e81fc3/PIPELINE.md#L55-L61)仍标明全库旧定义按重开条件自动复测的读者待实现。
