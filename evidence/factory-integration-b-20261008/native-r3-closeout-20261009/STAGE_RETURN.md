# QF-FACTORY-INTEGRATION-20261008-B 阶段回证

同一 Mission：CODEX-QUANT-ROOT-ASCENT-20260909 / g1g2-ascent-20260926。
现场集成：Mac 会话 019e40ff-ce83-7791-9a83-5768cfa08586。
状态：PARTIAL。工程子项已取得真实增量，策略工厂和新经济研究尚未闭合。

## 实际采用与职责

本轮真实读取 SOP-2.18，48365B，SHA256
c664affee9b28ddb0887bb7d9f0ada3a57ef87aabb3dff2b620708e90db0b0d2。
本次B请求 gpt-6.1-sol / Ultra；原生 turn_context 实际为 gpt-6.1-sol / ultra，
UTC 2026-10-08T15:28:46.773Z，Standard 速度未暴露；不把请求写成已切换。
原 Cloud 保持成本/迁移源码写面，Mac 负责现场集成，验证者不写作者实现。
未打开 CodeBuddy，未新建主任务、总控或 heartbeat，未恢复已结束扩盘维护。

## G2：已经运行的增量

1. Worker154 R3 已通过原包发布和原 Host 自动激活，原001两项均实际回传。
   snapshot001 是 success，但原文返回0且覆盖不完整；private001 在进程启动前 HELD。
   两个旧结果、失败、费用和 canonical 身份全部保留，不改历史状态。
2. 对过宽编码拒绝作限定修复：只允许三份固定 SHA/长度的 Markdown 原文，
   凭据扫描、未知文件、漂移、hardlink、上传身份及 claim/fence 保护不放松。
   64作者重放及11独立反例合格；generic reviewed JSON 保留P3，不扩用其资格。
3. 私有维护诊断在启动前留真实 executable 元数据、阶段和三态读取证据。
   独核发现的“读过后失败却写未读”P2已修；硬链接例外仍为false。
4. Worker155/v2/002包、发布增量及限定源码经独立核验，原CAS发布成功。
   包SHA256：f932d56f5fbb69d6c0dddb8ad4b1d1781bd264c42bb4c6b3e6bd938059e71307。
   运行源码SHA256：42334faea1cd61eb5b3e09d24cae1c7ac097e972df12bdf2acc84fe2c06cf6bb。
   manifest原字节SHA256：706eaeff72cb2224a8a1a55a1029bd737280af6432334fd5b1116d8616bfebd8。
   独核结果SHA256：aa5371b984712cbf4f67b38d84bebab60cd1f3670b45ef6f341a58786e7b553e。
   北京时间10月9日02:06:27发布；02:07:45真实heartbeat已是155/new generation。
5. 两项新002走原Hub API/claim/lease/证据/结果/canonical链：
   snapshot002 02:12:54领取，02:13:00成功，canonical6465→6467；
   private002 02:13:08领取，02:13:14失败，canonical6468→6470。
   两项均 VERIFIED / lease_fence_match，SYSTEM S-1-5-18、PID10716。
   快照实际返回3份原文73826B、18项元数据；scope_complete=false，不签全量发现。
   private 实测固定PowerShell links=2、495616B，物理custody启动前HELD，
   content_read/attempted/validation_complete均false、pid/start为null。
   不把它解释成 Tailscale/sshd 未安装或Windows未登录；不要求本人重复登录。
   等待来自更高优先级180秒lease canary，非有证的派工/治理永久扣留。
6. 成本结果节点R2限定独核合格：保留原16反例红结果，15方法及15独核方法通过，
   正确区分 result/envelope 与 upload/stored_as 身份；缺省兼容、显式错误节点拒绝。
   它仍是源码资格，合成9.685净值不是新研究或盈利；尚无此增量生产接受凭据。
7. 只读profile的C1/C2及控制器丢失场景已有一次真实隔离验证：
   terminal=timeout/ExecMainCode2/Status15，独立witness见cgroup及后代消失。
   不将原生超时改为正常exit0；该C1/C2方法已独核合格，仍非SQL查询资格。
   原接收器R2实际返回POLL_INTERVAL_NOT_DUE，后续到期R3实际返回STATE_RETURNED/
   OBSERVED_WITH_GAPS，业务身份a3f3d000cca26763a454d1859e02e1f0b165477571460bc200f48c9375fdbade；
   feedback a5a56df72f7c29ce0a0f457ce8060c3e7a994ffe已推送并读回。
   canonical仍UNKNOWN/FileNotFoundError，六个header未观测不等于全不存在。
   本机原naive cgroup根路径判断错误已保留，后验按真实v1 mount核两自有group消失；
   不用稍后的清理证明伪称原时点证明，也不称SQL成功。该限定回证已独核绑定。
