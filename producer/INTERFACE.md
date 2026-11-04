# 研究工蜂 → 交易中枢合同 v1

现役研究节点为Mac mini：复用原生Core单一队列、loop与runner，经macOS节点适配运行；Hub独立负责收件、行情、执行风控和对账，不派研究、不反连Mini。通信沿已登记身份的签名HTTPS上行、签名GET游标反馈，本地持久处置后ACK；QQ/Harness/Windows仅历史或过渡工程，不是业务运行依赖。实现见[节点运行适配](node_runtime_v1.py)、[冻结运行绑定](runtime_context_v1.py)、[Core循环](../core/producer/loop.py)、[runner](../core/runner/research_item.py)及[反馈收取](../core/producer/refresh_hub_status.py)。源码、固定发布、安装、实际加载、业务后效分证；实时状态以同源02/原账为准，本文不代现场回读。

保原任务、lease/outbox、研究账、反馈游标和必要恢复资料；必要源码、模板、依赖/启动声明与清单先实收核同，不覆盖差异或并改同版。工程交付排除私钥/令牌/账号配置/venv/行情/日志/缓存；复用认证有界交付，不自动pull main、不新建调度/数据库/服务。214/Host/Guard、旧Windows路径、白名单启动器、HarnessMain及R33/R40交接仅保历史说明，不要求复活旧循环或守卫。旧代码仍有公共消费者时先迁出依赖，再停旧入口与自启；冻结研究表不代全部旧写口退役。

## 身份和签名

producer在本机生成Ed25519密钥，私钥不外传；`handoff/HANDOFF.json`保producer_id、公钥（32B小写hex）、本机/账户、版本、HANDOFF时刻和签名样包路径/hash。Main核原件与独立可信来源授权，再验样包持钥；PoP本身不登记。注册仅Main本地管理，无匿名注册HTTP；换钥须新有源事件，不隐式覆盖。旧Windows应用会话、CodeBuddy和QQ身份核验记录只保历史，不能代Mini新身份授权。

