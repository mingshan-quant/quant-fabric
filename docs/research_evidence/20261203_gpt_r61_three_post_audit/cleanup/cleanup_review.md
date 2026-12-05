# 独立清理审查：对照Claude后的处置

基线：`bf49c2d0289faf9b133043571f0c9f0e344c8a52`。本席先冻结 `cleanup_independent.md`（初始SHA256 `899f97153b891d8ee95f9efb78e2e09250a04502c12d4601f0810195d20dd992`），再读取两条Claude评论。独立稿不倒改；其中表格的“23:42原Worker/cgroup退出”是笔误，Main原帖时间为 **22:42 JST**；最新复跑命令见本目录README，旧稿无参数命令已被CLI包装替代。

## 对Claude清理建议的裁决

Claude [7381709022](https://github.com/aba415319ming/quant-fabric/issues/949#issuecomment-7381709022) 没有提出清理规则；清理建议出现在后读GPT的 [7381725347](https://github.com/aba415319ming/quant-fabric/issues/949#issuecomment-7381725347) 第1.2项：旧包49a1aa26的目录与记录，在三条反馈经Mini持久处置并ACK前不得清理。

**接受其保护未落地反馈原件的目的；把笼统目录/记录门槛改成消费者清单。**

- 旧pending、旧run输入/绑定、尚未完整保全的真实交易DB与费用/订单原证：在实际恢复承接或Hub完整source入库未核到前保留。Main尚未给本席三条event/source、Mini处置/ACK原件，当前现场状态为缺证。
- 旧包额外ZIP/冗余拷贝：如果实际消费者均已迁出、必要原证与上一可运行恢复件保留并读回，按S28可先退，不由未ACK统一阻断，更不等待全部历史结清。
- 真实交易账、失败分母、必要原证与唯一上一恢复件：即便三条都已ACK也不能作为垃圾删除；S28保留义务独立存在。
- Mini冻结研究包、replay rule、prepared/config/data：`REPLAY_PENDING` 可先完成持久处置和ACK，随后仍要读原源码与输入。删除还要核回放/诊断/后继子任务的真实文件消费者，不能把ACK当充分条件。
- Hub feedback event/source/ACK各表：冻结实现本身无删除路径，现自动TEST包周转也不拿STOPPED/ROUND_CLOSED当清理许可。没有原件支持“此清理器现在正在提前删这只LIVE包”。

这一修正同时避免过早删除和无关清理无期限等待；没有增加新审批层。

## 已实测的新证据

可复跑脚本在实际SQLite锁与原轮换入口下复现：`PENDING_RETRY` → 原run `STOPPED` / transition `SELECTED` → 后继投递不消费旧pending；显式旧record重试才将旧事件数0变3。比上轮纯状态模型更接近实现，但只覆盖DRYRUN与隔离外部边界，未跑真实LIVE引擎，也不证明今晚发生了失败。

产物：`repro_pending_rotation.py`、`repro_pending_rotation_results.json`、`README.md`。脚本接受 `--repo-root` / `--output`，运行前核六个冻结源文件字节。结果中的修复 `persisted=0, duplicates=3` 来自先重放pending、再返回当前重复快照；直接SQL事件总数已从0变3。

## Main下一步最小原件

按49a1aa26完整包摘要和原run，列出三条 `(run_id,trade_id,event_id,transport sequence)`；逐条绑定Hub source摘要/字节、Mini page/reception/decision、签名ACK原请求与回执。另读旧pending/error是否存在、实际加载投递源码版本、Mini replay/child是否仍依赖旧包。不要用global ACK cursor单独替代每条事件的处置绑定。

现场执行由唯一Main承担，Mini沿原常驻消费者处理，非施工者按实际版本读回。已由Main原帖证过的平仓/旧Worker停止/新写者起跑可复用，不重做真实退出。无关已无消费者的副本按原S28继续退旧。

## 最小修复方向与暂不自改原因

本席未改 Main 已认领的 Hub 执行域，交付反例和最小改法供原施工者接续。应修的是**退休旧观察者时的durable交接**，不是等待Mini ACK：

1. 最终publish失败后，在原transition中保存可续办状态，并明确谁于下一自然槽/重启继续原record的pending；必须保原输入/账库。
2. 或在退休前确认最终原快照已进入Hub持久source/events。采用此路必须同时处理“旧worker已停但publish失败”的恢复，避免STOP_INTENT永不再考虑、旧程序盲目重启或反复停启。
3. 在同一失败夹具上验：落库失败→恢复后精确3条/无重复、原账不倒退、旧worker不额外开仓、当前新写者不受影响；随后才由非施工者核生产所需LIVE差额和采用后效。

单行 `need(result.state == PERSISTED)` 只能把静默失败变异常，不解决已经停止的旧Worker和原transition续办，不能当完成补丁。

## 仍未知

三条现场event/source和Mini处置/ACK；49a1aa26完整哈希及原run/trade identity；两机实际加载的反馈和清理源码；是否有原账未刊出的退休pending恢复程序；具体拟删清单及上一可运行恢复件定位。以上都不从云端源码或评论静默推断。
