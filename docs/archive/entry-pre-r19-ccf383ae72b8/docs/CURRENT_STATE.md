# R11 当前入口

事实截止：2026-10-18T15:55:10Z。Mission `CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926`、原R7/R8/R11责任、期限、费用及历史账不重开。

## 当前恢复

尚未恢复工蜂生产通信。旧 local-01 凭据 CID `93f040e077062afc` 已于08:52:59.295312Z因暴露撤销；旧证不恢复。原两API健康，后续原心跳/claim/package请求持续401。当前B段的直接原因是持旧证重试；不能沿用此前“客户端flapping”的诊断。A段历史无请求的物理原因仍UNKNOWN。

Main已按Owner本轮明确授权，直接通过原QQ会话联系Windows DeepSeek Harness及Hub Hermes，双方实际接单回证。此授权用于本轮工程协调与公开身份取证，秘密不进QQ；Windows唯一项目writer仍是原CodeBuddy，Harness只读取证及本次公开持钥签名。没有重开Cloud总任务、第二调度或改真钱边界。

已闭合的一步：Windows现有Ed25519恢复key通过标准OpenSSH SSHSIG持钥证明。Harness于15:49:25.614Z签482B公开challenge；Root于15:50:48.161599Z，以唯一批准公钥、固定namespace `qf-local01-credential-recovery`、未过期且一次使用的nonce执行`ssh-keygen -Y verify`，exit0。证明仅限该已绑定密钥的持有，不证明CodeBuddy在线、设备独占或进程停止。未读取/转贴私钥，未生成新证，未建SSH账号、安装key、改sshd或新开通道。

另已保全原身份：Root15:50程序完整流读固定`nodes.jsonl`3921203B/741行，选最后一条canonical_authoritative=true的local-01 node_register；原接受时间04:44:11.722199Z，原单行11501B，投影完整18字段。它是历史接受原件的字段投影，不能冒称原HTTP报文或新注册。Windows15:52:32.478Z固定runtime_identity文件的12项公开字段与原接受记录逐项一致：193、PID6072、instance `1c60fe14bf084f169350f0b6c0125ada`、package/source/manifest/启动时间等未漂移。未接收含lease_token的完整Windows身份文件。

首个未通过事件：Windows原CodeBuddy当前未运行，Harness没有UI能力；当前账户为未提升split-token管理员，已有普通账户停止SYSTEM项目进程的尝试未生效，可见原任务也未证明有停止权限。15:52三个旧项目进程1748/6572/6072仍活；owner/exe/start的独立读取此前被拒，不能抄旧PID强杀。CodeBuddy两条原会话索引仍在，但其已安装CLI实测没有按conversationId恢复能力。不能靠写stop标记冒已停，不能重试已取消的UAC或借SYSTEM；不能在401下用依赖claim的激活任务自举。

原恢复路线：原CodeBuddy通过合法现用权限完成已核身份进程停流及本机受保护接收/采用；Main按原有权入口完成local-01前向签发，保旧撤销史及task/lease/outbox；成熟受认证保密通道交付后，验新证代际实际配置与进程加载，再验register→heartbeat→claim→结果上传/幂等消费。任何未知提交/取件先查状态，不重签、不重算。新秘密不进聊天、URL、Git/Drive或QQ。

Hermes15:28:33Z对两原PID指定四键的/proc读证原件已完整实收：BOOTSTRAP_ACCEPT=1、DERIVED_NODE_ACCEPT=1，registry同固定路径。SHARED_ACCEPT=0存在但原API无消费者，不能拔高其效果。原pinned-HTTPS activate入口可作为现有合法路线；不为使用备用CAS工具去关闭全局开关或重启API。原activate不是幂等签发，未知响应必须对账；原register可能创建既有engineering canary，不能称零任务副作用。具体签发尚未执行。

## 研究与计时

FT2026.9默认C入口经junction指向D是Owner/CodeBuddy已报成果，Harness14:56已核venv及源码的实际D目标；复用，不派重装，不删现役junction目标。D行情12文件/8920153B/240669行是已报搬迁，不能自动替换冻结子样本。尚无SYSTEM研究子进程实际加载2026.9、成本结果被Hub接受或后继已执行的证据；Windows D有效研究仍0B。安装、工程、搬迁和日志不计研究产能。

原M1.5预登记的disabled/PENDING_VERSION是上次实测，不能以文件结案，也不重新登记；恢复通信后刷新当前PROFILE/版本READY/有效issuer/运行代/本批D数据及有限资源的真实生产decision，再沿同一task启用→领取→成本回测→D产物→Hub消费→自动后继。CP67的旧187委派过期只是历史采样，未凭旧票复活/改期。原ETH7994及治理8000/8003已接受范围复用，不重算或清未知财务字段。

Hub M2b：原RESOURCE_RESERVED seq8004已接受/投影，费用旧UNKNOWN项保留。唯一正式用途首运行T_run固定`2026-10-18T14:07:11.257435Z`；该次在LOADED_SOURCE检查失败，10.1403秒/exit2，输出完整、cleanup已验。无engine START、无成本结果消费、无成功后继；不补造START/结算或重试，也不拿Hub工程产物冒Windows D产能。

T_M仍为`2026-10-18T04:41:48.830Z`。M1/M1.5已过原期限且PARTIAL；M2原到期22:41:48.830Z，M3/M2b原到期10-19T04:41:48.830Z。首消费后6h实测吞吐、等待、有效字节并实施提产；固定T_run起每完整24h至少2000000000B有效研究落D，连续三窗后继续。当前未达成；不得重计窗口或灌盘。

## 原文档、发布与责任

Drive原01→02→00已串行更新并逐件整件读回相等：02从31786B历史堆叠收为4651B/28行当前快照；旧全文完整保存在历史文件`1J-FUsHE2qNue6D5Bb32KYmna7o86cpnh`，原件未截断丢弃。01保源，03仅在修法真实验证采用后补入，当前Source或虚构回归不冒Windows采用。此Git切面比15:11的Drive快照更新，后续仍串行对齐；消费者实读UNKNOWN。

原Dot两任务`6abf6770960c8191b28b1205f1274efb`、`6abf6872ccc481918cb19a69c9d39586`已原位改描述，未重建；自然触发与实际消费者接续待验。Hermes现役只补差额，日报BJT06:00/06:05=JST07:00/07:05保持。SOP原10-18 16:42:04JST期限不变，冷读仍缺端未全签；Git/Hub瘦身、状态超限根治、RSI等原余项继续，不能共同阻首研究。

Main本地thread `01a14520-813b-7662-b1e1-e2402d68a126`，接棒映射原Main `019e40ff-ce83-7791-9a83-5768cfa08586`；配置身份openai/gpt-6.1-sol/ultra。四层身份中配置有本机来源锚点，实际backend/base_url/response.model echo为UNKNOWN，不冒旧身份或提供商返回。当前原本地工作树、未提交/忽略原件及健康服务保留；无reset/clean/强切main/盲杀。

费用100CNY/BJT日上限及更严子限、原HELD/UNKNOWN保留，不重计不倒改；真钱只经Owner规则系统。此文件是恢复接续事实入口，不能作为研究、自然触发、正式FT9采用或恢复完成的签收。