8. 原Cloud在同任务中完成新readonly entry及create-only installer，R1的CRT-C1、
   R2的CRT-R2-F1先由独核复现，再由原Cloud窄修；48件不变，仅installer版本后继。
   R3 payload bc9a3082d3035cc34027ab89472f67afbeaa0928，
   metadata fe52f1264d4b8005ea01457b4471393281d621d3，
   manifest deff66b87edb907773428eb971d6ecad75061cd1bfa397a84399066fa89c50be。
   CRT-C1后重放9项及R3作者6项/独核4项只覆盖对应源码，不签整链经济资格。
   独核R3 manifest 1286cf8929b095b017d909500e7a5989ca64672c88af8b8aeeda643c366caa8d。
9. Main辅助路径/manager profile两项P2、控制器异常漏EXECUTION的P2均保留并窄修，
   对应30校验、7身份、10绑定/控制和5异常路径独核分别限定收口，不混成单套大总审。
   北京时间10月9日03:38:40.926→03:38:41.591，唯一native进程PID205299、
   invocation a0611a8e0d2b4b9fb9c31fc51ca9cd07，实际strict/全项目只读/仅两输出可写、
   独立network namespace/caps0/NoNewPriv1/SSH不可读；49件1084424B已真实暂存。
   同49件独立fixture暂存→退役→库存核对成立，不是生产active rollback。
   真实exit0，正确v1 manager cgroup不存在，unit已collect释放；stop5按其含义保留。
   Root pointer、旧migration、ownerScope、研究指针前后SHA未变，生产未激活、
   未签署/Registry接受；不是SDK恢复、SQL、研究或实盘通过。
   此次native五份原件已由独立者一次SSH仅核原字节SHA并绑定，
   结论QUALIFIED_BOUND_NATIVE_INACTIVE_CREATE_ONLY_STAGE_AND_ISOLATED_FIXTURE_RETIREMENT；
   native receipt SHA 9b0b04d2ebca9b5a25a58cb61459cd1fa49a3eb08b05da2557a3d6472cec2127，
   execution SHA 2febabf7155b206b5dcb91726b872245306b4c3b222f35ee88f811590325a299。
   不是独立者再次执行fixture或当前全49文件采样，不扩大为所有断电窗口恢复合格。

## G1：经济与运行版本

本轮新增经济结果0，新增独立正经济Evidence0，前向/实盘盈利未证。
维护、lease canary、合成成本和测试次数不计经济成果。没有真钱下单、划转或风险参数改变。
Hub限定成本消费者2026.9的旧有效范围保留；Windows正式研究2026.8为最近有源基线，
D盘2026.9仅候选，尚无本轮正式切换与新成本后研究结果。返回的CodeBuddy盘点原件
明确当时未发现Harness实际部署，但不是本轮当前全机缺失证明；本轮未安装它。
两个未入仓Harness候选源已作为source-only保存，仍有两项P2，未打入155包或执行。

原有效Root仍V9-R1；旧≤3元/旧上级和successor-12的过期、旧费用UNKNOWN/HELD保留。
t_0feef415原接收仅绑定Worker144/零执行资格，不自动覆盖155或新研究；
t_9174d027和既有研究分配尚未得到本轮有效新grant/正式裁决。
已知旧资源查询不是全资源穷尽证明，不把“旧子票耗尽”说成全项目无路可走。
新的定点资源核证确认：原review/capacity/lease三份各session1、各已intent预留1，
预留不等于实际调用/付费；这三份没有已证未预留可借额度，不能改名重用。
原receiver disabled且到期，R48上级/12/Source24旧专项到期分别保留；
更高上级可用库存、实际新费用帽/turn/runtime/token仍UNKNOWN，不编CNY缺口。
原机制支持零付费blocked-only接收，本轮精确namespace/155不能挪用144旧卡；
正式review仍须原Hub/Hermes办理有效consumer与resource用途/时限/可用量绑定。
登记候选的独立复核发现NR1/NR2/NR3三项P2，原失败与9项局部反例保留；
已窄修全部前像重验、提交前旧卡漂移检查、固定输入/零执行边界及native源码重验。
新原件仍只用于blocked接收，不凭300秒/1次的API元数据授权执行。
北京时间04:23:27.858原native API唯一新建t_6d3eba11，状态blocked，
请求4701B、SHA cd3842c3eb7cba65cbff7e7943d0482a5816afe32540b292ed9c4ac2759ae5c7。
同身份全状态去重、旧t_0feef415/t_9174d027前后hash及原schema不变；
新行无assignee/claim/run，无model/Provider/Worker/签署/Registry调用。
固定adapter fbb66706c5e25458f858fcd3f76fb650ed10b67650f1cad740095b5270db6d83
已由未参与实现者对NR1-3窄复核，限定适用于这次blocked接收。
原生独立读回另存native-readback.json；此卡尚未被实际正式审阅者领取，
不是grant、接受、部署或自动研究接续凭据。没有重启旧到期review会话。

