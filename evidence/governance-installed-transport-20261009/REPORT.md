# R4 installed transport 独立限定回证

时间：2026-10-09 09:43 北京时间（原生补测完成 01:40:35 UTC）。
接收者：Main；本报告不表示 Main 已消费。Reviewer：01a11dea-f0ee-7b30-b370-23d916676a2e，未参与 Cloud R4 实现。

## 裁决
**已安装 OpenAI/HTTPX 假 Provider 兼容范围通过；真实 AIAgent 构造、共享 transport 检查和正文形状通过；完整原生发送资格仍有一个 timeout 反例，不签整体 GO。**
1.60 元仍 HELD，2.17 元未批准，两个未来资格 pin 仍为 null。无付费调用、真实业务 --inspect-request、真实密钥/state、Hermes 或 Registry 签署。

## 固定身份
- Cloud metadata：60b6234d837f01493030556a6b1dc3581b5c3898
- payload：b13aed0f9bc4b38a21b229eb68c4cce038a456eb
- manifest：766b2d1fbcdb31adcb6b6c1bcf603085c25c407dde440260ef69f83b92a056ad；14 件/90954B。
- Hub 实际 venv：/opt/quant-fabric/06_services/hermes/hermes-agent-v0.21.5-f97608f178d1-20260927-staged/venv
- 实载 Python 3.11.15、SQLite 3.53.1、openai 2.24.0、httpx 0.28.1、httpcore 1.0.9、python-dotenv 1.2.2。
- 六项 Hermes policy 源码 pin 全匹配；process_bootstrap.py 为 32c754f552ad6e043267c6284e91677e2fa69d71e404e9c620c09ca51bb2da40。

## 已验证两层，不混称
A. hub-results/launcher-result.json：9/9。真实 SDK/HTTPX 序列化及最终钩子，底层 HTTPTransport.handle_request 为 fake Provider。覆盖当前 cap 拒绝、成功、连接失败、HTTP500、length、截断SSE、HTTPX重试拒绝、SDK重试拒绝、最终钩子前篡改拒绝；单次预留、二发拒绝、重建 guard 不补票、UNKNOWN 不退款。
这层 Hermes 对象为接口 fixture，不是 AIAgent。为进入 fake transport 的正例仅将 guard 的内存 financial 布尔作 test double，不改 cap、Owner 原字节或未来 pin；五次假 transport 调用不是实际模型调用、不是批准。隔离目录内的资格样本是合成数据，不可用于生产治理。

B. hub-results/aiagent-once/result.json：一次真实安装 AIAgent 构造/run_conversation，15.364 秒。原 client 对象、实际共享 _SharedTransport、最终 HTTPX 钩子均实际经过。policy 将真实对象初值 Hermes attempts=3、recovery=5 收窄为1次尝试/0恢复，SDK本来0重试、tools=0。
捕获3335B最终正文，SHA256 81b5c641ebf29fb7a3b29fd94d7ddfdceef8cd01bcff6888432b32dc12aea6a5：system/user 两消息、max_tokens=8192、stream=true、thinking/reasoning/stream_options，通过原 R4 wire()。
本层只用 synthetic config/SOUL/request/dummy key；无金融布尔替身、批准绑定或业务 session reservation。捕获后 BaseException 停止，未调用底层 Provider。Hermes 包装层返回 dict 不代表业务成功或完整 provider 终态。本层 result.pass 只表示构造、policy及正文形状，不涵盖全部 BudgetGuard.reserve 检查。

## 新发现：实际发送 timeout 不被 client.timeout 单独约束
捕获 request.extensions.timeout = connect30/read600/write1800/pool30。固定 R4 reserve 要求四项均 <= MAX_SECONDS=420；check_captured_timeout.py 对已捕获值执行固定源码原表达式，确定返回 false，预期 peak_once:timeout。
实际 agent/chat_completion_helpers.py::_stream_timeouts 根据 provider/model request_timeout_seconds 或默认 HERMES_API_TIMEOUT=1800 和 stream stale 设置流式请求超时；覆盖了 runner 只设置 agent.client.timeout / _client_kwargs 的设想。
这是**无生产配置 fixture 的确定反例**，不推定生产配置也缺少较小 provider timeout；本次按授权未读取生产配置/秘密。Cloud/Main 可选：固定并证明适用的非秘密 provider/model timeout 配置在实际最终请求生效，或限定修 runner 的最终请求超时绑定；保留420秒上限，不通过调大 guard 放行。只需受影响范围复验，不需重做本9项或真实付费探测。

## 隔离与写入
bwrap net/pid/ipc namespace + cap-drop ALL，生产 config/ledger/业务state未挂载；.env未挂载。独立0700 HOME/state，只有本 review 子目录可持久写；安装 venv、候选与逐文件选择的2164个Python源码只读挂载（不复制41MB源码库）。实际模块加载571项留身份索引。
原生网络负例 errno101（ENETUNREACH），源码写打开 errno30（EROFS）；原生与父 netns 不同。CPU/内存/文件大小/55秒wall有界。fake HOME 内产生的 state.db 是本次隔离样本，不是生产数据库。
SSH/scp只搬本审阅证据，不属于隔离测试进程的 Provider外发。未改候选、生产配置、包、维护任务或 Ampere HOME；未安装依赖。
首次 host 默认 Python launcher 在 SDK前因 removeprefix 不可用失败，保留意图/失败；随后显式调用已安装3.11.15。无业务会话重试。两次本地下载未完成前的读取失败为取证时序错误，下载完成后读回成功，不算运行失败。

## 剩余实际门与责任
- Main/原Cloud：处理上述timeout绑定反例；原始结果不覆盖。
- 有权治理者：真实费用/余额/现行资源与旧UNKNOWN消费结清仍按真实来源；本审阅没有读取或重置它们。
- 如需改变1.60元上限或未来批准/资格pin，必须由真实有权流程处理；本测试不能代签或据此付费。
- 实际生产配置、SOUL/原请求内容、真实业务启动与终态、外部Provider、Hermes业务裁决和Registry消费均不在本通过范围。
- 报告及原件只保存本机/Hub私有审阅目录；未发Google/Git或通知外部。Main按原接收链处理。

入口：本文件；RESULTS.json / EVIDENCE_INDEX.json；原样证据在 hub-results。

