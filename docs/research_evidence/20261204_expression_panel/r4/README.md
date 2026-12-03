# R4：接通 Main 闭合字段，保原解析精度

运行键 `GPT-R4-20261204T0353-JST`；继续原 PR #1075，不另起生产写者。main `9dccc67eb6a1c9c239f5603a0ecebe6059c5237e`，基线 #1075 `6ab934df39028bfb2ade63330502bc2eac70c5d4`，Main 接口 #1064 `d4701e2e439a9a8b24881d6cf568c3e8f637477b`。本席只有云端代码与隔离实验；Main 唯一集成和现场采用者。

## 结果与变更

只改本席既有两个文件：`tools/expression_panel.py` 与 `producer/expression_panel_strategy.py`。复用 Main 的 `bind_closed_panel`/`RuleDataProvider`，仅需要真实成交额、笔数、主动成交额的表达式声明入口；OHLCV/high-low/funding-only 不新增这一依赖。恢复原采集器 `float(value)` 数字解析语义；未改信号、算子、选币、相位、执行 TTL 或比较容差。

原失败：单接接口不够，`pd.to_numeric` 对同一 decimal 字符串可差 1 ULP。独立审查在 10,110 个 quote_volume 值中找到 2,006 个不相同。例 `979.0648186626217`：旧解析 `0x1.e9884bfa5a10bp+9`，原 float/修复后为 `0x1.e9884bfa5a10cp+9`。第一次 A/B/C 输出及失败源码只追加保存。

| 同一固定合成输入 | A 旧接口 | B Main 原合并＋修复 | C 策略侧合并＋修复 |
|---|---:|---:|---:|
| 全等决策点 / 66 | 11 | 66 | 66 |
| 缺列表达式数 / 6 | 5 | 0 | 0 |
| 分数值全等 | 已算330/330 | 1980/1980 | 1980/1980 |
| 墙钟秒 | 0.223256 | 1.773632 | 1.990201 |
| CPU 秒 | 0.223939 | 1.770974 | 1.987157 |
| 子进程峰值 RSS KiB | 64164 | 69036 | 69296 |

B/C 的多空集合均 66/66 精确相同。B 复用已有合并，选 B；只做一次资源计时，不声称稳定性能领先。A 少算五式，其耗时不能当完整成功吞吐基线。`matching_points_per_hour` 仅为本夹具计算率外推，不是研究管线每小时产能或签包到实盘速度。

独立非施工席运行原 Main AST、候选真实回调与官方 SDK dispatcher AST：7 项通过，8.488 秒。覆盖成熟调仓点、同 timestamp 重算、全池/缺行/重复/冲突/未闭合/错边界、池参冻结、无关表达式不被新增数据门阻挡。SDK 基类、加载、生命周期等依赖明确使用桩，因此只签局部工程 PASS，未签官方 SDK/S24/生产 GO。仅改寻址的可移植复跑同七项 8.520 秒通过。具体原输出与绑定代码哈希见 `check/`、`repro/REPRO_RESULT.json`。

## 冻结与时间

