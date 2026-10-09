# R5费用定向独核与已安装SDK复验
结论时间：2026-10-09，北京时间。委托写面仅本R5目录及对应Hub私有隔离目录。
结论：**默认配置的受影响timeout技术范围通过；R5完整较小配置兼容范围NO_GO，存在一个可复验阻断。**
这不是Hermes业务签署、Registry接受、真实Provider验证、费用放行或生产部署。

## P1 / R5-TIMEOUT-001
位置：closure/runtime/sdk_once_policy.py:80-81（narrow_client），及其validate对应类型要求。
真实已安装Hermes在provider/model配置存在时，将浮点秒数直接传给OpenAI SDK；SDK.timeout会保留该float，不保证是httpx.Timeout。
- provider=120：实际AIAgent构造成功、policy.apply成功，在narrow_client拒绝 timeout_client_shape，最终wire未到达。
- provider=240/model=90：实际构造后SDK timeout=90.0(float)，_client_kwargs.timeout=90.0(float)，同一位置拒绝。
- 原Cloud源码提取测试用fake agent始终构造httpx.Timeout，未覆盖这个实际已安装形状。
- 安全意义：这是合法较小timeout配置被误拒的兼容/可用性阻断，不是证实超时超限请求发出。没有付费或网络外发。
- 定向修复建议交原Cloud：在保留有限正数、<=420及config优先级检查的前提下，处理真实SDK支持的scalar timeout形状并归一为四项值；不接受bool/NaN/无界数，不提高配置值，不修改生产配置或扩大审批。保留现有环境/config漂移、重建和最终wire拒绝。修后只复验两项实际小值及受影响拒例，不重跑全项目。

原件：
hub-results/runs/provider-small/result.json；
hub-results/runs/model-small/result.json。
实际源码补证：
- Hermes agent/agent_init.py SHA ce93f1d5acd4727d0005b46d7054d8892a55c820be40ebc7f594695f576b4d81，806-807行 client_kwargs["timeout"]=_provider_timeout；967行从get_provider_request_timeout取得。
- OpenAI _base_client.py SHA 383b1acf9de56a41533ca7fd1a39836f68a396f212b938a9c75f68a71c895347，389行 self.timeout=timeout。
两者结合实际model-small初始类型记录，已定位到具体兼容边界，而非猜测模型能力或生产配置。

## 固定交付与安装身份
- payload cd79bc9b6f320f9fe8d5c4ddaa5964083fd17795。
- metadata efac44a5b6f4736ba03459175630acc1eb7fb913。
- namespace evidence/governance-send-once-r5-20261009。
- manifest 42118813c10952c99c445bdefa453317091514577b3b2ef072ebf2c740110ab7。
- 完整16件68715B全部用git show固定提交取出并核SHA/字节；未checkout或修改MainGit。
- policy SHA 2086612da1c7ebf1ecf40aa8c3c81a3aa99539908aac02651f0dbcf829f9148b。
- runner SHA 1973fb362742007d0686e4660041887b03ba8c51b47a0e52cc40d730a6dfd644。
- 实际生产安装指向：/opt/quant-fabric/06_services/hermes/hermes-agent-v0.21.5-f97608f178d1-20260927-staged。
- 原受检0.21.5/f97608f178d1ffeca59860195ab7da295f7c8e5f；8项政策源码pin及process_bootstrap pin匹配。未对0.21.6检查或预签。
- 实际Python3.11.15、SQLite3.53.1、OpenAI2.24.0、HTTPX0.28.1、httpcore1.0.9、python-dotenv1.2.2。
- 每个实际case完整loaded_source身份在原result中；安装路径、8pin在hub-results/INSTALLED_IDENTITY.json。
- R4三模块peak_send_once/approval_contract/outbound_budget字节未改；sdk policy apply/validate原重试控制函数AST未改。因此复用R4九项SDK/HTTPX fake-provider范围，无需再跑九项。见R4_REUSE.json。
- R4原600/1800失败及原费用记录未覆盖。