## O1：真实接收与尚未交接

Cloud R3最终漂移反例限定复核合格，原GitHub→Hub托管回证实际成立：
delivery 833b5be76a69b268f2484d956c93d9a9417ecd634e160eb11252204a0766db6a，
feedback commit 559406177dfddd1d8c39c13f378258a101ba01b1，
STAGED_VERIFIED_NOT_ACCEPTED。不是生产接受、Hermes签署或研究grant。

原Cloud任务01a0fea2-92db-7268-a6ac-326d6661102f已实际读取现场公开绑定：
Git a75ae90336cb6c6a9c2b342b0e827d4e1df5257f，15746B，
SHA36b70597806270bccaaaa6bbb6e82b15beb6eea49332891a39481caa31491699。
此前新readonly entry/安装CAS的缺件已由原Cloud完成；新调用首次cwd错误与源码反例
原件均保留。两次同范围返修仍交原Cloud，Mac只写现场helpers，不竞争改源码。
新运行候选和inactive stage已完成，正式接受/激活、Hermes资源及研究准入仍未完，
不是等未来自己的签署才可构建。Dots本轮实际接收/两触发配置采用未证，
不把RPC发送、Git托管或评论当Dots已领取，不新造兜底。
精确Dot ID的原生读取仅返回idle空turn stub，两次发送均thread not found；
该返回不证明原任务不存在，也不证明已投递。缺口是本执行端的真实发送/绑定接口，
不是要求明山再复制同一份任务；原触发ID保留，不宣称本次已改配置或已唤醒。

Mac日常不参与Hub/Worker现有已部署服务；两维护任务由原调度实际领取。
本轮尚未证明“结果→无Main催动新研究分配→工蜂经济结果→下一决定”。
A本机原件安全保存与B无人研究闭环分判；未采用步骤不称关机后会自行部署。

## 容量、Jev及知识

本次02:09:31同挂载点：total105285210112B、used34958757888B、
available65817042944B，约34.69%，inode约6.52%，恢复底线4GiB。
暂存前的后续同口径used34823266304B、available65952534528B；
差额不归因本批清理，受并发运行/现有维护影响。新增闭包与恢复fixture另列，
不称其为净释放或全库备份。
没有扩分母凑本轮瘦身；未作新净回收成绩。小时中位增长3503.581B/s、
72h预测908128196B是现有消费者采样预测，不是已发生增长。
2GB/06:00业务日的D项目预算helper仅纯接口合格，未测原生项目持久增长/吞吐，
未激活消费者；不能从今天或全D盘容量倒推额度已生效。
04:16:39的新只读现值：Hub 2逻辑CPU、内存3736576000B/可用2430382080B，
同root总量105285210112B、used34834747392B、available65941053440B、
reserved4509409280B。100GiB扩盘不是内存扩容，变化不归因本批净清理。
Worker155最后快照时点04:15:58，包/源码与本次155相符；心跳不算新研究。

Jev本轮真实attempt21、4题4对，原基线同为4对；0.578624s，1613输入/248输出token。
估计0.000067746美元不是账单；累计reserve0.056448美元不是累计实际消费。
未证明净优势，保持辅助，不强制准入，不作盈利或模型成本节省证明。
Mac/Cloud施工模型真实账单尚未取得，不混入Worker零模型执行口径。

01原任务已上传并完整同内容读回：Google ID12iPPPAa_UdP6B0njDt0LBmqqQfGDNc1r，
12845B，SHA4c71a9d9955853949c4a4d975442716445b033cd7610bc0530a2ed9a99784e71。
本阶段回证、Git小型索引与适用Obsidian镜像各自留独立发布读回记录，
其最终身份见PUBLICATION_CLOSEOUT_B1.json/LOCAL_PUBLICATION_COVERAGE_B1.json，
不能以原任务01上传或阶段摘要镜像代证全量原始证据库同步。
受拒02保持未重试，03未提前晋升。
Mac原Tailscale userspace/custom socket实际返回NeedsLogin、离线且未列Windowspeer；
控制注册报本机127.0.0.1:1082代理拒绝。网站Google登录不代节点注册，
本轮未改VPN/全局网络、未绕原HELD路径；原Hub/Worker通路实际健康，不以前者停全链。

下一真正首阻塞：新namespace正式接受/激活及有权资源办理尚未落地；
原Cloud接源码返修，Main保留未移交现场责任，Hub/Hermes保留治理责任。
当前无必要本人重复操作；不能因此把整批或无人接续写为完成。
