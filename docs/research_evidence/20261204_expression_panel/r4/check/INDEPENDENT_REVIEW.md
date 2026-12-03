# R4 闭合字段适配独立复核
席位：GPT 云端非施工者；2026-12-04 04:04 JST；未读本轮 GitHub 作者评论，仅新增测试/证据。
结论：V2 局部工程接线 PASS；未安装运行官方 SDK，不签经济资格或实盘 GO。
冻结：Main 原件头 d4701e2e439a9a8b24881d6cf568c3e8f637477b；先写独判 `INDEPENDENT_FREEZE.md` 再接触实现。
候选：adapter SHA256 b65fb7860601f08589cb42c02f20667a6b090cb0a628ea461b47a33e4a0bdf8a；core ef8af5bc8dab4189ea113565319e28566d20c7e3655fbde5b98abb27ec815f83。
独立执行原 Main closed_panel_rows、ClosedPanelWitness、RuleDataProvider、closed_panel_snapshot、_signals AST，调用候选实际回调。
固定 seed20261203、30币337根开发样本；另336根闭合样本使 Main 最新行处于成熟调仓点；五个扩展表达式的原字段→alpha数组、分数、多空集合逐值全等。
仅 quote_volume/count/taker_quote 依赖暴露 callable；OHLCV、high/low、funding-only 无新增闭合面板门。
缺币/缺行/重复/OHLCV冲突拒绝，形成中K线不混入，同小时额外字段修订隔离，错边界及池参改写拒绝。
原 SDK dispatcher AST（Git blob 2df5679398681559754b74559aae5154630f1149）对同 timestamp 扩展数据重算，信号由空转多；与 Main 冲突隔离分支分证。
首版实际失败保 `FIRST_FAILURE.json`：quote_volume 2006/10110值不等，_signals trade_size分数差2e-16；源串962.6666844884367经pandas解析偏1ULP。
V2恢复原loader float解析语义，不改算子/容差；7项测试8.488秒PASS，完整原输出和哈希见 `ADAPTER_TEST_OUTPUT.txt`、`ADAPTER_TEST_RESULT.json`。
依赖桩：SDK基类构造、StrategyResolver加载、生命周期/信号读取、dispatcher validator/wrapper；没有模拟订单、真费/资金费或收益资格。
限制：原共有算子 recursive 失败仍保留；本次只核差额，不代 Main 官方SDK、真实候选/签包/Hub采用与消费者读回。
复跑：`python r4/check/test_closed_panel_adapter.py`（cwd为本会话工作根）。
