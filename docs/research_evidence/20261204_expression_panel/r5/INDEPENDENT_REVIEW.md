# R5 独立复核：本次纯计算缓存差额可采用

## 结论与版本

**局部工程结论：GO，限本次同一策略实例内的纯 `evaluate_panel` 结果复用。** 对最终 B4 已核到的本次差额，没有尚未结案的阻断反例。该结论绑定下列实际源码，不外推 SDK、S24、生产加载、实盘效果或盈利能力。

- 原行为：PR 原头 `114b09d12535c75b670a3bd9040f06b39a22ec33`；adapter SHA-256 `b65fb7860601f08589cb42c02f20667a6b090cb0a628ea461b47a33e4a0bdf8a`。
- 最终 B4 adapter：`producer/expression_panel_strategy.py`，SHA-256 **`67316da43d7304c86794c0627cbb2c7b13febcf8542a1a082962be5c5ff34349`**。
- `tools/expression_panel.py` 未改，SHA-256 `ef8af5bc8dab4189ea113565319e28566d20c7e3655fbde5b98abb27ec815f83`。
- B3 行为实测版本：`d04f5b0675310bcb4a132fb969fbee79c252d23a23f1a0045a7ab84b8c923761`。B4 只删注释；完整 `ast.dump(include_attributes=False)`（包括 docstrings）与 B3 逐字同一，AST SHA-256 `14d68ea2516dddd7906ee1c8dd7ff98c65e6b0dd52aa42894040a5c37d98bf67`。core 字节亦相同，证据见 `bundle_final/RESULT.json`。
- 复核前规则：main `5360275ea0170ab07e569272243701a2099980ae` 的 AGENTS/SOP；原件 Git blob/文件 SHA 见 `SOURCE_MANIFEST.json`。独立判断与推翻条件在读取候选及作者结论前写入 `INDEPENDENT_FREEZE.md`。

## 已验行为与证据复用

| 核验 | 实际执行版本 | 结果 | 原件 |
|---|---|---|---|
| 固定 seed 20261203、30 币、337 小时、六式的完整差分 | B3 | 436 个观察全一致；其中 376 个成功输出、60 个原有异常观察 | `run_final/RESULT.json` |
| 可变对象、native/object 负零、原始十进制字符串及普通数值复用 | B3 | 14 个观察全一致；危险输入每次走原计算，字符串/普通数值重复输入保留命中 | `boundary_final/RESULT.json` |
| 原 `tests/test_expression_panel.py`，含官方 dispatcher AST | B3 | 16/16 通过，无跳过 | `FINAL_ORIGINAL_TESTS.stderr.txt` |
| B3 → B4 完整 AST/core 一致性 | B4 | 完整 AST 相同，core 字节相同 | `bundle_final/RESULT.json` |
| 六式 × 30/100/128 币实际构建 | B4 | 18 个候选包全可 compile 且小于 50,000 bytes；对应原 A 同构建留存 | `bundle_final/RESULT.json` 与同目录包文件 |
| 最大 128 币包真实导入后两个 pair 回调 | B4 | 完整输出/事件一致；纯计算调用 `[1, 0]` | `bundle_final/SMOKE_*.pickle.gz` 及 `RESULT.json` |

六式为 `ret_24h`、`trade_size`、`trades`、`taker_imb`、`rank_mul(ret_24h,trade_size)`、`delta(trades,6)`。资金费另外作为必要输入边界检查，不列为替换六式的额外性能样本。

B3 的 436 个观察复用 `run_001` 先执行并保存的原 A 输出；复用前核原源码、fixture、Python/NumPy/Pandas 环境以及压缩文件/解压内容 SHA。没有为修复重新制造预期。DataFrame 比较包含完整列、索引、dtype、精确数值及浮点字节；另核输入 SHA、callback/peer/funding 的完整调用事件和异常类型/消息。输出 pickle 同时含调用计数等观察元数据，因此 A/B 整个文件 SHA 不要求相同，不能用文件 SHA 的差异误判数据帧差异。

以上 14/436/16 的行为证据**通过完整 AST 同一关系复用于 B4**；没有把它们描述为 B4 新执行的整套测试。性能亦只沿 root 的 B3 `r5/experiment/run3/RESULT.json` 同 AST 证据复用，本席没有作 B4 新计量。独审回归与施工者 run3 计量错开运行，避免 CPU 争用污染该计量。

## 最终包容量

使用相同 builder、相同冻结 spec 格式，币名为 `P00/USDT:USDT` 起的固定序列。该表只覆盖这些实际构建；不同币名长度、表达式及未来增加代码仍以实际包字节为准。

| 币池 | 原 A 六式最大值 | B4 六式最大值 | 距 50,000 上限 |
|---:|---:|---:|---:|
| 30 | 46,479 bytes | 48,081 bytes | 1,919 bytes |
| 100 | 47,669 bytes | 49,271 bytes | 729 bytes |
| 128 | 48,173 bytes | 49,775 bytes | 225 bytes |

