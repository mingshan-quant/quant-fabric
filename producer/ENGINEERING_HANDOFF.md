# 工程交件客户端 v1（B 现场运行）

适用：固定 producer local-01-qfthin；既有签名 HTTPS；仅显式清单、必要源码和脱敏反馈。此客户端不执行研究、策略或收到的源码，不安装依赖、不改214/Host/Guard/GEN，不管理SYSTEM任务。由B在原Windows写面安装/取证，不要求Owner转话或输入。

## 安装、信任及边界

Main发布的 engineering_client_v1.zip 需先经原已核认证取件程序取得，按认证index核完整bytes/hash/source_commit及包内清单，再在D盘独立暂存目录解包。源commit和压缩包完整hash由Main发布；此说明中的样例不是实际发布pin。不得自动pull main覆盖现役Core。
包中需要 producer/__init__.py、contract_v1.py、engineering_inventory_v1.py、pairing_client_v1.py、engineering_client_v1.py。只用现有Python及cryptography；缺cryptography仅阻签名，不pip安装、不停研究。
命令从该包根运行。先 python -m producer.engineering_client_v1 --help。所有模块/小样每件<50KB；安装zip是发行工件，不提交Git。不要把源码塞入策略包上传。

固定地址 https://47.239.19.85:18080，CA sha256 a2505b71aac3eaf562e59c25b208ea0df7927f83286ec6257d8852f096803c11。只加载此CA；校证书/hostname，无代理环境绕行、任意URL、重定向、insecure选项或Worker Bearer。
B仅用现有本机Ed25519私钥绝对路径，通过 --key-file 引用；--key-format 必须明确 raw32 / hex / pem，不猜格式、不显示内容、不生成或转移新钥。客户端核其公钥等于原已登记公钥。PEM必须未加密且为Ed25519；加密私钥不接受密码argv。没有这些能力就报准确缺口，不读秘密展示。

## 第一步：显式清单，取得待审回执

B根据当前必要源码（包含46文件导出后真实补丁）填写 engineering_inventory_spec.json。样例仅演示格式；不代表已有文件或批准范围。顶层恰好 source_version、files、entrypoints、runtime_dependencies；files每行恰好 path/role/version；入口requires仅引用清单内路径。
只逐项读显式相对路径，不扫盘。禁止env/账号/令牌/私钥、.venv/data/log/cache/.git；只接UTF-8文本及声明后缀。拒绝链接/reparse/hardlink、大小超限、可见读取竞态、敏感字面量和不透明内容。不得把检查器当作完整秘密审计；B交件前仍须保模板化、去掉实际账户配置。
文件最多63、单文件256000B、源码正文合计2000000B、清单50000B。Windows用受限共享CreateFile句柄持有祖先及文件；Windows实际执行仍需B现场回证，Mac组件测试不代现场通过。

以下PowerShell变量由B从既有受保护配置解析，仅是路径/格式或公开pin，不由Owner补值、不贴到聊天：
- $Py：现有D盘Python绝对路径
- $KeyFile / $KeyFormat：已有私钥路径/明确格式，不是值
- $CA：已有公开CA绝对路径
- $ClientRoot：已核包暂存根；$Out：该根下/原允许交件目录；父目录须存在
- $Commit / $IndexSHA：Main认证工件当前固定source_commit及实际HTTP index响应bytes的完整sha256，不是重新序列化hash

运行：
    & $Py -m producer.engineering_client_v1 inventory --root D:\qf_thin --spec D:\qf_thin\handoff\engineering_inventory_spec.json --outbox $Out --key-file $KeyFile --key-format $KeyFormat --ca-file $CA
预检可加 --prepare-only（不读私钥、不连接网络，生成内容寻址清单，不能算交付）。
发送先以签名GET /api/research/status 查同digest工程回执，再POST /api/research/source/inventory。输出 RECEIVED_FOR_REVIEW 仅为待Main审，不冻结政策、不签Core采用。
原文件不改。网络未知保留 outbox/inventory-<hash>.json；重试用原正文：
    & $Py -m producer.engineering_client_v1 inventory --root D:\qf_thin --resume-file <该绝对清单路径> --outbox $Out --key-file $KeyFile --key-format $KeyFormat --ca-file $CA
