# 历史用户运行材料；真钱OFF

本文只保留历史示例，不是现役操作约定或启用卡。现役依根[SOP](../SOP.md)及有效Owner原令：真钱OFF，S23不启动每日真钱诊断；原1倍/单笔≤50USDT等更严边界不放宽。旧098状态不代表当前TEST状态，当前运行核原账与02。

历史每日诊断曾约定为ETH/USDT:USDT优先，运行时相容性失败才考虑BNB/USDT:USDT；1倍杠杆、单笔名义不超过50USDT。旧BTC诊断约定已被替代。当时相容性、有效执行窗口、原生订单写者绑定、模拟/撤回回执及现场绝对路径未全部验收，当时没有可执行的每日真钱启用卡；现有daily_native_ctl只接受TEST，并会拒绝LIVE。不得把下面的单次BNB源码示例当成每日诊断命令，也不得据本文启用资金。

已有真实密钥仅在Owner启用后的运行账户按受保护引用加载；工程与dry-run不读取、不复制、不要求重新安装。下面单次探针/BNB材料仅保留为旧Source候选，Main不执行真钱。每日真钱软件完成、现场采用与Owner真实启用/订单回执须分别留证。

旧098停止时的历史TEST接续：旧098诊断已精确保账停止，原UNVERIFIED、订单/风险账与保留占用不改。停止证明及当时静默核验只支持新版本的有限准入准备，不授权重启旧诊断、延长旧窗口或刷新旧proof。新目标、固定源码采用、新鲜运行证明和模拟开平仓须另行实测；未取得这些回执前，不能将TEST控制命令当作恢复或真钱启用方式。

下列为当时的Source候选材料。签名收包、Freqtrade策略隔离加载、Owner规则系统绑定、真实下单验收分别记证；`paper_bot`实测不代收到策略过门。Main不得运行安装密钥/真钱命令，不读取用户密钥文件。

先在Hub现有Python执行无密钥纸面探针：

```sh
python3 executor/paper_bot.py --db /absolute/owner-paper/paper.sqlite3 --probe
python3 executor/paper_bot.py --db /absolute/owner-paper/paper.sqlite3 --observe-seconds 60
```

预期挂单OPEN_ORDER→撤单CANCELED、开/平FILLED、RECONCILED、注入reconciliation_mismatch后新开仓REJECTED；平仓/撤单/对账仍可运行。此探针独立取币安USD-M实时行情，无交易密钥，不import上传策略、不证盈利。停止producer上传后也须实际观测，不用单元测试代替该验收。

真钱单次测试须用户在Hub原生终端自行选择；Main只交代码及脚本hash。先复制`live_once_limits.example.json`到用户独占0700目录，文件0600，填入实际出口IP、模拟回执、Owner规则系统启用回执及当前UTC日期day_utc、冻结日初/峰值权益；在交易所端禁提现、设置相同实际出口IP、one-way、isolated且杠杆≤3。`enable_once=true`只准一次模式，`enable_continuous=false`保持。

用户隐蔽输入密钥，不把值写命令行/历史/聊天：

```sh
python3 executor/install_user_keys.py --directory /absolute/owner-live
```

用户明确选择单次开仓命令（脚本核实时步长/最小名义，风险拒绝则不下单）：

```sh
python3 executor/live_once.py --owner-enable-once --keys /absolute/owner-live/user-exchange-keys.json --limits /absolute/owner-live/limits.json --db /absolute/owner-live/live.sqlite3 --request-id qf-owner-unique-open --symbol BNBUSDT --action open
```

单笔返回后退出。订单未知时只按同clientOrderId查询，绝不重POST；重新运行同ID只对账。预期真实回执包含exchange orderId/clientOrderId/status/executedQty/avgPrice，不含密钥；`SINGLE_ORDER_RETURNED`不自动等于FILLED，应读真实status。UNKNOWN须继续用户系统对账，不换ID盲重下。

用户自行选择平仓，使用独立唯一ID；脚本仅按实际仓位reduceOnly，不会平仓后反向开：

```sh
python3 executor/live_once.py --owner-enable-once --keys /absolute/owner-live/user-exchange-keys.json --limits /absolute/owner-live/limits.json --db /absolute/owner-live/live.sqlite3 --request-id qf-owner-unique-close --symbol BNBUSDT --action close
```

撤回：Owner关掉规则系统资金开关与`enable_once`；停止新开仓，继续管理实际存量、撤单与对账，不删live库/订单账。撤销密钥前核仍有何存量由谁管理；不以停程序冒已平仓。没有`--owner-enable-once`时脚本只输出LIVE_DISABLED，不读密钥、不联网。Main只用假交易所测试该路径，真钱未运行、未验。

持续启用另看`continuous.template.json`：默认关闭且绑定/资格UNKNOWN，不能直接作为已验Freqtrade生产配置。只有冻结五折walk-forward、双倍成本仍正、lookahead/recursive通过、多重检验校正及Owner规则系统真实回执齐备，才由用户自控系统显式启用；TEST包、单次测试、CI绿均不能晋级。资本≤500USDT、单策略保证金≤20%、杠杆≤3，日亏5%/回撤20%停新开仓并持续管理存量。

参考：[币安官方交易接口](https://developers.binance.com/en/docs/catalog/core-trading-derivatives-trading-usd-s-m-futures/api/rest-api/trade)、[实时过滤器](https://developers.binance.com/en/docs/catalog/core-trading-derivatives-trading-usd-s-m-futures/api/rest-api/market-data)。本机当前API/schema适配仍须用户系统实际只读预检；未运行不签真钱通过。
