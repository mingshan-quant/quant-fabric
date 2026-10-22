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

部署候选为`executor.api_v1:application`工厂：显式`QF_RESEARCH_INTAKE_V1=1`后调用现役`qf_current_eligible_api_entry_r8_r2:create_app`并加两路，保其原鉴权/门控及同一监听/TLS；不能仅取裸`main.app`丢掉现役包装。先由原受保护启动器核来源/pin后选择该工厂，不另起服务或端口。两正式收件路由已按原工厂采用；新增配对、摘要v2与消费者仍是本PR候选，部署/接收/执行另证。原鉴权环境、来源pin与健康心跳必须保留。

## 每日简报

`POST /api/research/daily_summary`，HTTPS、JSON、≤50,000B。对象：schema_version=1、producer_id、date（generated_at的UTC日期）、summary、body_sha256、generated_at（UTC Z）、nonce、signature。summary恰为research_count/keep_count/reject_count/effective_bytes非负整数与first_blocker/next_step字符串。正文hash=规范summary的SHA256；同producer/date只收同一版本一次，nonce不得重放，时刻偏差≤300秒。日报原BJT06:00/06:05封口/发布保持，统计日映射不得把CST写成Z。

## 窄收件和留存

Harness唯一写例外：`D:\qf_thin\inbox\endpoints.json`、`cloud_hub_ca.pem`、`schema_v1.json`、`producer_registration.json`；每件≤50KB。分别只含端点URL、CA、schema/固定向量样例、登记回执；不含脚本、私钥、令牌。核真实目录/重解析点、文件名/长度/hash，写同目录临时文件后完整替换并读回；CodeBuddy实际轮询ACK才算接收。目录存在、QQ已发或CLI退出0均不代实际接收。只停失效交接支路，不停本机研究。端点若未部署，明确enabled=false，不把地址当上线。

Git只留代码/小测试/接口/模板，不保整包；D保候选绑定、去重可复现且消费/淘汰的标准研究。新下载≤2GB，另账不计研究。研究24小时持续、产量不设上下限；CPU持续约70%起试、内存余量≥25%，降频/换页激增/盘余量告警即减并发。日报只报实际有效字节，不凑数、不压产；旧失败账/T_run保留。01只留本次决定/载荷与关键回执；02替换一页地图；03待下一任务复验再入。

## 执行与资金

`executor/paper_bot.py`是无密钥固定规则纸面执行探针，实时行情独立于producer，可在停止上传后继续观测。其测试信号不证盈利，也不代收到策略的Freqtrade隔离加载。纸面库禁止live命名，LIVE模板另库、默认关闭。取消验证须从已登记挂单到CANCELED，空单取消不签通过。故障注入停新开仓但继续平仓/撤单/对账；重启与幂等不重复开仓。

持续真钱准入：至少五折walk-forward、双倍成本仍正、lookahead/recursive通过、多重检验校正；资格、适用状态、信号分开，可空仓。资本≤500USDT、单策略保证金≤分配资本20%、杠杆≤3；日亏≥5%或峰值回撤≥20%停新开仓并管理存量。权益=资本+已实现净损益-费用+资金费+未实现损益；日界UTC00:00，日初权益冻结为日损分母，启动后峰值权益为回撤分母。Owner独控资金开关，API禁提现且限实际出口IP，LLM不临场决定交易。

实盘材料在`executor/`，只供用户在Hub终端显式选择；Main不读取交易密钥、不运行真钱脚本。单次测试与持续启用分开；超时先按客户订单ID/仓位对账，不盲重下，平仓reduceOnly且不反向开仓。模拟/真实回执必须分列。[Freqtrade官方REST](https://www.freqtrade.io/en/stable/rest-api/)与实际安装版本schema同核后采用。


## 本次可信配对与兼容摘要

若原只读交接不可达，复用同一TLS/API的`GET/POST /api/research/pairing`。默认关闭；只有Main本地0600授权文件可启用一个Owner已给定公钥/HANDOFF原字节hash的槽，不能匿名登记。GET提供同文件固定向量与SHA256、阶段字段及公开状态；不输出凭据。POST≤50KB，只接签名HANDOFF和600秒有界challenge响应、原签名样包。来源授权与持钥各验；HTTP仅RECEIVED，Main核原件/Owner来源后本地登记并关闭临时写入口；重复证明不得重新注册或延长挑战。producer_id不猜填，原HANDOFF改变须另核来源。214公开CA可只读复用，Hub直连代理与交易所代理分开；不读Bearer、不禁TLS验证。公钥64hex、签名128hex、hash64hex、UTC Z、bool编码固定。

同一`daily_summary`显式兼容`schema_version=2`，v1原语义不改。v2含producer_id、report、body_sha256、sent_at、nonce、signature；report含business_date、window_start/end、event_at、revision、previous_report_sha256及summary。business_date是JST07:00封口日期，窗口为前一JST07:00至当日JST07:00；风险日界仍UTC00。event_at为该修订形成时刻，sent_at为运输时刻；已验原运输超时重送保持同回执，未知陈旧运输拒绝；迟到正文可新鲜签名运输，旧业务时刻不刷新。修订连续且绑定前版hash，同版冲突拒绝，跨日nonce重放拒绝。原07:05日报不可因缺源延后，缺源UNKNOWN、后续有源更正。同文件包含公开RFC8032测试seed/公钥、包及v2完整签名向量/离线时刻/反例；生产不用测试key，两端实际同hash/同测试才验采用。

## 真正消费者与四项技术门

消费者仅从VERIFIED包重核签名、文件hash、strategy_class与既有2026.9，绑定manifest hash/run_id/策略hash/params hash/config hash；API绝不导入策略。`params.json={}`表示源码默认，不造sidecar；官方参数导出须strategy_name一致，原字节保存为strategy.json；不识别的扁平参数拒绝重新封包，不重算研究。候选准备器/容器计划不等实际启动或隔离通过；低权、只读根、无密钥、有限内存/CPU/PID/盘及独立行情须实测。包失效/对账异常停新开仓但管理存量，不以租约代活跃身份。

四项分别验：工蜂≥3真实研究及无提示后继；可信TLS首TEST包VERIFIED；实际收到类的隔离Freqtrade运行、两轮完整模拟开平、有效挂撤、重复不重开及故障停新开仓；停止上传≥60分钟时行情/模拟/仓位管理继续，恢复不重复。第五项是Owner自控系统真钱测试，未跑仍未验，不阻四技术项后的能力扩展。固定纸面组件与七跳测试不代实际策略消费者。

中枢初始保留上限32包、压缩原件64MB、盘可用至少512MiB（另计SQLite/WAL峰值），满则拒新包并告警，不删唯一原件；同包回执仍幂等。这是Hub留存护栏，不是D研究产量帽。清理须有原件与消费者证据。

## 四技术项后才接入的2026.9能力矩阵

逐项交中枢实际收到的精简结果：`--timeframe-detail`细周期；protections；Hyperopt至少两种loss同预算比较；lookahead/recursive结构化结论及原输出hash；`--export signals`与backtesting-analysis标签；钱包口径与p值；funding/mark/OI信息对；LightGBM或XGBoost滚动重训。缺失项写不可用原因，未盈利不伪装优势。recursive无虚构export选项；OI需交易所提供历史，缺值不填0；模型未在五文件合同内传输时不得冒标可部署。重数据/模型留D，先复用2026.9，不以扩展挡首圈。
