# R7费用窄独核：算术通过，执行保持HELD

复核时间：2026-10-09 12:11北京时间（程序原UTC见RESULTS.json）。
结论：LIMITED_SOURCE_ARITHMETIC_GO_EXECUTION_HELD。
仅供Main集成参考，不是Hermes签署、资源登记或付费执行资格。

## 固定身份和实际覆盖
- payload：7a99e6ec293fcab2627a7d4f800de97d082dcd1f
- metadata：42f2a962b32369d4e31c54553687bc19eeaf6cd7
- namespace：evidence/governance-fee-feasibility-r7-20261009
- manifest SHA256：52e983b9a37e114a80a3febaf59f9ca79fc12c662feb8c1f622e82edccc6bf18
- 11件/44712B逐件size、SHA256、Git blob与metadata同内容核对通过。未fetch、未修改原checkout。
- R6 approval_contract逐字一致；peak_send_once旧固定身份a04d009850a9db4601e4d8b246f099ecc7ac6b835ecc20012de9818a4837d42b核对；导出的wire/check/strict函数AST与R6一致。没有把R7当作新出站guard。
- Cloud15项测试记录只是Builder原件；本次另外执行8组独立检查，包括45种边界枚举、全部8192种输出上限、整数反解边界、原批准伪造/过期、两份报告语义和重放无改写。全部通过。不复跑整个SDK。
- 审阅器首次误读REPORT_NATIVE外层结构导致KeyError，已留REVIEWER_RUN_01_FAILURE.json；修为校验exit2并解析output。候选无修改，不将该审阅器错误算作候选故障。

## 来源资格
当前公开官方来源实际读回：
1. [中文定价](https://api-docs.deepseek.com/zh-cn/quick_start/pricing/)：Flash峰时cache-miss输入2元/百万、输出8元/百万；低峰1/4。工作日峰时09–12、14–18，另有中国法定节假日例外。账户余额/币种未在本独核重新查询，不能据页面推定实际账户账单。
2. [模型元数据](https://api-docs.deepseek.com/api/list-models/)：context_window是输入加输出总容量；Flash的1048576出现在官方响应示例，不是本次已认证账户/models读回。定价页对应1M。本结论是指定模型容量假设下的保守算术，不伪称实时账户模型身份已证。
3. [Chat Completions](https://api-docs.deepseek.com/api/create-chat-completion/)：max_tokens约束生成总量；reasoning_tokens是completion_tokens_details内部明细，不能另加一次reasoning费用。未在该公开请求schema发现可写的输入cap；这不等于断言厂商内部永不存在相关能力。
Cloud对其余token_usage/Responses/Anthropic页的记录作为有出处的继承材料，本独核未换API路径复验，也不凭这些旁证开放另一Provider入口。公开网页未取得原始字节hash，不捏造网页SHA。

## 算术与边界
以CNY微元作整数计算：
- I+O<=1048576，O<=8192，峰时最大2I+8O = 2146304，即2.146304元。
- 原矩形保留额2.162688减去重复占用的上下文0.016384，仍比已批1.60高0.546304。
- 单次I<=767232且O<=8192时恰好1.600000；I=767233时1.600002，必须拒绝。
- 八次是批准上限，不是必须消费；若八次各用满相同输出帽，其每次充分输入帽为67232。不得将单次767232证明扩成八次资格。
- 只降低输出而不证明输入不够：峰时即O<=1仍为2.097158。
- 上述都是上界或反解，不是实际token数/实际费用。已有UNKNOWN与旧消耗不变；本独核零模型调用、零SDK、零生产写，不注册、不退款。
- 原R6仍保留2.162688矩形拒绝逻辑；本审阅的2.146304不会自动改变它。任何未来采纳较紧证明均须由Main/Cloud修改相应资格并独核，不可把本GO直接用于绕过原guard。

## 当前证明缺口及不增预算路线
固定11件内没有匹配当前完整final-wire的已认证tokenizer/normalizer/postprocessor/API模板，也没有已证厂商输入硬帽。131072B wire限制、中文字符比、局部上下文或旧inspect都不是所需输入token证明。本轮未读取秘密真实请求、未下载tokenizer、未触原403目标或替代入口。

允许继续的无费准备：在原写面使用合法已有、身份能验证的完整token管线/模板证明，或公开且适用的服务端输入硬帽；绑定实际最终wire、全部system/user内容、模板附加token、模型版本、单次send/output cap，再由现有guard fail-closed校验。当前包不能证明这些材料已存在或此路线已可执行，故不承诺“换tokenizer就能跑”。证明可先做，不要求未来自身签署先存在。

低峰不是已可用替代批准：同一联合容量按低峰算术为1.073152元，但仍缺实际账户价格适用、全计费区间低峰及出站资格。旧08:00–08:30窗口不自动重开，客户端timeout/kill不能证明服务端停止计费。仅当前处于12–14不构成放行依据；不创建新窗口、不改价格guard。未来如这些事实可免费证明，可以作为原额度内技术路线另行适用审阅，并非默认必须增加额度。

因此当前准确状态为HELD_NO_AUTHENTICATED_NARROW_INPUT_BOUND。1.60批准原文保留，未被本独核消费或提高；2.17未批准；原截止2026-10-10 08:00北京时间不延长。新无费证明先补，不能把加预算写成唯一解。

## 下一接收及限定
Main接本目录；Cloud保留实现写面。只有Main核齐实际资源/财务状态、适用证明、单次原生资格、最终wire及独立接受后，才能判断是否允许后续执行。
本独核没有证明Main已读取本次文件，也不替其登记消费。没有发起任何Hub业务、账户查询、Provider请求、SDK构造、通知或模型调用。
不扩大到全项目停工：Worker/SOP与不依赖本付费治理调用的已授权工程可继续。研究额度和资金交易不因本技术结论产生。

