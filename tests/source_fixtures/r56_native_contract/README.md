# R56 原生合同独立差分

固定执行类读取已签规则/净目标数据是主路。仅未签约迁入该合同的旧规则，才需要保完整原退出上下文。本探针证明同类同 K 线模型更新可由原分析函数刷新，且现 main commission 闭包会拒绝未经新来源绑定的模型替换；不创建新 SDK、服务或订单路径。

```bash
python tests/source_fixtures/r56_native_contract/independent_probe.py \
  --main-root /path/to/quant-fabric-frozen-main \
  --freqtrade-root /path/to/freqtrade-official-source \
  --output docs/research_evidence/20261203_gpt_r56_lifecycle/external_native_contract_probe_result.json
```

输入根目录按上游仓库原路径组织：quant-fabric 为 `b603b7bd79ad27c782199856fa50341de6b62607`，Freqtrade 为 `5defb92b6064de80c19c197f7d7668015118f4ba`。无需安装 Freqtrade 包，需要 Python 与 pandas。脚本先固定核4份实际执行源的 Git blob；不匹配即停止；优化模式直接拒绝，防源hash及测试断言被关闭。

10项通过：custom_exit不足保ROI、custom_roi与静态ROI取低值、退出价格/TIF/confirm归属、timeout归属、成交回调及止损归属、共享分析缓存覆盖、独立缓存、旧币池视图、同K线模型一次重分析、main commission冻结冲突。未重跑旧39/20。

所有 Trade、交易所、费用/认证读取边界为明示合成夹具；执行的是已核hash的原方法体，到模拟下单边界即停止。没有网络、生产状态、账户或密钥操作，不是现场三仓接替或真实收益证据。

完整原输出及官方对碰说明在 `docs/research_evidence/20261203_gpt_r56_lifecycle/external_native_contract_probe_result.json`、`external_native_contract_review.md`；报告带实际脚本 SHA256。上游官方源按 GPL-3.0 许可，原件定位见说明，不在此重复复制源快照。
