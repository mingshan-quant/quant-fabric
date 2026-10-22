# 研究工蜂 → 交易中枢合同 v1

本轮只迁研究计算到Windows `D:\qf_thin\`；Hub不派新研究，旧任务/lease/outbox与214、心跳、日报保留。CodeBuddy独写D目录；Main独写Hub/共享接口；Harness只读应急。此合同代码与测试是Source，实际登记、加载、接收和执行另取回证。

## 身份和签名

CodeBuddy在本机生成Ed25519密钥，私钥不外传；`handoff/HANDOFF.json`含producer_id、公钥（32B小写hex）、本机/账户、版本、HANDOFF时刻和签名样包路径/hash。Main从既有获准QQ/Harness实读原件，以独立通道身份回执授权，再用样包验持钥；PoP本身不登记。注册只能是Main本地管理动作，没有匿名注册HTTP。换钥必须新有源事件，不隐式覆盖。

`contract_v1.py`是两端同一实现；`contract_vectors_v1.json`是固定向量。仅ASCII键；值为字符串、安全整数`abs(x)≤2^53-1`、布尔、数组和对象；拒绝浮点、null、重复键、非法Unicode、BOM和深度>16。不做Unicode规范化、不改原值。标准库`json.dumps(ensure_ascii=False,sort_keys=True,separators=(',',':'))`在此子集兼容[RFC8785](https://www.rfc-editor.org/rfc/rfc8785.html)。签名为去signature后规范JSON的Ed25519签名（64B小写hex）；manifest幂等键为同一无签名规范字节的SHA256。evidence按原字节hash绑定，指标可为小数，绝不重新序列化代原件。

## 包与回执

`POST /api/research/package`，HTTPS、`Content-Type: application/zip`；首版上限2,000,000B压缩/展开总量。ZIP根恰含五件、不可重复/目录/链接/加密/路径跳转：

| 文件 | 内容 |
|---|---|
| strategy.py | Freqtrade IStrategy源码，≤50KB；收到后不在API进程import/exec |
| params.json | 参数对象；原字节绑定 |
| config_fragment.json | 恰为pairs、timeframe、trading_mode=futures、margin_mode=isolated、leverage_max整数1..3；三币白名单BNB/BTC/ETH USD-M |
| evidence.json | data_interval/data_sha256/freqtrade_version/fee_basis/funding_basis/trade_count/profit/max_drawdown/walk_forward/double_cost/lookahead/recursive/decision/generated_at；decision=KEEP或TEST，未测写UNKNOWN |
| manifest.json | schema_version=1、producer_id、package_version、test、strategy_class、generated_at、expires_at、files、signature；files不含manifest本身，恰列前四件的bytes与sha256 |

当前接受FT2026.9。新正式版先producer同输入对照，再验执行器，由Main更新接受版本，失败保原环境。首次TEST不得要求先盈利；decision=TEST必须test=true。签名、文件hash、ZIP、配置和代码隔离各自检查；验签不表示代码安全，AST静态检查也不代OS隔离。API只保存不可变包与收件状态，不执行Python。

回执：`receipt_id`、`manifest_sha256`、`status`、`reason`、`checks`、`duplicate`。事务内记录RECEIVED→VERIFIED或REJECTED；同包一次入库，重复返回同receipt，仍核所带文件hash。传输字节不匹配签名文件表时返回拒绝原因、不占manifest幂等身份，随后正确原包仍可首次接收；签名与原字节匹配后才登记语义REJECTED。隔离执行器交实际开/平/撤/对账/熔断及独立行情证据后才DRYRUN。TEST永不自动LIVE；此版无LIVE路由/自动晋级方法，LIVE只接Owner自控系统的真实回执，未运行写未验。

部署候选为`executor.api_v1:application`工厂：显式`QF_RESEARCH_INTAKE_V1=1`后调用现役`qf_current_eligible_api_entry_r8_r2:create_app`并加两路，保其原鉴权/门控及同一监听/TLS；不能仅取裸`main.app`丢掉现役包装。先由原受保护启动器核来源/pin后选择该工厂，不另起服务或端口。当前只在隔离测试加载，生产OpenAPI尚无这两路；未有合法接收与受信登记前不启上传。

## 每日简报

`POST /api/research/daily_summary`，HTTPS、JSON、≤50,000B。对象：schema_version=1、producer_id、date（generated_at的UTC日期）、summary、body_sha256、generated_at（UTC Z）、nonce、signature。summary恰为research_count/keep_count/reject_count/effective_bytes非负整数与first_blocker/next_step字符串。正文hash=规范summary的SHA256；同producer/date只收同一版本一次，nonce不得重放，时刻偏差≤300秒。日报原BJT06:00/06:05封口/发布保持，统计日映射不得把CST写成Z。

## 窄收件和留存

Harness唯一写例外：`D:\qf_thin\inbox\endpoints.json`、`cloud_hub_ca.pem`、`schema_v1.json`、`producer_registration.json`；每件≤50KB。分别只含端点URL、CA、schema/固定向量样例、登记回执；不含脚本、私钥、令牌。核真实目录/重解析点、文件名/长度/hash，写同目录临时文件后完整替换并读回；CodeBuddy实际轮询ACK才算接收。目录存在、QQ已发或CLI退出0均不代实际接收。只停失效交接支路，不停本机研究。端点若未部署，明确enabled=false，不把地址当上线。

Git只留代码/小测试/接口/模板，不保整包；D保候选绑定、去重可复现且消费/淘汰的标准研究。新下载≤2GB，另账不计研究。先测100000000B/日；未来2GB另测，旧失败账/T_run保留。01只留本次决定/载荷与关键回执；02替换一页地图；03待下一任务复验再入。

## 执行与资金

`executor/paper_bot.py`是无密钥固定规则纸面执行探针，实时行情独立于producer，可在停止上传后继续观测。其测试信号不证盈利，也不代收到策略的Freqtrade隔离加载。纸面库禁止live命名，LIVE模板另库、默认关闭。取消验证须从已登记挂单到CANCELED，空单取消不签通过。故障注入停新开仓但继续平仓/撤单/对账；重启与幂等不重复开仓。

持续真钱准入：至少五折walk-forward、双倍成本仍正、lookahead/recursive通过、多重检验校正；资格、适用状态、信号分开，可空仓。资本≤500USDT、单策略保证金≤分配资本20%、杠杆≤3；日亏≥5%或峰值回撤≥20%停新开仓并管理存量。权益=资本+已实现净损益-费用+资金费+未实现损益；日界UTC00:00，日初权益冻结为日损分母，启动后峰值权益为回撤分母。Owner独控资金开关，API禁提现且限实际出口IP，LLM不临场决定交易。

实盘材料在`executor/`，只供用户在Hub终端显式选择；Main不读取交易密钥、不运行真钱脚本。单次测试与持续启用分开；超时先按客户订单ID/仓位对账，不盲重下，平仓reduceOnly且不反向开仓。模拟/真实回执必须分列。[Freqtrade官方REST](https://www.freqtrade.io/en/stable/rest-api/)与实际安装版本schema同核后采用。