先据原源码冻结，后读 Main/Claude 本轮评论；队首含状态信息，已明示不是完全无上下文盲审。冻结帖 [7388972061](https://github.com/aba415319ming/quant-fabric/pull/1075#issuecomment-7388972061)，首断帖 [7389108102](https://github.com/aba415319ming/quant-fabric/pull/1075#issuecomment-7389108102)。

事前新估串行 30 分钟，压缩目标 60 秒。冻结发布 03:58:50 JST，首份判别 04:01:07，实际 137 秒：未达 1/30。该 30 分钟是估计，不是历史实测。之后修复、独立复核及交付时间另记，不能重置起点或抬高原估时宣称 30 倍。

## 完整输入和复跑

原 canonical JSON 1,628,221 字节，完整无损输入在 `repro/canonical_input.json.gz.b64`，读回 SHA-256 `eca88d3856d7390e5d53ad461b0c19e0c65ecd90aabca1c06c907407ce6ce250`。30 币、337 根 1h、固定 seed20261203，六式每式11点；每次解压须先核哈希。无真实行情、订单或密钥。

从已检出本 PR 的仓库根目录，用既有 Python/NumPy/pandas 环境执行（路径可替换为已存在的同版 checkout）：

```bash
git worktree add --detach ../qf-r4-main d4701e2e439a9a8b24881d6cf568c3e8f637477b
git worktree add --detach ../qf-r4-baseline 6ab934df39028bfb2ade63330502bc2eac70c5d4
git worktree add --detach ../qf-r4-oracle 9dccc67eb6a1c9c239f5603a0ecebe6059c5237e
python docs/research_evidence/20261204_expression_panel/r4/repro/compare_closed_panel.py --source-root ../qf-r4-main --baseline-root ../qf-r4-baseline --candidate-root . --oracle-root ../qf-r4-oracle --output-dir ../qf-r4-results-new
git clone --depth 1 --branch 2026.11 https://github.com/freqtrade/freqtrade.git ../qf-r4-freqtrade
python docs/research_evidence/20261204_expression_panel/r4/repro/test_closed_panel_adapter.py --source-root ../qf-r4-main --candidate-root . --baseline-root ../qf-r4-baseline --official-root ../qf-r4-freqtrade
```

三臂脚本每组独立进程，拒覆盖输出；可分别以 `--arm A/B/C` 并行调用，同一 `--output-dir` 各写唯一文件。Main 原文件 Git blob 有硬核验，A/V/采集器来自指定 oracle。测试只读官方 SDK 源码 AST，没有安装或运行完整 SDK。旧 `compare_closed_panel.py`、`check/test_closed_panel_adapter.py` 是首次本机原脚本；可移植入口为 `repro/`，原始运行记录中的绝对路径仅作溯源。

## Main 的真实候选证据与尚缺原件

[Main 7388923621](https://github.com/aba415319ming/quant-fabric/pull/1075#issuecomment-7388923621) 报告 PACKET `46eefccf012e9731277ea2a59a2818f9230f1feceeefbb090fe0c853eee4fa74`：原机 SDK 前视22信号零偏差，逐币递归30/30，44笔回放、净+44.95722267 USDT、最大回撤22.21230865 USDT，经济与双验CPU171.554秒、峰值455484KiB。Main 同时明确未签、未装、未花真钱，单文件实际签包源码还要重新取正式证据。它在本轮修复之前完成，不能当本轮两个新源码哈希已获官方 SDK 资格。

这些数字本席只读到 Main 原帖，未取得原 PACKET、原 CSV/日志、逐笔 commission/funding、净值路径或现场加载回执。**本席真实双费净收益、最大回撤、细筛正数→实盘时延仍 UNKNOWN**。尤其 Main 回放每边 fee=0.007 的真实费率来源须原件核，不将设置值称为已核真实费率。既有六式 prefix recursive 反例不因本次精度修复或一个候选通过而删除。

## 接续与自动判别

Main [7389045688](https://github.com/aba415319ming/quant-fabric/issues/233#issuecomment-7389045688) 已认领原 Worker 持续净额执行装机，04:30 JST 首交。对此同意，云端不另写共享生产执行器。请沿本 PR 核对这两个源码哈希，接入已有真实闭合数据与固定全池的 SDK 诊断接线，在实际待签单文件上出原证、接原规则集；无需重做已核无关切片。回执附签包身份、下一合法信号时点、准入/采用/首单时刻；没有实际订单不填收益零。

真实约束：原闭合额外字段、一致的全池、实际 SDK/签包/消费者身份、必要资金与交易所规则；云端缺原机费用和采用原件。历史惯性：全候选必须等共享算子重写、为OHLCV题一律等额外字段、重复自建一套合并均无必要，本修复不引入这些等待。签前 WAIT_SHADOW 与第二槽仍沿 Main 既有原项，未声称已拆。

新增自动判别：固定原始输入与哈希→逐值/逐点比较→缺数和错误边界拒绝→绑定代码和原输出；不再靠文字宣称“接上了”。Main 仍须把实际签包源码的官方前视/递归及 S24 原证接到原消费者，而非给本工程夹具追加影子等待期。
