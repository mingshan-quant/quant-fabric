# 云地协作接续：已通范围与真实缺口

增量事实（北京时间03:30:20）：原`hub_cognitive_observer`自然周期已COMPLETED，同一delivery5500d8d5、feedback91dd9b3不变；[原始读回](../evidence/collaboration-20261003/NATURAL_CYCLE_RECEIPT.json)及[Google同身份记录](https://drive.google.com/file/d/1pS9nFobHcBjMv0TrEFP26XvrabeHGbe5/view)。这是托管消费者自然接续，不是Cloud恢复、Hermes正式接受或新经济结果。03:27冻结接棒中“待观察”保留为历史时点，本条只推进当前事实。

完整本批证据入口：[37成员manifest](../evidence/collaboration-20261003/manifest.json)、[发布覆盖回执](../evidence/collaboration-20261003/publication_receipt.json)、[Dot实际读回和接棒](../evidence/collaboration-20261003/FINAL_HANDOFF_RECEIPT.json)；[Google阶段](https://drive.google.com/file/d/1TaLV-KqrmgOMO0PCw-H-jLm0VWinIBqT/view)、[原始证据包](https://drive.google.com/file/d/1O9Q5WVDGfv8vdkNMBkYlBQjyOUPlen0C/view)、[接棒回执](https://drive.google.com/file/d/1NHbD2gRPJPhsaaEYJ-1TD2otPGlbdv1L/view)。Google和Hub读回已验证，Obsidian为本批摘要/执行入口镜像，不是全库备份。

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

### 本轮托管恢复与资格

Dot实际跟进在PR8评论5958743784发现本轮两个活动交付违反原有界队列约束；队列已改为单活动，旧完成交付与被修补候选分别留历史。随后实际fetch证明Hub认证正常，源分支共用临时tracking ref而非快进拒绝；修补仅给本地`refs/remotes/delivery`的已校验源fetch加替换语义，不改远端历史、fixed commit/manifest/anchor或自动执行边界。

原实现取自PR3 `092c33a51d00ce04cb51009cc2f6e0f114d7b649`，生产旧接收器SHA256 `4be244e3abcd23e3dd1e054abd04128dd631192783dbffd3d01ffb5a46d64976`；不是把main已有文件删掉重建。新接收器 `e3f17ebaf956fb9257716117b5630f96403cfdd5617ab26917dfc3725b89fda4`。

独立技术复核发现原安装器receipt写出后异常/硬中断会留陈旧binding。新增/2四目标journal把receipt纳入前像恢复，安装attempt有唯一nonce防止同源码重装覆盖先前COMMITTED journal；/1保留原三目标兼容，不能恢复其未记录的历史receipt前像。独立24项交付、7项新安装测试及9项补充恢复/负例通过；技术GO不等于Hermes签署、Registry消费或经济证据。对应代码提交`18311d289c48052eb7d2d26373817163e3d409b5`，原首次测试错误及限定复核原件保留。

北京时间03:01:25.940562（UTC19:01:25.940562），通过原排他锁、旧observer/receiver CAS及原配置部署；transaction `011a176cafbc55a7df54d414bcc5b71e91cd21155449e0085ba6cca23d3c9d49`已COMMITTED且读回hash匹配。observer `6bdd6f5d22b6c1d0720de7165fe8470c74a8bea6aa31daffbc99cee0cb9d5c19`与config `97ed2f6af2243a89fbde4cd208f256bea94342d1779859567a197c6635875c37`原字节不变；API、Hermes gateway、原daemon健康。安装源码 `17c0c87117fda353f0b86f18d912c9b2d40b84bba7b21f4d04f02ed9a366d8c2`，原安装脚本仍保留。

正常消费者仍挂原30分钟observer，原300秒最小间隔不改，无新scheduler。03:00自然调用的旧接收器失败已保留；更新后真实托管与回传须查本轮原生回证，不能把安装成功当暂存成功。需回退已COMMITTED更新时，使用原件backup中的旧接收器，经新安装器、当前新hash的CAS反向安装；不单独copy旧代码、不回滚live数据库、不删除published历史。新/2 PREPARED异常才使用`--recover-transaction`，并读回receipt/journal/hash与实际行为。

03:06实际暂存7成员并向GitHub写回receipt：delivery `5500d8d53587fa01282ec0491d2dbad7f66e928ba6a08c3c09fd30342b3c59b6`，feedback `91dd9b3dc5b395e171c6a3ef45e1684e4dd59a29`，请求b80234c、manifest39194e36。首次手动调用误用系统Python3.6.8，在stage/publish后第二次检查失败；原observer实际为uv Python3.11.15。03:11按正常间隔、同身份用原解释器恢复，COMPLETED/exit0、原receipt和feedback均不变。触发者为Mac授权恢复，非自然cron；当前状态仅STAGED_VERIFIED_NOT_ACCEPTED，不是代码接受、生产自动执行或经济结果。

Dot已实际确认原持久事件6abf6770960c8191b28b1205f1274efb与两小时兜底6abf6872ccc481918cb19a69c9d39586 enabled，并在UTC19:08按本轮Owner原文更新过时“Mac先积攒”限制，保留排期、触发和权限边界。PR8评论5958743784为原回证，原生webhook18380dc0实际被唤醒；没有增加第三总控或冒称Cloud恢复。其后续receipt核对及官方支持原事件继续由这两个消费者承担。

- Dot继续原支持事件与原生Cloud工具的状态变化接收；没有新恢复事实不重复UNKNOWN创建。恢复后使用正确quant-fabric目标任务、Shell、当前main/SOP、Cloud自身commit/push，读回后才宣称恢复。
- Hub现有托管消费者不改成任意远程执行器。任何后续工程行动需要原治理登记的明确purpose、task/commit/manifest身份与适用有限资源；托管ACK不得作治理signature。
- 工程观察工具可由Cloud在恢复后的隔离夹具中校验，再通过既有GitHub托管交付；不得由Mac代跑冒充Cloud新结果。
- R13/H65的66/65、R14/H66未签与Source24/request002原状态保留。本次canary不消耗经济槽，也不放行未资格运输。
- 知识覆盖按实际发布读回分列；此前受拒02不重试、不代写。03未形成后效经验不晋升。

完整本轮原件保存于Hub原r72-research-continuation-20261002/collaboration-flow-20261003目录及对应Mac同名目录；包含本次Owner原文、接收、模型、准入、Worker证据、重放和适用审阅。Google/Obsidian入口由发布回执关联，不把本文件存在写成三端同步完成。
