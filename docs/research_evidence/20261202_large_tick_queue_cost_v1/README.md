# LARGE_TICK_QUEUE_COST_V1：公开行情可行性证据

**状态：仅研究初筛；没有真实fill或收益，本账户实际手续费UNKNOWN。** 研究冻结main为`f95c7c9070a2bc4f42f91b2775f2e844a043fb14`。目录核验时main为`f5ea133e315e1f3dcc78576be612edadaaa6599f`；建议入`docs/research_evidence/20261202_large_tick_queue_cost_v1/`，不新增现役入口。

## 复跑与原件

运行`python replay.py`；需要保存回执时运行`python replay.py --check-out REPLAY_CHECK.json`。仅Python标准库、离线临时解压。`raw/*.json.gz.b64.txt`是**纯数据传输编码，不是新交易组件**；原始JSON逐字节保全，gzip mtime=0，base64每行76字符。manifest列原JSON/gzip/文本hash和目标文件映射。原分析脚本、原结果与FREEZE原样保留；COIN-M旁题小量输入仅为原脚本完整复跑。原始未压JSON仍在上游scratch原目录，未删除。顶层replay同时离线复算独立追加的五槽结果。

## 已测与参数

2026-12-02 09:45:58.706 UTC公开报价：819条；有效TRADING USDT为522加密永续+247 TradFi。相对最新报价≤5秒且双侧顶档各≥100USDT的187个加密永续中，63个spread>8bps、7个>14bps。费用仅敏感性假设maker2/taker5bps、佣金2倍；8bps对应双边maker费用，14bps仅费用比较尺度，**不是盈利门槛**。静止盘口maker在bid买、taker在bid卖毛收益为0。TradFi未套用该加密费用假设。

TLM初始spread21.645bps但报价已旧6.853秒，随后09:46:43.055 UTC深度spread10.817bps；5USDT名义最小买单5412枚，显示买一量484747枚约为其89.57倍，**不证明真实订单排位**。1000条聚合成交覆盖8956.473秒、151341.37USDT。完整原数见`FOCUSED_RESULT.json`及原结果。

## 来源与未证边界

行情均取Binance公共MCP的`exchange_information`、`symbol_order_book_ticker`、`order_book`、`compressed_aggregate_trades_list`；逐文件工具名/参数在manifest。两种公开方法来源：[真实做市实验论文](https://arxiv.org/abs/2502.18625)、[作者队列示例](https://hftbacktest.readthedocs.io/en/latest/tutorials/Probability%20Queue%20Models.html)。后者使用-0.5bps最高档做市返佣，不能套本账户；[官方费用FAQ](https://www.binance.com/en/support/faq/detail/360033544231)里的2/5bps也只是示例。

[官方TradFi公告](https://www.binance.com/en-IN/support/announcement/detail/bdd7d1dc164844eeabcda225b709a9d1)：12/03 03:30 UTC起约1.5h调整，底层休市且指数为Orderbook EWMA时premium index每点乘0.5，正常时段不变。这里只保公告与规则时点，未观察生效后行情；细项在`TRADFI_NOTICE.json`。

**下一验点：** Main先让原出题器查完整失败总账、科学身份与重开条件，再录入；本包尚未登记。固定AT/SPELL/GOAT未来30分钟，每10秒公开报价、每分钟深度和按ID补齐逐笔；先验宽spread持续率、事件年龄、显示量与成交流量级及取数成本。完整30分钟采集尚未启动。REST稀疏样本不能证明队列fill；连续L2/实测延迟/真实回执/资金费与滑点仍缺。没有开发双成本净正、前视/递归PASS或独立留出确认；不产生初次实盘、经济资格或加码资格，不改变执行授权。

## 独立追加：五个未来采样槽已完成

`future5_20261202T101433Z/`保冻结协议、21份完整工具响应及独立复算，未改初筛原结果。10:14:33.121 UTC冻结，实际10:14:46.609至10:16:38.122；首个间隔21.513秒，其余约30秒，偏差不回补。AT末槽较小顶档降到6.25USDT；GOAT仅3/5槽双侧≥100；SPELL仅2/5槽事件年龄≤5秒。三币都未支持事前“五槽均新鲜、spread>8bps、双侧≥100”的有限命题，不是经济淘汰。`bookTicker.time`是交易所Transaction time，事件年龄不等于响应传输延迟或通道活性判据；100USDT也只是观察比较值，不是实盘门槛。完整30分钟/L2仍未完成，详见子目录README。