## 真实最终wire及拒绝范围
| 场景 | connect/read/write/pool 秒 | 结论 |
|---|---|---|
| 默认流式 | 30 / 420 / 420 / 30 | 真实AIAgent→OpenAI→HTTPX最终钩子通过 |
| 从当前_client_kwargs重建真实client后的流式 | 30 / 420 / 420 / 30 | 新client身份与原对象不同，已过policy验证 |
| 真实AIAgent禁流式路径 | 420 / 420 / 420 / 420 | wire校验通过，stream键按SDK正常省略 |
| provider120 | 未到wire | 合法小值被类型误拒，P1 |
| provider240/model90 | 未到wire | 同根P1，实际scalar=90.0 |
| provider600/model90掩盖冲突 | 未构造AIAgent | timeout_config_bound，符合fail-closed |
| 绑定后config改400 | 60 / 400 / 400 / 60（拒绝的构造请求） | timeout_config_drift，不发送 |
| 绑定后env read改600 | 30 / 600 / 420 / 30（拒绝的构造请求） | timeout_environment_drift，不发送 |
| 绑定后client改600 | 30 / 420 / 420 / 30（拒绝的构造请求） | timeout_client_drift，不发送 |

注：负例捕获的600是有意注入、在钩子中拒绝的请求配置，不是被允许的外发。未声称任意环境漂移后四项永远自动变小；应当拒绝而不是静默覆盖。

## 探针自己的纠正链
1. 首个env-drift探针把最终四项断言排在RequestTimeoutBinding.validate之前，报AssertionError遮住本应出现的environment_drift；其原件保留。新增独立env-drift-r2只调整探针检查顺序，与实际runner/guard先policy_check后timeout检查的次序一致。零网络同资格复验得到准确timeout_environment_drift。
2. nonstream探针总pass错误要求JSON显式stream=false；真实SDK省略该字段，原wire_profile_passed=true且四项420，未出现候选异常。对保存wire作限定结果纠正，不修改原pass=false原件、不重跑业务、不把探针错误交Cloud返修。
3. 因此9个逻辑场景中7个范围满足预期（包括拒绝），2个小值场景阻断；共10次隔离fixture启动，包含一次env探针修正复验。不能直接用launcher pass总数代替判读。
4. 最初只读源码索引用Hub默认python3（3.6）解析新版语法失败；未执行候选，后改用已安装venv只读解析。与候选或业务失败无关。

## 隔离与执行边界
- 每case私有HOME/state/tmp，fixture假config、假key；从未挂载生产HERMES_HOME、真实业务state、14_ledgers或安装.env。
- bwrap --unshare-net/--unshare-pid/--unshare-ipc、cap-drop ALL；安装Python源码和依赖只读，只有本case私有目录可写。
- 每个case实际namespace与父进程不同；TEST-NET只读负探针遭ENETUNREACH(101)，源码写打开遭EROFS(30)。这不是修改全机网络。
- 每case CPU35秒、地址空间1280MiB、文件4MiB、外层55秒；顺序执行，无并行冲击Hub。已全部结束，无新后台任务。
- 默认/重建/非流式确实构造实际AIAgent并运行其请求整形至原HTTPTransport最终钩子，捕获后停止；这是比单独OpenAI fake-provider更大的安装兼容范围。
- 本轮没有Provider响应，没有真实业务--inspect-request，没有进入真实run_native审批/消耗state，没有业务session初始化。fixture AIAgent自己的本地会话仅写私有目录。
- 最终捕获器不调用真实reserve/真实transport；未伪造未来批准pin或把financial允许位改true。真实guard单预留/截断/零重试范围复用未改代码的R4九项fake-provider测试，不声称本轮产生新的真实Provider或计费验证。
- 重建仅覆盖同进程当前已收窄_client_kwargs的实际client创建，不授权第二业务会话，也不声称覆盖被禁用的自动恢复/任意换provider。
- 零网络测试不证明服务器取消或计费结束，420秒是这些socket项上界，不是网络调用实际总费用保证。

## 当前门与下一接收者
- 1.60仍HELD。R5固定峰值保留2162688微元与1600000微元上界不相容；2.17尚未批准，未来amended_owner/reviewed_send_qualification两个pin仍null。
- 技术默认配置通过不让本固定候选实际派发；也不把新技术review当未来批准或Hermes签署。
- 本次给Main精确反例，由原Cloud修较小值实际类型兼容；不改候选、不与成本消费者Cloud写面竞争。
- 后续适用技术复验之后仍要真实资源/授权绑定、原治理登记、t_6d3eba11业务办理和实际消费。这里均未执行或自签。
- 本地原件和Hub隔离原件已回收读回，16项/1383190B见HUB_READBACK.json；Google/Git发布和Main实际接收不由本报告自称。

