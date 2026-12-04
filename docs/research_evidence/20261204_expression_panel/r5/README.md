# R5：同一闭合面板只算一次，原行为逐点保留

运行键 `GPT-R5-20261204T0922-JST`，沿原 PR #1075；GPT 云端原型写域，Main 负责集成及现场采用。

## 结论与边界

最终候选为 B4，adapter SHA-256 `67316da43d7304c86794c0627cbb2c7b13febcf8542a1a082962be5c5ff34349`。它只在同一策略实例内复用完整相同输入的纯表达式计算；仍逐回调验证配置、全池数据与闭合证据。资金费表达式及不能证明快照安全的输入走原计算。共享算子、表达式核心、相位、TTL、仓位钩子没有修改。

缓存只用于可证明不可变的输入。可变对象、负零、复杂/陌生 dtype、非空 attrs 等保留原计算；不会为加速新增输入拒绝。快照的轴也独立复制。B4 相对 B3 仅删除 1,533 字节注释以满足原签包大小限制，两者执行 AST 完全相同；B4 的性能数字明确复用 B3 同 AST 原计量，没有冒充重新测量。

这是合成闭合面板、真实 adapter 回调及真实单文件构建器的工程实验。环境没有完整 Freqtrade；IStrategy 只有构造器桩，官方 dispatcher 另按原文件 AST 执行。完整 SDK、S24、经济资格和现场采用均不在本次 GO 范围。旧六式递归反例仍保留，并未被缓存修复。

## 冻结、数据、三臂

