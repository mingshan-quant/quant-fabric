# R56：真实消费者的带仓接线反例

此测试直接编译冻结源文件中的原方法，不改方法体。它使用明确的策略／交易所边界夹具，以及真正的临时 SQLite 数据库；不连接交易所、不启动交易引擎、不访问生产目录。

在本 PR checkout 根目录运行，无第三方依赖：

```bash
python tests/source_fixtures/r56_runtime_consumer/run_probe.py
```

默认使用本仓消费者及 PR1056 已保留的官方 Freqtrade fixture。若源文件在其他目录：

```bash
python tests/source_fixtures/r56_runtime_consumer/run_probe.py \
  --main-root /path/to/b603-checkout \
  --freqtrade-source /path/to/freqtrade/freqtradebot.py \
  --output /tmp/r56-runtime-consumer.json
```

原方法与必要辅助源均先校验完整 Git blob；不同目录不影响验证。不要使用 `python -O`，runner 会拒绝禁用断言的运行。

| 源 | 冻结 Git blob |
|---|---|
| quant-fabric b603b7bd，executor/freqtrade_supervisor.py | 39a7cd7b0e0a38f33ecfb7751fbe588fc23fb34e |
| quant-fabric b603b7bd，executor/execution_environment.py | a83c22bf9ce5054b32873614964fc4f1f625057d |
| Freqtrade 5defb92b，freqtrade/freqtradebot.py | 1087e90854d4b3233e05f23c9b80098538626b57 |

## 检查的实际行为

1. 仅到 `execute_trade_exit` 才选择原 A 规则时，当前 B 已先决定不退出，A 路由根本不达。
2. 提前到 `handle_trade` 之前选择 A，可让原 A 的 timeframe、退出检查和确认共同抵达 `reduceOnly=True` 的下单边界，测试在此停止。
3. `manage_open_orders` 另读当前策略的超时规则；只包正常退出不能保护该分支。
4. `_update_trade_after_fill` 另调用 `order_filled` 并重设止损；只包正常退出也不能保护它。
5. main `collect_native` 对两笔同属 A 的临时仓位通过，对合成 A/B 混合策略仓位报 `native_trade_binding`。两次读取均不改数据库字节。

输出 `PASS` 表示这些源反例与预期一致，不代表已修复、更不代表生产带仓接替已通。完整引擎加载、真实原仓归属、行情分析缓存与 LIVE 准入仍须 Main 在原消费者接线验收。

## 固定类＋签数据主路的追加反例

旧退出路由是未迁移 legacy 仓的退路；当前主路建议为固定类读取签名规则数据。以下追加测试证明类名相同仍须接原 LIVE source、WorkerPermit 和反馈契约：

```bash
python tests/source_fixtures/r56_runtime_consumer/same_class_source_probe.py
```

可用 `--main-root /path/to/b603-checkout --output /tmp/r56-same-class.json` 指定源和输出。此脚本额外读取原 `account_gate_v1.py`、`account_native_client.py`、`feedback_v1.py`、`position_policy.py`、`daily_probe_ctl.py`、`producer/contract_v1.py`；每份先核完整 Git blob。A/B 为同类同策略源码、不同参数／包的合成记录，不冒已签包或生产准入。

施工地图与缺失契约见 [runtime_handoff.md](../../../docs/research_evidence/20261203_gpt_r56_runtime_consumer/runtime_handoff.md)，冻结原输出见 [runtime_consumer_probe_result.json](../../../docs/research_evidence/20261203_gpt_r56_runtime_consumer/runtime_consumer_probe_result.json)。