未提高原有 50,000 上限。128 币容量结论包含真实构建与两个导入回调，**没有冒充 128 币完整市场或性能测试**。

## 为什么本次差额可采用

缓存由策略构造器建立在实例内，key 检查冻结 spec、完整有序 clocks 和按冻结 pairs 顺序排列的完整输入帧快照。每次调用仍执行原 settings/clock 检查、`_closed_panel`、全池 DataProvider 读取和资金费 provider 读取；只在已核输入可安全比较且相同时跳过纯计算，不复用整个 SDK 分析信号或之前返回的 dataframe。

原位修订其他币 close/quote/count/taker、缺币/补回、缺小时/补回、NaN/恢复、单 ULP、clock 子集与顺序、参数/币序配置变化、返回 dataframe 被改、原不可用输入及 callback 拒绝，均按冻结 A 行为核对。资金费表达式绕过缓存，因此同 clock 的事件或 coverage 改变不会仅按时间复用。

最终 guard 对未知/可变对象、非空 attrs、不能证明安全的 dtype/axis、负零及 complex 等情况直接沿原 evaluator 执行，不新增输入拒绝。安全 object 单元采用严格类型白名单，避免可变子类冒充普通标量；快照对 axis 亦作独立深复制。14 个针对性观察已证可变 close/count 与两种负零不会再留下旧分数；普通数值及原始十进制字符串仍可复用。

## 已发现失败与处置

1. **B1 `e386…1d1` 可变对象旧信号：拒收。** 原 core 接受 `__float__` 对象，但 pandas deep copy 留有同对象引用；原位修改使 A 改分/改方向而 B1 留旧值。独立原件 `serialization_002/RESULT.json`。B3 用旁路保留原行为，14 项实测关闭。
2. **B1 native 负零符号位丢失：拒收该位精度行为。** A 在 count `+0.0 → -0.0` 后输出负零，B1 缓存仍给正零。原件 `SIGNED_ZERO_OBSERVATION.json`；B3 的 native/object 两路径均核到 `8000000000000000`，关闭。
3. **C `9326…8a63` 新序列化拒绝：该版本拒收。** 原 A/B 接受的 peer.attrs lambda 在 C 抛 AttributeError；同 spec 双 bundle 正常载入后，首实例因 PanelSpec class identity 在 C 抛 PicklingError。`serialization_002` 留完整输出、错误栈与真实生成包。未把合成反例说成现场已发生。
4. **B3 100 币包超限：拒绝外推到该容量。** 原 A 的 100 币六式全部低于 50k，B3 为 50,782–50,804 bytes。原件 `bundle_sizes_B3/RESULT.json`。B4 仅删注释且 AST 完全相同，重新构建 30/100/128 后关闭该回归。
5. **复核脚本首次 bundle 复现错误：原件保留，不计候选故障。** `serialization_001` 的 `patch.dict(sys.modules)` 曾错误恢复整张模块表；修正为保留真实模块注册后，`serialization_002` 才用来裁决 C 的双包问题。

未删除或改写旧通过记录、旧失败输出或失败版本；`run_001` 常规通过并不抵消之后的具体反例。

## 复跑与交接

复跑脚本只接受普通 checkout 参数，不硬编码本机路径：

```bash
python r5/review/check_boundary_fix.py \
  --baseline-root "$ORIGINAL_CHECKOUT" --candidate-root "$CANDIDATE_CHECKOUT" \
  --expected-adapter-sha 67316da43d7304c86794c0627cbb2c7b13febcf8542a1a082962be5c5ff34349 \
  --output r5/review/new-boundary-run

python r5/review/check_adapter_cache.py \
  --baseline-root "$ORIGINAL_CHECKOUT" --candidate-root "$CANDIDATE_CHECKOUT" \
  --expected-adapter-sha 67316da43d7304c86794c0627cbb2c7b13febcf8542a1a082962be5c5ff34349 \
  --output r5/review/new-full-run

python r5/review/check_bundle_sizes.py \
  --baseline-root "$ORIGINAL_CHECKOUT" --candidate-root "$CANDIDATE_CHECKOUT" \
  --expected-adapter-sha 67316da43d7304c86794c0627cbb2c7b13febcf8542a1a082962be5c5ff34349 \
  --reference-root "$B3_CHECKOUT" --counts 30 100 128 --smoke-largest \
  --output r5/review/new-package-run
```

这里列命令供普通 checkout 复取，不要求 root 在归档前再次执行。原始测试可用同测试文件已支持的 `QF_TEST_SOURCE_ROOT`、`QF_TEST_CANDIDATE_ROOT`、`QF_TEST_FREQTRADE_INTERFACE` 指向对应冻结件。

Freqtrade 未安装；adapter 使用最小 IStrategy 基类桩。官方 `2026.11/interface.py` 的 Git blob 精确核为 `2df5679398681559754b74559aae5154630f1149`，但只提取原 dispatcher AST 执行；这不构成整 SDK 运行。下一步由 root 统一归档/提交，之后实际消费者加载版本与工程后效按既有流程读回。本席不再扩大验收，并停止写入。