[外部冻结原帖](https://github.com/aba415319ming/quant-fabric/pull/1075#issuecomment-7396829744) 发布于 **2026-12-04 09:28:57 JST**，完整正文在 FREEZE.json。先看原代码，后读本轮别席意见；队首和自己的在途状态已用于接续，未伪称完全无上下文。

原基线 commit `114b09d12535c75b670a3bd9040f06b39a22ec33`；本轮 main 起点 `5360275ea0170ab07e569272243701a2099980ae`。种子 20261203，30 个明确合成币、从 2026-10-01 00:00 UTC 起连续 337 根小时线，六式，每式 30 个完整回调。完整输入 SHA-256 `908e6b70ac1e3deb9c3f5f4f57e2ac267e530a893fa3647546cbf6f96022fce6`，三次计量输入逐字相同。数据生成、顺序、窗口、阈值与成本缺口在 INPUT_FREEZE.json。

- A：原 adapter，每个币重复求全池表达式。
- B：完整有序帧、全部时钟、冻结参数一致时，复用本实例纯计算。
- C：完整输入 pickle.dumps 的 SHA-256 键；只序列化，不反序列化，用作对照。

通过条件是完整输出精确一致、已知输入变化失效、返回值不污染缓存，且整批墙钟至少快 2 倍。没有真实手续费、逐笔成交和资金费原账，扣双倍真实手续费及资金费的净收益、最大回撤、细筛转实盘时延全部记 UNKNOWN，未用合成利润补齐。

## 最后一次同窗计量（B3；B4 执行 AST 相同）

| 方案 | 180 回调墙钟 | CPU 秒 | 纯计算次数 | 回调/秒 | 进程累计峰值 KiB | 判定 |
|---|---:|---:|---:|---:|---:|---|
| A | 11.482356 | 11.472507 | 180 | 15.676 | 111500 | 基线 |
| B3 / B4 同 AST | 3.857662 | 3.851323 | 6 | 46.660 | 107880 | 2.9765 倍；限本实验 |
| C 原冻结版本 | 1.322998 | 1.323025 | 6 | 136.055 | 106068 | 更快，但正确性失败，不采用 |

单批隔离子进程计量，未报告置信区间。峰值含该子进程此前操作，不能据此断言节省内存。时间包括回调内取数、验证、键比较和快照，不含打包、输出序列化和后续对抗检查。每式仍读 900 次 peer；扩展字段规则仍做 30 次闭合回调。全部完整输出 SHA 相同。

原计划本轮独立新估 30 分钟，1/30 为首判 60 秒；没有查得同范围历史估时。该目标已失败，起点未重置，未将正常输入通过算最终通过。

## 失败全部保留

1. B1：Pandas deep copy 不递归复制 object 单元；同时间修改对象数值，原 A 分数改变，B1 沿用旧分数。原码、输入、输出保留在 experiment/b_v1 与 review/serialization_002。
2. B2：object 修复仍不足以保证正负零的逐位一致，原件保留在 experiment/b_v2、review/SIGNED_ZERO_OBSERVATION.json；B3 对负零走原计算。
3. B3：30 币包未超限，但 100 币六式实际生成 50,782–50,804 字节，原 A 均未超 50,000。B4 只删注释，不放宽限制；30/100/128 币六式实际生成和编译均通过。本组最大包为 48,081 / 49,271 / 49,775 字节。这不是任意更长表达式/币名均能装下的证明，仍由原构建检查判定。
4. C：原 A 接受的 lambda attrs 会导致序列化失败；两个同规则生成模块连续加载后，旧实例的 PanelSpec 序列化也会失败。两条最小反例均保留，C 未偷偷修版后覆盖失败。
5. 独审首份 serialization_001 的测试装置移除模块导致异常，保留原日志；修正测试装置后的 serialization_002 才用于 C 裁决。

独审来源与最终范围见 INDEPENDENT_REVIEW.md。已验 B3 436 组完整比较（含 60 个原本异常）、14 组边界、原 16 项回归及真实打包；B4 只按新差额核 AST、包大小及实际导入回调，不重复无关验收。

## 复跑和原件

环境：Python 3.12.16、pandas 2.2.3、numpy 2.3.5；原始依赖与文件哈希均在归档内。raw/INDEX.json 绑定分片、全档及 manifest。归档保留原输入、完整输出、所有失败源码/日志、独审原件和外部取数结果；重复内容去重，无失败删除。gzip/base64 只作已逐字回验的可逆转换，恢复时再次核全部文件哈希，脚本不会加载 pickle。

在本 PR checkout 下，用尚不存在的临时目录：

```sh
python docs/research_evidence/20261204_expression_panel/r5/unpack_evidence.py --output /tmp/qf-r5-evidence
python tools/benchmark_expression_panel_cache.py --original-root /tmp/qf-r5-evidence/experiment/original --candidate-root . --c-adapter /tmp/qf-r5-evidence/experiment/run1/c_source/producer/expression_panel_strategy.py --output /tmp/qf-r5-rerun
```

基准脚本的常规 PASS 不替代 C 的对抗裁决。要复跑原失败对照，使用归档内 review/check_serialization_boundaries.py 的 `--baseline-root`、`--equals-root`、`--sha-root`、`--output`，分别指向 experiment/original、experiment/b_v1、experiment/run1/c_source 及新输出目录。容量复跑用 experiment/check_bundle_capacity.py，保留原 B3 源作 AST 对照。每次新建输出目录，不能覆盖原运行。

## Main 原项承接及外部支路

Main 已在审4A / #1082 处理现场 0.5 核约 60 秒与 1 核约 25 秒的瓶颈；本席不另起 Hub 写者。本 PR 的局部加速不证明现场六份签包就是同一 adapter，也不能直接把本机 2.98 倍套到 Hub。采用前沿 #1075 原项接实际候选 SDK 与 S24；其他自身合格规则继续走已有实盘通路。

同意先解决决策时效。Claude 的整策略按包 SHA 常驻/只看新 K 线建议，缺完整状态、参数、全池输入与生命周期等价证据；本轮只采用纯计算层复用。TTL 60→120 未被本轮实验验证，原期限保持。Main 源码本来已有相同 revision/boundary 的决策复用，不能写成此前完全没有缓存。

新增外部取数原件：OKX history-candles 成功取得两根闭合 1m；Binance 同窗接口返回地区限制 451，错误原件保留。跨场所价格发现/偏离回归三臂草案在 runtime/external；只验证取数入口，未运行收益实验。由 Main 原数据路径补合法已有 Binance 同窗数据及实际成本，不请求密钥，不绕过限制。
