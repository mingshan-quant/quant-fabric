# 资金曲线反例：逐腿成本归因不能代替原策略重估

## 结论

采纳 [GPT原帖7382289099第5项](https://github.com/aba415319ming/quant-fabric/issues/233#issuecomment-7382289099) 的反例。现有 `cost_reprice.py` 的输入是调用者给定的闭合腿和数量；它计算**同一给定仓量路径**的成本分解，不能冒 `alpha_factory` 在新费率下按原信号重跑后的净额或排名。原文件未改，仍SHA-256 `8e13bfd15823c1c4e79e7893c2e22c325084ee9639196e07d2005844ad4da49b`。

本次直接调用冻结main的原函数，新增一个不重跑出题的固定信号桥接。实际24h/168h/七组错峰原始数组仍未取得，原正数与best仍UNKNOWN。

## 原源码证据与两层影响

基线为 `bf49c2d0289faf9b133043571f0c9f0e344c8a52`。

1. [alpha_factory.py `_account`](https://github.com/aba415319ming/quant-fabric/blob/bf49c2d0289faf9b133043571f0c9f0e344c8a52/tools/alpha_factory.py) 按每期当前权益计算 `net = eq * g`，然后 `eq += net`。改费用会改变下一期可用权益，后续毛收益、费用和资金费金额都随新仓量变化。
2. [vec_panel_screen.py `ExecutionRisk`](https://github.com/aba415319ming/quant-fabric/blob/bf49c2d0289faf9b133043571f0c9f0e344c8a52/tools/vec_panel_screen.py) 已在首期分配中使用 `allocation = 0.98 / (1 + fee_bps / 10000)`，因此不仅第二期复利不同，首期仓量也随费用变化。换手模型 `turnover_notional` 还按新权益、保留仓名义与手续费重新求可负担仓量。

脚本要求 `--repo-root` 指向冻结工程checkout，直接读其 `tools/alpha_factory.py` 与 `tools/vec_panel_screen.py`；导入前校验Git blob与真实导入路径，不改原函数、不注入替代实现。factory blob `f7b5282f2d44d3e37b25173dedea701d178d9f65`；vector blob `1ff370fb97b4bc137cc091e9cdf829a35ed7e5c2`。逐文件SHA-256也在结果中。当前scratch的capital_source仅为本地源码快照，交付不必复制这两份工程文件。

## 精确反例与实际运行

第一组是明确的**合成 `_account` 层反例**，本金100，每期已聚合毛收益率0.1、用于费用的进出名义倍数2.1，两期信号固定。它隔离复利差额，不冒整个Book的仓位约束。

|口径|两期净额USDT|
|---|---:|
|原35bp资金曲线|19.38840225|
|固定旧35bp仓量，仅把费用改10bp|20.487043500|
|原`_account`按10bp重算资金曲线|20.538441000000006|

比较对象若净额20.51，旧仓量归因将本候选排在其下，原账户重算排在其上。第二期本金分别109.265与109.79，差0.525；乘第二期新净收益率0.0979，形成约0.0513975的最终差额。这已足以推翻“只改逐腿费即可得到新策略排名”。

第二组是另一个明确的**合成完整Book输入**：两币、两期、固定得分及选边，原价格、资格掩码、成本覆盖与资金费事件原样复用。35bp与10bp分别新建原Book并运行，未调用出题器或表达式评价。

|原Book模型|35bp净额|10bp净额|
|---|---:|---:|
|full_rotation|18.983697603678607|20.103704376742144|
|turnover|19.69636205502961|20.30859542764928|

此第二组含原引擎现金预留与一个非零资金费事件，所以不能混同上一组数字。首期每腿名义由48.82909815645241变为48.95104895104895；原始资金费事件保持相同，实际资金费金额随新数量由原引擎重算，不能把旧绝对资金费金额冻结在新仓量上。七个检查组覆盖：旧账户手算核同、固定旧量精确值、新账户精确值、20.51排名反转、首期仓量变化、两种原模型固定信号重算、异币成本输入明确拒算。

## 最短可用桥接与剩余缺口

```bash
cd /workspace/scratch/e4133de00b75/cost
python capital_path_probe.py --repo-root capital_source
python capital_path_probe.py --repo-root capital_source --input capital_path_synthetic_input.json --output capital_path_bridge_replay.json
```

第一个命令重现合成反例和两种Book模型，保存 `capital_path_probe_results.json`；会按同值写合成输入。第二个命令只重算所给固定S输入，不重写合成输入；独立复核可把output放自己的目录。仓库交付后把capital_source参数换成冻结工程根目录（在根目录运行时为`.`），无需附带原源码副本。

真实候选使用同一输入合同：原毫秒时钟、symbol顺序、open矩阵、原资格掩码、资金费原事件、cost_known、原决策行上的frozen_scores及R/q/start/end/min_n/capital/fees/verified_settlement_marks。先用旧标量费率复现原结果，再以新标量费率重新实例化原Book并 `run(frozen_scores)`。不能调用factory重新筛去重、重开留出或改候选ID集合。输入的真实性及冻结全集仍须上游认证。

**逐币、逐时spread尚未接入原引擎。** 当前Book/ExecutionRisk只有标量fee_bps，且用于收益、首期额度、资金费现金检验和换手可负担量；没有bid/ask或逐币费率输入。新桥接收到per_symbol_spreads或per_symbol_fee_rates时直接返回 `UNKNOWN_UNSUPPORTED_COST_MATRIX`，净额null，不偷偷压成平均费率，也不把标量佣金重算冒完整执行成本。

要完成原要求的“双倍实测手续费＋逐币价差”，还须在独立候选评价改法中冻结每腿参考价及可执行买卖价、手续费名义、仓量/现金限制、退出与资金费数量口径，再复算；仅给每期净收益减一个平均spread并不足以证明原语义核同。实际历史bid/ask与逐币实费也仍缺件。旧三方案与网格结果维持UNKNOWN，本轮合成数字不计新策略盈利或经济资格。
