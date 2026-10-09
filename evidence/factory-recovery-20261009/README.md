# 2026-10-09 11:30 工程实际采用与恢复

本原件属于原Mission/PR9工程分支，不是main合并、Hermes业务签署、Registry整批接受或经济晋级。

## 已发生

- Worker159自然于11:16:41运行，PID14140、generation `f692f92935224062ad74f34632de9f50`；包 `56ad629ffdfa1211df4c2cdef5e17e8de13a08032eed9b811b824e2180f89d80`，源码 `8b2fca9d1f7abdd269c748ebde48bd7ef16c5ecdd3b473015e2b87d66715c932`。
- 006唯一登记6622、领取6624、回传6626，同claim `e405c581ed864c77b96af1cf513295b2`。113.364704秒登记耗时不是Worker计算耗时。外层failed/内层PREFLIGHT_HELD；原生catalog路径确已捕获，唯一不符是85字符文件名中的 `~` 被项目规则拒绝。完整目录、长度、规范拼写及无穿越检查通过；后续catalog签名信任和维护查询未运行。005原路径仍未知，不能追溯改写。
- Hermes新候选0.21.6/818c13b未切入生产。Main指定snapshot+cutover合计600秒，191秒用于snapshot，余下阶段在shadow提升前被期限中止；原子进程已回收。实际恢复原事务用102.5957秒，完整CAS通过，没有拿历史快照覆盖后来业务写入。
- 原0.21.5/f97608f于11:25:21恢复启动，PID264235/NRestarts0，独立只读观察核源码、解释器、QQ连接、C1七对象和API/daemon。11:29:23原guard五项PASS；11:30:08精确恢复两cron并移除本次keeper。旧gateway停机约36分24秒，直到cron恢复约41分钟，不表述为无影响或升级成功。
- C1双代消费者7项已经采用；P1原捕获器把正常atime变化当漂移，S1只排除atime，其余内容、权限、inode及纳秒mtime/ctime检查保持，经适用独核后用于恢复。

## 尚未完成

- 006的真实路径反例交原Cloud实现者；接受文件名不能代替held-handle、ACL、离线Microsoft/file/member信任和cleanup检查。未派发007，不重装或重放003—006。
- 成本新入口375acf7已有限定源码独核和Hub暂存，但实际producer/controller调用及持久消费仍由原Cloud同任务接续，未作正式Freqtrade切换。Windows研究2026.8、D盘2026.9候选；Hub限定2026.9消费者保持。
- Owner批准CNY1.60/1会话/最多8物理请求/并发1/无自动重试，到10月10日08:00。真实费用硬界未满足：保守最大请求成本2.162688大于1.60，后者不是实账。2.17方案未批准；本批Provider调用0、治理session0、新grant0、新经济结果0。不能花超批准额度或把旧提案额度当经济执行额度。
- 原Cloud `01a0fea2-92db-7268-a6ac-326d6661102f` 保持源码写面；Main负责现场集成，Dots原两任务负责持久接续，Hermes保留原治理职责。只有实际领取/消费才登记接棒。

## 原件与恢复边界

`SOURCE_INDEX.json`列66项485501B同内容源。工程脚本是固定现场定义及取证，不是任意环境可以直接重跑的安装包；R4原事务已RESTORED，不能重用它做新cutover。后续升级必须处理实际I/O预算和恢复窗口，再按受影响范围资格化。

完整Hub恢复集只在本批 `hermes-upgrade-candidate/production-transaction-R2` 及既有 `final` 保存；live数据库、冷快照、日志正文、秘密和原大包未入Git。原R4 journal SHA256 `e15d6dbd00fff67a55d04b9cd36e8deb51a44ccb5e432f2022ef64d0266f97d3`；窗口/守卫/恢复与独立意见详见本目录索引。不能删除现役staged目录或覆盖新运行后的数据。

Google01/Obsidian/Dots本增量读回由原发布责任链另留实际凭据，本Git保存不代表三端同步。已受拒02目标保持停止。SOP2.19固定权威及身份保持，没有因升级失败机械加新版本。
