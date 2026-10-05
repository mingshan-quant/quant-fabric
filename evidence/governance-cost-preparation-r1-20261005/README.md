# 有限初始治理请求：离线费用准备 r1

同一 Source24 Cloud 工程任务的新增候选。工程分支仍为
`codex/source24-loader-offline-20261003`；没有新研究任务、第二调度器或第二资金账本。
R11 和 SOP2.18 已完成范围保持固定。本包仅 engineering_custody_only。

`cost_preparation.prepare(material, final_body, intent, tariff_bytes, now)` 逐字节绑定
原材料及最终序列化请求，核时间窗口、实际请求数参数、重试/恢复/回退/辅助请求为零、
文本/模型/输出参数及观察费率，输出可审阅的准备对象。`verify_packet` 从相同原件重新
构造全部字段；自算摘要不能代签署。CLI 有界读取文件，以独占创建保存对象：

```sh
python cost_preparation.py --material MATERIAL --final-body FINAL_BODY \
  --intent INTENT_JSON --tariff TARIFF_JSON --out NEW_PREPARED_JSON
```

CLI 无 SDK/HTTP/进程调用，始终 exit2 表示未获得支出资格。示例在 synthetic-fixtures/，
有固定测试时间，已经不是当前可启动窗口；材料、意图、body 均为合成，不是现场请求。
真实入口需本轮真实输入，不得改历史请求001或把示例当资源。真实准备结果保持
`reliable_total_cny_ceiling=null`、`actual_cost=null/UNKNOWN`、financial HELD、Provider 权限 false。

公开费率观察引用 [DeepSeek 官方价格](https://api-docs.deepseek.com/zh-cn/quick_start/pricing/)：
2026-10-05 观察 deepseek-flash / DeepSeek-V4.1-Flash，高峰未缓存输入每百万 CNY2、输出 CNY8。
observed-tariff.json 是有时间的派生摘录，没有原网页字节哈希、不可变价格锁或财务批准。
不把缓存优惠/非高峰费率纳入上界，不把字节数、context 广告或 max_tokens 当已证明计费界。
Token usage、thinking mode、Chat Completion 文档本轮读取超时，无这些语义的新核验证据。
因此只有 SYNTHETIC_BYTE_TOKEN_MODEL_ONLY 测试能演练 Decimal 费用算式、显式 margin 与向上舍入。
该模型中一 body 字节算一个假 token，**不是 DeepSeek tokenizer 或费用保证**；0.08 的测试结果
不是推荐限额、账单或 grant。真实 CLI 不开放这个测试开关。

`quote_guard_bridge.make_offline_guard` 加载固定952ae706…原 wrapper，沿其原一次保留计数
做 reserve-only 合成验证，再调用既有 Adapter.outbound/CAS 接口。它始终拒绝 install，
不启动 SDK 或 live transport。冻结视图只证明本次离线 reserve 的字节一致，不能证明
未来真实 HTTP 发送后的字节。wrapper 日志中的原 2.07 常量原样保留为历史字段；合成
回调传入的是本次算式值，未把 2.07 当报价。首次原计数及 CAS 已消耗后，异常、过期、
UNKNOWN、重启不得退款或重发。实际 c5e5da2 Adapter fresh admission 仍无条件 HELD。
未替换 guard、c5 executor、Adapter/kernel 或现役资源后端。

限定复核：

```sh
QF_COST_TEST_WRAPPER=/PATH/TO/PINNED/outbound_budget.py \
QF_COST_TEST_ADAPTER=/PATH/TO/PINNED/engineering_adapter.py \
QF_COST_TEST_KERNEL=/PATH/TO/PINNED/v8_canonical_kernel.py \
  python -m unittest -v test_cost_preparation
```

三份依赖从 source-index.json 的固定 Git 原件提供并逐字节核 SHA；不重复导出历史正文。
Cloud 本轮 27 tests PASS，Python3.12.14；仅临时目录 SQLite 原 canonical kernel。
CAS 正例明确以 synthetic_resource double 绕开真实财务门来检验事务结构，不能证明余额、
资源适用性或真实授权。负例同时调用未修改的实际 fresh 门确认拒绝。首轮26项中1个错误
来自测试 MagicMock 未代理 fromisoformat；tests-first.txt 保留，修正后的输出在 tests-final.txt。
未重跑旧 R11、日报或全仓测试；无 Provider/AIAgent/Worker/经济/生产执行。

可操作真实后继接口（均尚未由本包满足）：

1. 原 SDK 最终 wire request 的原源码/只检查回证与完整 byte identity，核最终 endpoint、
   body、reasoning/output 参数及全部 retry/recovery/fallback/auxiliary 在同一出站门内。
   已有 wrapper inspect_only 可提供 metadata，但其摘要不能证明 tokenizer/服务端 template。
2. 当前实际模型计费 tokenizer+服务端模板及完整输入 token 上界；或者 Provider 可核验且
   实际强制的全部计费 token/金额帽。还须证明输出参数包含 reasoning 与所有收费输出。
   无这个证明不接收调用方整数或“verified”JSON来补 live_billing_verified。
3. 对应调用时适用费率或真实账户金额帽的绑定与有效期，核计费及失败/长度截断消耗。
   公开价格观察和未缓存最坏费率算式只完成算术，不保证未来价格。
4. 原有权办理者作本次量化费用决定，真实上游余额/分配/扣账接口与既有 atomic claim
   consumer 的适用接受。Owner 文字、Builder 字段、wrapper 和技术 GO 均不能自行变 grant。
   不要求待审候选未来自己的签署才能构造或审阅它。

接收者仍为 Mac 现场集成/原 Hermes 治理消费；Dot 原接续负责托管。两次历史探针及 UNKNOWN
费用不改；新支出 HELD。没有 QQ/邮件、paid、request002、生产权限/队列/签署/部署或 merge。
任务推荐施工窗口仍 TASK-Source24-loader-validation；Environment 发布只是环境模板保存，
不代工程执行或资格。实际窗口重命名能力本包未调用或宣称已完成。