不因未知网络结果重造内容或刷nonce循环。每次命令至多一次POST；由原上传退避机制决定下一次，不阻本机研究。

## 第二步：认证政策，Main冻结后才交Source

签名GET下载原认证工件：
    & $Py -m producer.engineering_client_v1 fetch --source-commit $Commit --index-sha256 $IndexSHA --name source_file_policy.json --outbox $Out --key-file $KeyFile --key-format $KeyFormat --ca-file $CA
还可用同命令按index中固定文件名下载客户端/合同/相容性结论；不接受任意URL。每件完整bytes/hash/source_commit核同后只做本地无覆盖发布；旧文件不同则拒覆盖，需换新的明确暂存目录。
source_file_policy.json恰好9键：schema_version、policy_state、producer_id、source_commit、inventory_sha256、generated_at、expires_at、files(path→role)、entrypoints。
AWAITING_INVENTORY返回WAITING，不能POST Source；仅FROZEN_BY_MAIN有效期内可交。政策过期拒新交件，Main须前向刷新认证工件；旧清单/Source可保留，不倒改过期票。
source实际发送前会重新认证下载index及同一政策原字节，与本地文件/完整hash/commit核同，防止只给“看起来像政策”的本地JSON。

    & $Py -m producer.engineering_client_v1 source --root D:\qf_thin --inventory-file <原清单绝对路径> --policy-file <已核政策绝对路径> --policy-sha256 <政策完整hash> --source-commit $Commit --index-sha256 $IndexSHA --outbox $Out --key-file $KeyFile --key-format $KeyFormat --ca-file $CA

只读取Main政策精确files，角色、入口及当前字节必须与原清单一致；变动须作为真实新清单前向办理，不默改。Source ZIP固定ZIP_STORED、固定元数据顺序，同内容生成相同完整hash。SOURCE_MANIFEST.json只含原5键：schema_version/source_kind/base_source_set_sha256/entrypoints/files；base绑定inventory_sha256。文件表不含manifest自身。
独立qf.engineering.source.v1签名绑定ZIP/hash/manifest/nonce/时刻。未改四个研究合同。Source接收 RECEIVED_FOR_REVIEW 不代表代码合入、安装或运行。
网络未知只能原ZIP同内容续交，追加 --resume-archive <outbox/source-<hash>.zip绝对路径>。政策仍需当前有效；先查同digest回执，已有则不重复POST。恢复包仅核清单、stored元数据及原字节，不解压到运行树、不执行源码。不得换身份、清旧账或重算研究。

## 只读反馈与状态

执行前刷新公开相容性（不读取任何签名密钥，不发订单）：

    & $Py -m producer.engineering_client_v1 compat-refresh --outbox $Out

ETH优先，仅明确数量/名义不相容才查BNB；网络未知或陈旧报价不授权切币。规则取得时刻与交易所serverTime分别保留，报价以bookTicker.time为源时刻，超过30秒拒新入场。PUBLIC_RULES_COMPATIBLE_ONLY不代原生加载、实际订单或真钱资格；完整现装引擎结论和参数形式见同版execution_compatibility_v1.json。

    & $Py -m producer.engineering_client_v1 feedback --outbox $Out --key-file $KeyFile --key-format $KeyFormat --ca-file $CA
原HTTP响应字节原样存内容寻址feedback文件（每件<=50000B）；不会声称B研究已用反馈。engineering_receipts为AVAILABLE才按digest核回执；旧服务缺字段显示UNKNOWN，不猜远端失败。
输出仅固定状态/原因、公开完整hash、receipt_id和有限状态，不回显HTTP错误正文、源文件正文、私钥、异常路径或服务器任意额外字段；stderr不打印traceback。退出0表示本命令限定成功，3表示政策等待/过期，2表示未成。UNKNOWN不是通过；上传研究不受此交件支路失败影响。

