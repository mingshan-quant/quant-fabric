# 云地协作接续：已通范围与真实缺口

原Mission与唯一集成者不变；共享权威为固定Drive SOP-2.16。业务时间为北京时间2026年10月3日，原UTC为10月2日。R72、GitHub基线与旧授权不重做。此文是工程接棒，不是全批接受或盈利声明。

## 实际工作与回证

| 路段 | 实际状态 | 证据与责任 |
| --- | --- | --- |
| Mac→Hub SSH443 | 可用并实际采用 | 本轮准入、取证与文件传输；维修后备，不是Cloud执行代理 |
| Dot→原支持事件 | 已接收、已查询 | Dot原线程01a0f1a4-492a-7010-a3dd-900d27fb90f7；[PR7评论5952637713](https://github.com/aba415319ming/quant-fabric/pull/7#issuecomment-5952637713)，02:01核同一支持聊天无专员新答复 |
| Dot→目标Cloud | 尚未恢复 | 原UNKNOWN37fdb3f9-ddf4-4f48-86e0-65b06ac9be18无task ID；rev10环境可见不等于执行器恢复；没有原样重试 |
| Cloud执行器 | 厂商事件未解决 | 原capabilities错误与exec-server transport disconnected；Edit/普通Work不能代目标Cloud运行；没有新Cloud commit |
| GitHub→Hub指定工件→GitHub回证 | 既有链已通 | codex/hub-receipts；固定工件托管不授予执行/生产接受 |
| Hub→Windows Worker→Hub | 本轮真实跑通 | 任务g1g2-collaboration-20261003-lease-check-001；V1.1.23.132；原safe_task_ingestion及节点认证claim/result链 |
| 通用GitHub请求→Hermes治理执行 | 尚未形成通用资格 | 现有研究settlement receiver是限定域，不可冒用为任意工程任务；原治理/独验责任保持Hermes |

本轮工蜂检查由Mac集成者沿已批准工程范围发起，**不是Dot/Cloud自动发起**。02:09:08进入pending，02:09:51实际claim，02:10:06完成15秒检查和5检查点；02:11:32结果入Hub，结果身份result:568c4a2050aa1dd92653587495c71df1b44ddc0696d41a577a34853078fdac99。runtime generation ab6b4f5063394c76ad632dd8ccda4af6，源码c3090357025785e0561eb9b7f0ef1ab9fd01dcf41bb096af7ec0a2537edf2dfa。证据在Hub原inbox保留，检查无交易、无forward/dry-run/live-small。经济净增为0。

同ID沿原准入重放：task_id_seen/completed，无新ingested、无canonical_transaction；不换名重跑。原claim重放缓存、generation fence与outbox机制复用。本轮没有强制生产断网/重启，不能据此签跨自然中断完整恢复。

## 可复用的只读回证工具

`tools/engineering_task_receipt.py`是单次观察器：从既有Hub tasks/results各最多256KiB尾片按task_id关联，公开必要身份与原行哈希，不输出lease token/原始details。不派任务、不签署、不授予分配、不加定时器。缺源、损坏、身份冲突或材料不全保持UNKNOWN/CONFLICT，不把尾片缺失判作NO WORK。

```sh
python3 tools/engineering_task_receipt.py \
  --root /opt/quant-fabric \
  --task-id g1g2-collaboration-20261003-lease-check-001
python3 -m unittest discover -s tests -p test_engineering_task_receipt.py -v
```

源码/测试作为候选交付，调用只产生观察，不等于Hermes正式接受或生产部署。原始live数据库不入仓，原任务、结果与经济材料留Hub。适用独立技术复核和后续裁决另附身份，不给Builder测试改名签接受。

## 接续要求

- Dot继续原支持事件与原生Cloud工具的状态变化接收；没有新恢复事实不重复UNKNOWN创建。恢复后使用正确quant-fabric目标任务、Shell、当前main/SOP、Cloud自身commit/push，读回后才宣称恢复。
- Hub现有托管消费者不改成任意远程执行器。任何后续工程行动需要原治理登记的明确purpose、task/commit/manifest身份与适用有限资源；托管ACK不得作治理signature。
- 工程观察工具可由Cloud在恢复后的隔离夹具中校验，再通过既有GitHub托管交付；不得由Mac代跑冒充Cloud新结果。
- R13/H65的66/65、R14/H66未签与Source24/request002原状态保留。本次canary不消耗经济槽，也不放行未资格运输。
- 知识覆盖按实际发布读回分列；此前受拒02不重试、不代写。03未形成后效经验不晋升。

完整本轮原件保存于Hub原r72-research-continuation-20261002/collaboration-flow-20261003目录及对应Mac同名目录；包含本次Owner原文、接收、模型、准入、Worker证据、重放和适用审阅。Google/Obsidian入口由发布回执关联，不把本文件存在写成三端同步完成。