`contract_v1.py`是两端同一实现；`contract_vectors_v1.json`是固定向量。仅ASCII键；值为字符串、安全整数`abs(x)≤2^53-1`、布尔、数组和对象；拒绝浮点、null、重复键、非法Unicode、BOM和深度>16。不做Unicode规范化、不改原值。标准库`json.dumps(ensure_ascii=False,sort_keys=True,separators=(',',':'))`在此子集兼容[RFC8785](https://www.rfc-editor.org/rfc/rfc8785.html)。签名为去signature后规范JSON的Ed25519签名（64B小写hex）；manifest幂等键为同一无签名规范字节的SHA256。evidence按原字节hash绑定，指标可为小数，绝不重新序列化代原件。

## 包与回执

TEST未测交易数可用精确字符串`UNKNOWN`，只限已验签`manifest.test=true`且`evidence.decision=TEST`；资格仍UNKNOWN，不升真钱。KEEP、非TEST、布尔、负数、小数和近似未知字符串仍拒。旧REJECTED回执不倒改，同身份重传返回原回执；修正后由B前向新签版本，不代签。

2026-10-23T12:28Z的QFDiagPulse原包`069fe04929ae1cdcef441e3a4ff892316cebc8e4998f1ee4cf5026b866e8bd3e`首拒为`evidence_trade_count`。其flat params十个3小时槽与源码`slots_utc=(17,1,9)`、最长持有6小时不一致，不能默默忽略参数或称已采用。B新签源须固化真实规则并用`params={}`（DEFAULTS），或真正使用已有OFFICIAL_SIDECAR加载机制；不能只套格式便声称槽生效。实际首次两轮时窗、最长持有、参数与源码须核同；旧包和失败保历史，不要求编造ETH回测或先盈利。

`POST /api/research/package`，HTTPS、`Content-Type: application/zip`；首版上限2,000,000B压缩/展开总量。ZIP根恰含五件、不可重复/目录/链接/加密/路径跳转：

| 文件 | 内容 |
|---|---|
| strategy.py | Freqtrade IStrategy源码，≤50KB；收到后不在API进程import/exec |
| params.json | 参数对象；原字节绑定 |
| config_fragment.json | 恰为pairs、timeframe、trading_mode=futures、margin_mode=isolated、leverage_max整数1..3；三币白名单BNB/BTC/ETH USD-M |
| evidence.json | data_interval/data_sha256/freqtrade_version/fee_basis/funding_basis/trade_count/profit/max_drawdown/walk_forward/double_cost/lookahead/recursive/decision/generated_at；decision=KEEP或TEST，未测写UNKNOWN |
| manifest.json | schema_version=1、producer_id、package_version、test、strategy_class、generated_at、expires_at、files、signature；files不含manifest本身，恰列前四件的bytes与sha256 |

当前源码准入显式保留2026.9历史包，并仅在test=true且decision=TEST时接受2026.10新包；见[收件实现](../executor/intake_v1.py)。不放行任意版本；两端安装/加载须固定发布及原现场回执，不能由本文推定。旧9研究账、签名、runID和实验原值不改称10，新引擎结果另记；版本变更按原准入，失败保兼容环境。首次TEST不得要求先盈利；decision=TEST必须test=true。签名、文件hash、ZIP、配置和代码隔离各自检查；验签不表示代码安全，AST静态检查也不代OS隔离。API只保存不可变包与收件状态，不执行Python。

回执：`receipt_id`、`manifest_sha256`、`status`、`reason`、`checks`、`duplicate`。事务内记录RECEIVED→VERIFIED或REJECTED；同包一次入库，重复返回同receipt，仍核所带文件hash。传输字节不匹配签名文件表时返回拒绝原因、不占manifest幂等身份，随后正确原包仍可首次接收；签名与原字节匹配后才登记语义REJECTED。隔离执行器交实际开/平/撤/对账/熔断及独立行情证据后才DRYRUN。TEST永不自动LIVE；此版无LIVE路由/自动晋级方法，LIVE只接Owner自控系统的真实回执，未运行写未验。

现役API由独立`executor.api_v1:application`工厂构造，不再导入旧Worker工厂、`main.PROJECT_ROOT`或旧派工/心跳路由；固定`research_api_bootstrap_v1.py`核发布scope与Uvicorn入口，禁代理头改写协议。原TLS监听保签名收件、游标反馈及现役只读路由，plain监听仅保五字段健康检查；原CA、验签、幂等和门控不变。11/02固定发布实际采用及同原签名请求重传已回读，见[发布索引](../docs/RELEASES/index.json)；这不表示旧daemon、公网mux或所有Windows写域已退役。源码、安装、加载与业务分别取证。

## 每日简报

`POST /api/research/daily_summary`，HTTPS、JSON、≤50,000B。对象：schema_version=1、producer_id、date（generated_at的UTC日期）、summary、body_sha256、generated_at（UTC Z）、nonce、signature。summary恰为research_count/keep_count/reject_count/effective_bytes非负整数与first_blocker/next_step字符串。正文hash=规范summary的SHA256；同producer/date只收同一版本一次，nonce不得重放，时刻偏差≤300秒。日报原BJT06:00/06:05封口/发布保持，统计日映射不得把CST写成Z。

## 留存与历史Windows交接

以下Windows四件inbox及QQ核验是历史/过渡工程约定，不是Mini原生运行前置；保原件，不从归档启动。

原四件inbox数据合同保留：`D:\qf_thin\inbox\endpoints.json`、`cloud_hub_ca.pem`、`schema_v1.json`、`producer_registration.json`；每件≤50KB，只含端点URL、CA、schema/向量、登记回执，不含脚本或秘密。核路径/重解析点/长度/hash，同目录完整替换后读回；现役程序实际消费才算采用。历史R40独立授权Harness接班后的Core安装走下述固定认证工件，不把源码塞入四件数据合同。目录存在、QQ已发或CLI退出0均不代实际接收；失效只停交接支路。未部署端点标enabled=false。

QQ仅复用已核Mac原AI会话；工蜂逐字标题为`DeepSeek Harness`、机器人类型与原会话连续性，结合可信HTTPS producer/机器绑定；数字QQ ID不可见保UNKNOWN。发送前重核截图、标题和焦点，任不符只停QQ支路。中枢通道另核，不能由工蜂身份外推。[01纠正源](https://drive.google.com/file/d/1UW7DmV2yG18bwivMMqP22LVL0y2U2UzR/view)明确“万美橞”为真人，禁止工程派工；历史reported incident“万美惠”原文保留。旧04:00/04:26 JST消息不计CodeBuddy执行，不循环试发或向真人请转交，不绕Windows UIA/UAC拒绝。消息发送、语义接收与程序采用分证；R40本机写授权须先有交接复述核同。

Git只留代码/小测试/接口/模板，不保整包；Mini保候选绑定、去重可复现且消费/淘汰的标准研究。新下载≤2GB，另账不计研究。按合法未试供给持续研究，产量不设上下限；同冻结输入按N=1→2→4验证，用有效完成量/实测CPU小时及内存余量判断，不以CPU占用充成绩。保内存余量≥25%，降频/换页激增/盘余量告警即减并发。日报只报实际有效字节，不凑数、不压产；旧失败账/T_run保留。01只留本次决定/载荷与关键回执；02替换一页地图；03待下一任务复验再入。

## 执行与资金

研究stake取冻结研究配置，和Hub TEST订单名义上限分开；不把50USDT执行上限套到研究。有效Owner迁移原令明确保留1倍/单笔名义≤50USDT等更严边界，本轮不放宽；真钱OFF，当前资格、启用与风控另依根[SOP](../SOP.md)S20/S23–S25及有效Owner原令。未知回执先查，重传保精确raw与稳定身份，不重算替代；正负、失败、零交易保已试与多重检验分母，过期不补单。

`executor/paper_bot.py`是无密钥固定规则纸面执行探针，实时行情独立于producer，可在停止上传后继续观测。其测试信号不证盈利，也不代收到策略的Freqtrade隔离加载。纸面库禁止live命名，LIVE模板另库、默认关闭。取消验证须从已登记挂单到CANCELED，空单取消不签通过。故障注入停新开仓但继续平仓/撤单/对账；重启与幂等不重复开仓。

下述历史资金约定不构成充分准入。须在同一候选链满足根[SOP](../SOP.md)S20/S24及有效Owner原令，包括适用多重检验、≥14天净正前向影子、30笔/七段等；样本下限仍非自动充分，Owner未启用前真钱OFF。原约定：至少五折walk-forward、双倍成本仍正、lookahead/recursive通过、多重检验校正；成本后正且完整去重开平数/冻结验证期全部自然日≥1笔/天，优先15m/1h，回测/模拟分列，不按活跃日/拆单/重复币对凑频率。平均不保证每天成交，无合格信号不强开；资格、适用状态、信号分开，可空仓。资本≤500USDT、单策略保证金≤分配资本20%、单币≤40%、单笔≤10%、杠杆≤3；日亏≥5%或峰值回撤≥20%停新开仓并管理存量。权益=资本+已实现净损益-费用+资金费+未实现损益；日界UTC00:00，日初权益冻结为日损分母，启动后峰值权益为回撤分母。Owner独控资金开关，API禁提现且限实际出口IP，LLM不临场决定交易。

实盘材料在`executor/`，只供用户在Hub终端显式选择；Main不读取交易密钥、不运行真钱脚本。单次测试与持续启用分开；超时先按客户订单ID/仓位对账，不盲重下，平仓reduceOnly且不反向开仓。模拟/真实回执必须分列。[Freqtrade官方REST](https://www.freqtrade.io/en/stable/rest-api/)与实际安装版本schema同核后采用。

## 只读投影与固定工件合同（R33历史版本）

本节保接口定义；Main集成、固定发布/部署与Mini接收/离线校验ACK分别取证，当前启用状态读实际工厂开关及采用回执，不由历史“候选”状态推定。既有manifest顶层仍恰为`schema_version,producer_id,package_version,test,strategy_class,generated_at,expires_at,files,signature`；原`contract_v1.py`/`contract_vectors_v1.json`和严格签名/幂等语义不因状态展示改变，不向manifest塞监控字段。

共同`status_v1`顶层含整数`schema_version=1`、`generated_at`、`source_list`、`stations`、`dispatch`、`floor`。站点定义只取根[PIPELINE](../PIPELINE.md)，从同一原字节派生清单并携commit/hash。每站至少含`station_id,station_name,line,color,color_kind,owner,last_evidence_at,evidence_ref,blocker,next_action,stale_after_minutes,activity`；`line=生产/管理`、`color=green/yellow/red/gray`、`color_kind=tech/econ`、`activity=running/idle/unknown`；时间UTC/Z，无证时证据时刻/引用为null，无阻塞为空。各源记source_id/source_at/ref，原指令记已发/ACK/执行，一楼仍原五项0/1及回执。它是观测合同，不适用禁止null的签名manifest子集；其签名读请求仍用下述严格子集。

`generated_at`仅采集时刻，刷新不改原证source_at/as_of；重复原事件ID只计一次，旧绿不盖新故障，陈旧转黄，未显式解除的故障保红并标陈旧。缺模拟/对账源为UNKNOWN，不填0或用prepared运行计划代实际订单；技术完成与经济晋级分列，经济REJECT不冒技术失败。只有有效且未终结/未陈旧的真实开始事件才施工中；commit只算代码变化，工程事件不计研究/有效字节。投影失效不阻研究、收包、退出或对账。

复用原可信TLS/API，显式集成只读路由，不另起端口或绕原鉴权：

| 有界GET | 认证、数据及消费证据 |
|---|---|
| `/api/research/artifacts` | 只公开必要非秘密索引：固定文件名、bytes、sha256、source_commit与固定版本URL；不公开私仓模块正文或机器目录 |
| `/api/research/artifacts/<40hex-commit>/<固定filename>` | 仅精确登记的固定版本文件，已登记producer签名读取；每件≤50,000B，装载时冻结原字节/hash，不能任意路径/模块读取 |
| `/api/research/status` | 仅该已登记producer签名读取既有收包/验签、prepared记录和真实模拟/订单/对账摘要，各源时刻分列；只读打开已有账，不创建表/策略进程或写账 |

签名GET用`X-QF-Read-Envelope`头携严格规范JSON，恰为`schema_version,domain,method,path,query,producer_id,generated_at,nonce,signature`；整数`schema_version=1`、`domain=qf.research.read.v1`、`method=GET`、`query=''`，`path`逐字绑定实际完整路径（工件含固定commit及文件名），nonce为32位小写hex，UTC/Z时刻须`0≤server_now-generated_at≤300秒`，未来时刻拒绝。以已登记producer公钥复用`contract_v1.canonical/verify`，不借214/Worker Bearer，不消耗或复用配对nonce。只读签名在时窗内可重复读取，不产生登记/派工/消费；注册未完成回`producer_registration_pending`，本地页面与公开索引交付不等待注册。私钥/账户密钥不进页面/URL/索引；GET响应不代B文件hash及离线校验ACK。新增`executor/read_projection_v1.py`只读路由须显式接原工厂，投影构造/配置失败仅使观测不可用，原生产工厂继续。

绑定consumer账时，`orders.events`是最多16条最近订单状态修订，不是总订单数；同对象另列`view_kind=RECENT_ORDER_STATE_REVISIONS`、`limit/returned/truncated`、原`total_state_revisions`及`unique_order_count`。计数只涵盖已绑定本producer的本次投影run，按run/订单ID去重；严格原账扫描上限4096修订，越界/坏源计数保持UNKNOWN，不从列表长度推总数。完整原账、原生平仓结果和风险/未知源保留。50,000B帽按实际排序紧凑UTF-8加单LF计算，最终含工程回执的响应仍受同帽约束，超限503，不删业务结果强行成功。

仅consumer绑定状态响应附`api_source_commit`，取该路由与工件索引共用的固定加载闭包值；它表示此API声明的发布来源，不单独证明Root进程实际加载代码。源时刻不因版本字段或采集刷新；未绑定consumer的已发布小样保持原形状，缺版本字段不得猜填。

只读页面消费现有JSONL、Hub投影与本机采用回执；不以Git发布索引选择运行版本，每60秒增量、超时/退避、单实例、临时文件后替换；坏源隔离并保最后快照/原证时间，页面每次刷新重查陈旧。服务仅`127.0.0.1`且只白名单`index.html/status.json/固定静态资源`，核越界与链接跳出、HTML转义；不得把qf_thin/handoff/keys作网站根，不能发令/下单。停展示进程不应停止生产，实际本机URL/桌面入口/停启方式/截图、反例/独立冷读及资源开销由B回证；页面通过不计一楼通过。

节点公开配置只记逻辑角色/实例身份、路径/解释器、Hub/CA及密钥位置引用、端口/刷新期，秘密留原私密文件。Mini复用已验Core与macOS适配、固定arm64引擎和独立登记身份；安装/加载另验。Windows启动适配仅历史；只迁必要数据/裁决账/策略包和脱敏配置，不复制Windows `.venv`、junction、私钥或缓存整树。


## 本次可信配对与兼容摘要

若原只读交接不可达，复用同一TLS/API的`GET/POST /api/research/pairing`。默认关闭；只有Main本地0600授权文件可启用一个Owner已给定公钥/HANDOFF原字节hash的槽，不能匿名登记。GET提供同文件固定向量与SHA256、阶段字段及公开状态；不输出凭据。POST≤50KB，只接签名HANDOFF和600秒有界challenge响应、原签名样包。来源授权与持钥各验；HTTP仅RECEIVED，Main核原件/Owner来源后本地登记并关闭临时写入口；重复证明不得重新注册或延长挑战。已有配对先核实际有效期，过期仅据真实接收就绪/原授权建新有限挑战，不复活旧nonce/凭据。producer_id不猜填，原HANDOFF改变须另核来源。214公开CA可只读复用，Hub直连代理与交易所代理分开；不读Bearer、不禁TLS验证。公钥64hex、签名128hex、hash64hex、UTC Z、bool编码固定。

同一`daily_summary`显式兼容`schema_version=2`，v1原语义不改。v2含producer_id、report、body_sha256、sent_at、nonce、signature；report含business_date、window_start/end、event_at、revision、previous_report_sha256及summary。business_date是JST07:00封口日期，窗口为前一JST07:00至当日JST07:00；风险日界仍UTC00。event_at为该修订形成时刻，sent_at为运输时刻；已验原运输超时重送保持同回执，未知陈旧运输拒绝；迟到正文可新鲜签名运输，旧业务时刻不刷新。修订连续且绑定前版hash，同版冲突拒绝，跨日nonce重放拒绝。原07:05日报不可因缺源延后，缺源UNKNOWN、后续有源更正。同文件包含公开RFC8032测试seed/公钥、包及v2完整签名向量/离线时刻/反例；生产不用测试key，两端实际同hash/同测试才验采用。

## 现役消费者与持续闭环

消费者仅从VERIFIED包重核签名、文件hash、strategy_class与明确准入引擎版本，绑定manifest hash/run_id/策略hash/params hash/config hash；API绝不导入策略。`params.json={}`表示源码默认；官方导出须strategy_name一致，原字节存strategy.json。R36增加严格`SOURCE_FROZEN_METADATA`：已收QFThinP1–P5的11键元数据与完整已知EMA策略AST及加载常量逐项核同，保原params字节/hash，不造sidecar或静默覆盖；其余未知扁平格式仍拒绝，不重算已成研究。准备/启动/加载/实际订单分证；低权、只读根、无密钥、有限内存/CPU/PID/持久盘及隔离网络须实际正反例。旧systemd接受IP/内存参数不代内核生效；历史2026.9原生薄执行记录保原版本；新执行按已准入固定版本，独立核低权UID、cgroup和专用出站规则。包失效/对账异常停新开仓但管理存量。

唯一验收：有效研究→Hub模拟→实际成交反馈→Mini按事前冻结规则决定→合法后继实跑，持续自动运行。保原观察起点，新代码仅计实际采用后覆盖；不足/NO_CHANGE不冒G2，源码/测试不代现场。真钱保持OFF；不新增重启、长断网或积压演练。

中枢初始保留上限32包、压缩原件64MB、盘可用至少512MiB（另计SQLite/WAL峰值），满则拒新包并告警，不删唯一原件；同包回执仍幂等。这是Hub留存护栏，不是Mini研究产量上限。清理须有原件与消费者证据。

R40历史处置包括两件REJECTED及后续固定保管范围；原回证、原裁决和恢复副本保持，不能将早期两个对象的范围误作现役全部能力。32指活动可加载整包，累计身份另计。R41源码增加有界自动退驻留候选：所有历史run、selected、在途、消费者/恢复依赖、经济及未知对象保护；只处理无依赖的VERIFIED TEST载荷。必须先证明读者可从核签归档恢复，全部selection写者与原consumer共用排他事务并核固定源码清单，才能启用；未采用或保护集满则背压新整包。先原件耐久保全并hash回读，再原子记账、置空载荷，身份/裁决/幂等回执/events不改。完整包与恢复/未提交副本计64,000,000B留存帽；轻量结果另账，DB/索引/WAL/备份按已采用容量策略计物理峰值，不以逻辑留存下降冒充磁盘回收。恢复至少14完整日，届期不自动删；ROUND_CLOSED不代完整run终结。实际部署/采用只据固定02与原回证。

## 历史2026.9能力矩阵（不代当前安装/加载）

此表保历史能力范围：`--timeframe-detail`细周期；protections；Hyperopt至少两种loss同预算比较；lookahead/recursive结构化结论及原输出hash；`--export signals`与backtesting-analysis标签；钱包口径与p值；funding/mark/OI信息对；LightGBM或XGBoost滚动重训。缺失项写不可用原因，未盈利不伪装优势。recursive无虚构export选项；OI需交易所提供历史，缺值不填0；模型未在五文件合同内传输时不得冒标可部署。重数据/模型留Mini受控目录；现役按用途及机制证据选能力，不据历史表安装或恢复旧引擎，不以扩展挡首圈。


## R34共用样例与采用差额

四类共用向量见`cross_contract_vectors_v1.json`（单件≤50KB）；按原文件SHA+JSON Pointer复用旧15项和v2/status固定样例，不复制或刷新历史。配对GET说明与客户端`pairing_description()`同源；新向量单独固定文件交付，不与37KB旧样例内嵌合为一件。GET仅发布新向量文件名/长度/hash/source_commit；注册后的producer签名GET原制品索引相应版本文件。测试key/clock与生产授权隔离，离线回执不代实际采用。

配对四对象分清：HANDOFF内公钥元数据保原字节；外层handoff/proof公钥64位小写hex；challenge原对象回显且按现场nonce/时刻；九键manifest不含public_key。Main登记REGISTERED后关闭引导；先核公开登记回执，再由producer上传原包获VERIFIED，随后同包重传验同receipt/无新增消费。422重复拒绝不计幂等成功，不重算旧研究。

停摆只用`research_activity_v1.evaluate_research_activity`同一输出供本机页面与现有日报；调用者传UTC now、原source_at/来源、实际进展/有界等待和previous完整结果。默认严格超过120分钟、源缺陈旧待核、无证等待不免责；长任务新鲜实际进度不误红，心跳非研究进度。previous未解除故障须传递，漏采不能清红，显式带证恢复才解除；transition_key用于原通道去重，不新增定时器。历史Windows投影写权不外推到Mini；Hub只消费投影，不恢复研究派发。

原五项中文统一：自动续研／策略包成功接收／真实策略模拟开平仓／中枢脱离上传独立运行／本人真实交易回执。历史通过与当前健康分列，经济结果另列。原ID映射沿PIPELINE，生产回测/质量裁决为cost_verdict两个视图，管理五组保原七ID；不另建编号。

01机器回证前三行“做了什么／结果／下一步”，随后原证时刻、来源/对象及必要hash/回执。机器原件保持原字节放原受控制品位置，01只放可读摘要/hash/可达指针；可读JSON允许，不堆转义字符串/二进制。样稿和自然日报分证，原封口/发送任务不改。

R36自主供给验收：扫描batch只证取件；程序须依已试集/评价/数据版本生成并先冻结下一小批，跨两次队列耗尽、两次自然触发和一次在途恢复才签自动续研。上传失败只退避上传；有证等待列起点/解除条件/下检。历史通过与当前健康分列，旧VERIFIED不覆盖撤销或未解除故障。Core Git/现场采用/后效分证，必要源码未实收不签移交。

## 工程源码交件合同（历史采用与现役开关分证）

`engineering_inventory_v1` 和 `engineering_source_v1` 复用原已登记 producer
公钥与原 APIRouter，只提供有界工程收件组件，不改变四类业务合同。
`POST /api/research/source/inventory` 仅收必要相对路径、角色、大小、hash、
版本及启动依赖元数据，正文至多 50KB；独立签名域
`qf.engineering.inventory.v1`。纯客户端构造器不读取文件、私钥或环境，不发送请求。
测试向量在 `engineering_inventory_vectors_v1.json`，只含公开合成身份。

清单签名有效仅产生 `RECEIVED_FOR_REVIEW`，不会批准源码或生成允许清单。
Main 核真实清单后在本地冻结 exact 文件政策，才可构造 Source 收件器；
默认政策缺失即拒绝。`POST /api/research/source` 只收签名 ZIP_STORED（不压缩）ZIP，至多 2MB、
63 个必要文本文件，独立域 `qf.engineering.source.v1`。不接秘密、账号配置、
环境、行情或日志；不执行、导入、部署或解压为运行源码。

两入口有新鲜度、nonce、防重放、内容寻址幂等、数量与盘余量上限；
到帽拒新件，不删除未知原件。完整收件与代码审查、Git 基线、发布、
B 现场采用各自验收。原router为显式启用；R40已有真实清单、源码核收及
固定Core采用回证，沿固定02追溯，不再标成从未挂载。新inventory仍只待审，
不会自动扩大旧政策，未到的新源码或采用不得沿用旧回执冒签；当前挂载与可用范围须核实际工厂开关和受控回执。


### R40 原生模拟结果回流差额

现有 `/api/research/status` 的 `simulation.result_events` 只发布 `ROUND_CLOSED`：
原 Freqtrade 仓位 `is_open=0`、入出实际成交量对平，且完整只读 SQLite 快照
hash 与原 Root observer 的 `PASS` 控制证据一致。单个 `closed` 入场订单、
`PREPARED`、`RUNNING` 均不是结果，不触发研究后继。
事件绑定 `event_id`、`event_type/result_type=ROUND_CLOSED`、`sequence=trade_id`、
`run_id`、`package_sha256`、`strategy_class`、`trade_id`、完整入出订单 ID 列表，
以及 `entry_order_id`、`exit_order_id`、`closed_at`、`observed_at`、`snapshot_sha256`、
`reconcile=PASS`；`mode=DRYRUN`，`qualification=NOT_EVALUATED`。
事件 ID 由 run／类型／序号稳定生成，重新采集不制造新完成事件。
源时刻保留，历史结果不把陈旧运行变健康。`result_sources` 标明待核来源；
`result_truncated=true` 时不得猜测遗漏结果或把游标跳到未消费序号。
R41接收与应用分开：先逐条持久接收或记拒因/原件引用，再独立处置、资格等待及后继保留；旧pending不阻新件。保旧游标历史，`sequence=trade_id`不能当从1连续的传输号或skip条件；当前有界v1始终重扫，只能证明可见投影，缺全流补取仍写UNKNOWN。观测hash/时刻改变不制造新成交；重复冲突只留首原件，不每轮复制。诊断有据无动作不计经济应用，parent_id或RESERVED不代真正改变决定/完成后继。

### R41逐候选轻量结果（兼容版本实际采用后启用）

`POST /api/research/result`，原producer Ed25519，JSON≤12,000B；签名沿RFC8785子集。
信封键恰为`schema_version=1,kind=RESEARCH_RESULT,producer_id,result,result_sha256,sent_at,nonce,signature`。
result键恰为`candidate_sha256,input_sha256,evaluation_sha256,original_decision,result_file_sha256,completed_at,original_ref`；原裁决仅KEEP/TEST/REJECT，不改写非KEEP为REJECT。
result_sha256绑定规范result；每次传输新nonce和±300秒时间窗，稳定幂等身份为producer+result hash，旧精确回执先于容量。回执11键为`schema_version,receipt_id,status,purpose,result_sha256,candidate_sha256,original_decision,first_received_at,duplicate,execution_qualification,live`，固定VERIFIED/RESEARCH_RESULT_ONLY/NOT_GRANTED/false，类型严格。研究KEEP仍不授经济资格或启动权。
默认兼容策略仍为4096结果/8192传输/8,000,000B；Hub当前已采用8192结果/16384传输/16,000,000B轻量帽，完整包64,000,000B另账，DB/索引/WAL/备份物理帽128,000,000B、写预留4,000,000B。现役策略取受控result_capacity_v1.json及原账采用回执，七天余量仍待验；writer/reporting/projection/恢复读者须核同。重结果留Mini受控原证，Hub收hash/引用；旧ZIP身份与签名保原值，诊断/经济晋级仍走原全包准入。

Core 固定发布包 `producer_core_v1.zip` 复用同一已登记 producer 签名 GET，
必须在 Main 显式启用 `QF_PRODUCER_CORE_DELIVERY_V1=1` 的固定版本中存在。
单件仍不超过 50,000B，不接受任意文件名／路径；下载、核包、现场采用分证，
下载不会执行包内代码。现场仅在原任务边界单实例切换，逐文件核基线并保回退；
数据、密钥、去重、outbox、原研究账不覆盖。
