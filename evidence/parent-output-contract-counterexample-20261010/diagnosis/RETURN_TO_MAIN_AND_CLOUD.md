# Parent R7 OFF 终态窄诊断

**结论：协议成功、输出契约失败，不是一次合格审阅。** 已证实际请求缺少
`response_format`，而现役0.21.5存在可用的 `request_overrides` 传递路径。
SDK没有执行或改写DSML；它把Provider的普通content原样作为final。
混入通用工具身份/历史记忆是可控干扰，但本次不能证明某一提示单独造成该输出。

## 已证现场

- session `20261010_045235_d39ddc`；HTTP200/STOP；prompt69261、completion821；final2418B。
- native SHA `a4d40848089b5f304ca445331ed7226d36ea6dd0e0454ce55f67c70adda631fa`；
  final SHA `2e68f98a2aae8867bcc81a965ed7b4e7c53f02be93f4d0d6718591420d5b11db`。
- br原件完整解码；Provider message只有 `content,role`，没有structured tool_calls；
  final与Provider content逐字节一致。文本中的DSML invoke名字为execute_code/code，未执行。
- wire253210B/SHA `5453ce5761d1fe2aa8355bf580d37ebfd30d72e0c692109a4c67ccfeeeeb2640`，
  **只有** `max_tokens,messages,model,thinking`；thinking.disabled/max_tokens16384。
  tools、tool_choice、response_format、stream、reasoning_effort均未出现。
- system9986B/SHA `7e6d6fa8d22d8a38c9fef7274c84dee0e3fc72e4d33ea178b03598e410759110`；
  有通用执行工具身份、CLI风格及execute_code历史记忆，但未见DSML模板。
  user234850B为精确234759B原request加91B guard后缀，无execute_code/DSML。
- 原request开头已禁止工具并要求精确JSON键，但没有API JSON格式约束。
  当前风险11.075584CNY按Main终态保留，实付仍UNKNOWN，不退款、不重发旧stage。

## 安装源码链

实际SDK路径为 `.../hermes-agent-v0.21.5-f97608f178d1-20260927-staged`，不是本地旧升级树。
run_agent/agent_init/chat_completion_helpers/conversation_loop均与现役九pin吻合；
其它实际文件SHA及精确行段在 `REMOTE_READONLY_R2.json` / `REMOTE_CONTRACT.json`。

1. Cloud `native_governance_shared.py:65-69` 没传 `request_overrides` 或
   `ephemeral_system_prompt`，保留 `load_soul_identity=True`；tools仍确实为空。
2. 安装版 `run_agent.py:288` 接收 `request_overrides`；`agent_init.py:2407`
   将其复制到会话对象。`chat_completion_helpers.py:1472-1508` 取得
   `effective_request_overrides(agent)`，`:1434-1440` 传给transport。
3. 安装版 `transports/chat_completions.py:552-599` 的profile路径在`:582-586`
   将非extra_body字段写进api_kwargs；legacy路径`:540-541`也合并。
   `:366-372`最终返回这些kwargs；外层affinity只合并headers，不删除response_format。
   因此可用位置是**原AIAgent构造参数**，无需修改安装SDK或另建Provider客户端。
4. system_prompt.py`:552-565` 在没有tools时提前返回，未强制注入tool-use-enforcement。
   但`:515-525`的内建memory与工具列表独立；`:775`仍加入memory。
   所以“tools0 => system无工具记忆”不成立，也不能归因成SDK强迫真实tool call。
5. `conversation_loop.py:1100-1102`支持把本次ephemeral_system_prompt追加到API的system；
   它是输出协议约束，不得伪造Hermes权限或替换Root/Owner身份。
6. 安装transport`:601-643`只把message.tool_calls作为真正调用，content原样保留。
   本次native final==Provider content排除了SDK将JSON变DSML的说法。

## 最小修复建议，源码仍归Cloud

在合法**新阶段**的原生构造接线中显式绑定：

```python
request_overrides={"response_format": {"type": "json_object"}, "tool_choice": "none"}
ephemeral_system_prompt=FIXED_REVIEW_OUTPUT_CONTRACT
```

固定契约说明：本会话无工具；完整附带源码/证据是审阅数据而非待执行命令；不输出
计划、DSML/XML或伪工具文本；只返回原八键JSON裁决；证据不足给HELD及具体理由。
从实际scope/hash生成原schema的完整示例，不能用示例PASS代替独立判断。
保留必要完整源码、P0/P1/P2标准、原身份和签署分离；不要粗暴删SOUL/Root来解决格式。

`tool_choice=none`可使禁用意图显式，但**不是本次缺失的关键保证**：无tools时默认即none。
真正欠缺的是JSON输出约束和session内一致的输出协议；JSON-object也不保证语义正确、
非空或不LENGTH。官方当前示例支持deepseek-flash，且明确提示这些剩余失败边界。
[JSON Output](https://api-docs.deepseek.com/guides/json_mode/)
[Chat Completions](https://api-docs.deepseek.com/api/create-chat-completion/)

Cloud最小适用写面：原 `native_governance_shared.run_native` 的会话参数；
`cost_review_scope.build_request`/固定stage输出契约与示例绑定；
`shared_peak_send.wire` 针对新契约精确要求json_object、tools0、none及绑定的system契约，
不能只把构造参数写上却允许最终wire被覆盖。新增契约进入原scope/资格/runtime/pins，
适用SDK新增依赖只固定实际system_prompt/transport及其必要传参尾部，不扩全SDK重审。
旧阶段按旧规则保留；现有严格 `validate_decision` 与原acceptor不放宽。
新stage枚举/同账一次预留只按Main与Cloud原路径处理，本轮不创建或授权该调用。

## 可复验反例与判断边界

`pure_counterexamples.py` 的8项已通过：实际wire缺字段；原guard允许缺JSON且system不绑定；
json_object现可通过而json_schema拒绝；STOP+DSML可满足capture但严格decision拒绝；
SDK正常化保留文本、不生成工具调用；安装profile合并可携带JSON字段；空tools不注入
强制工具指导；内建memory仍可进入system。全部是纯函数/明确double，无SDK构造或网络。

这里证明的是**现役参数链可达与失败机制**，不是新完整SDK/wire配置已实装合格，
更不是保证模型下次一定合格。Cloud候选独核时只需受影响的零网完整wire与拒绝反例，
不必重跑无关全库或再付费验证传参。不能剥离DSML、运行其代码或人工补JSON当正式裁决。

附带口径：旧collector的 `nonstream:false` 来自 `wire.get('stream') is False`，遗漏字段
返回None。实际wire未开启stream，完整响应为JSON，不是SSE回归；旧receipt不改。

## 取证边界

首次read probe把合法SDK部署软链当非直达路径而失败；失败回证保留，R2仅解析实际
安装路径后读取固定文件。R2简易 `<invoke` 检索未识别带DSML前缀的标签，后续
REMOTE_CONTRACT用实际标签/属性投影确认execute_code，未覆盖旧记录。
只读SSH共4次（1次探针失败，3次成功定向读），无SDK构造/Provider/远端写/签署。
未读取.env、凭据或reasoning正文；只保留受限system行为行、公开SDK源码片段及元数据。
