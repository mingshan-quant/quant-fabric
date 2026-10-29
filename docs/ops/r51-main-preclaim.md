# R51 原账认领前观测采集（候选）

发布路径是`tools/r51_root_preclaim.py`，逐字固定源码SHA为`3b18c2665b02ec87029159689e46256afde8bdbcf3c4379b75100ad648835658`；依赖同PR的`tools/r51_main_cas.py`（SHA `18b623991655905271aa0f6ff53cbc85a203352a557e015acd710b01f22a6e38`），不修改CAS或installer。本文说明实现与源码审查的适用范围；文档、源码发布和CI都不是部署、真实PRECLAIM或Main认领回执。运行采用以固定源、实际审查回证及现场读回为准，不能从本文推断动态状态。

本实现的校验范围包括代码中固化的原Main历史控制源、现场配置/目录、业务cron bridge及两项timer来源；这些输入与进程角色用于判断本次工程控制边界，不用历史timer零值代当前来源，也不代表所有业务依赖或原生运行已经验收。

入口仅Root手动执行：`/usr/libexec/platform-python3.6 -I -B <受审固定publisher.py> --check TASK`，随后需要发布时用`--publish TASK`。不加入qfmain dispatcher。独立安全open检查已审CAS的root所有权、非符号链接、目录无022、普通单链文件及全文hash，再编译精确CAS字节；没有assert安全检查，`-O`不能移除校验。程序本身也要求root/nofollow/安全权限、`-I -B`。不执行保全历史源码。

前置是installer完成并读回、231全文create-only恢复到唯一Hub活动原账。publisher复用同一事务mutex，要求账仍为原231全文SHA、无pending写入、原检查点明确旧Main再冻结。历史`triggerable_engineering_timers=0`不作为当前值；当前原Main cron/timer/控制入口单独核，业务行情/策略/持仓/风控/对账/诊断/Hermes调度不清零、不停止。

代码中固定的来源与判定范围：

- SOURCE_AUDIT、760/761固定源和231锚定历史759在intent/stop前拒绝、760旧handoff work缺席、761只读stop未发送。保管副本不是最新调用日志。它们的Oct27事件时间保留，不被新observed_at刷新。
- 当前AF6父脚本079d747e…证明只是校592/62双源后exec现役业务supervisor；DEFAULT_OFF driver938893…和MAIN_REVIEW88f6fd…及NEXT_STAGES四条目是静态候选，不是队列。新顶层条目或字节变化返回具体UNKNOWN，不能以缺文件直接填无在途。
- 完整root身份原证56ce5a…实际source_at为2026-10-29T03:06:42.326549Z；native/trigger原证c5ac5633…为03:12:15.754406Z。文件名0311不作时间证。批准身份不纳采集器3705501及已退出3705505。
- 发布时重新读取七业务unit的状态/MainPID/ControlPID，再取两次/proc样本。PF_KTHREAD单独计数；用户态读取失败明确UNKNOWN，不把旧115个内核线程叫race。已核OS、业务master、Hermes日志角色和Workbench按UID、PPID、birth、exe、完整argv SHA、完整cgroup校验，同PID换程序/argv也拒绝。未知root用户态不以风险名称为限，改名bash/python或原生worker-control均不能静默通过。普通OS/业务角色维持运行；新角色给具体PID供定点分类，不要求全机任务停止。两已审业务timer的新PID可按固定完整argv、真实exe、UID/PPID和精确unit cgroup识别；同cgroup其他Python不放行。旧合法闲置SSH连接退出不强制存在。
- 仅实际getpid观察者自身豁免，直接父必须是已核Workbench shell。现链3705031→3705030→3705007→974→1，另两已核闲置链可继续存在；先核shell birth/UID/argv/父链，再处理豁免。未知old_main.py中间祖先不豁免。动态preauth只许真实/usr/sbin/sshd、已核master直接子、相同cgroup和真实preauth/accepted叶状态，不能只凭comm/title。
- `systemctl`使用绝对/usr/bin/systemctl，stdin=/dev/null，固定PATH/LC_ALL/LANG/TZ，不继承调用者PATH。

工程outbox RECONCILED的范围是已审原Main同步SSH one-shot通道、对应固定控制材料及当前无未归属控制worker/请求。它不是业务SQLite、业务研究outbox或订单=0。旧业务UNKNOWN/UNVERIFIED和业务队列仍原样保留。

发布事务：获得同一非阻塞锁后，先把旧PRECLAIM原子移至nonce命名保全件并目录fsync，写IN_PROGRESS非ALLOW，再开始新采集。collector、账前像、pending检查、证明写入或stdout失败，均转UNKNOWN；先前300秒内ALLOW和旧req不能继续使用。三个观测先写、ALLOW最后写，固定目标最多三份观测与PRECLAIM；另有必要的撤销/中断保全件，不写ledger、服务、SQLite、封存七件或INDEX。

每个写入使用唯一`.preclaim-<nonce>-<name>.tmp`，root0600/O_EXCL/NOFOLLOW，file fsync→同目录replace→dir fsync。SIGKILL留下的0B/partial临时件只记录len/SHA，不按phase自动应用/删除；新nonce可重入。最多128个状态目录条目、32个自有保全件，超过即UNKNOWN，Root可将核清的历史保全件冷归档后再试，不手填phase。任何曾成功认领账均不回滚。

CLI在同一锁内完成有2秒上限的stdout输出；写出失败撤销本次ALLOW后释放锁，其他claim不能在传输期间进入。SIGKILL无法执行清理时，Root把输出视作未知：先status，未认领则重新publish先撤旧ALLOW，不能拿半份输出重试claim。

完整raw_inputs与其全文SHA随stdout输出；三份观测source_refs绑定精确该束。Root必须先在Mini完整保存这一束、核raw_inputs SHA及观察范围，才用同一输出内claim_request。即使stdout写成功但本机证据丢失，也作废重采；另一--check快照不能补旧SHA。输出中PUBLISHED仅表示四证明写入，不代表Main已经认领。真正认领先CAS status，未知上传/结果先查回执，不盲重试。

私有34项运行使用真实封存INDEX/231/checkpoint字节，动作及进程/触发观测为合成，不是纯合成原账，也不是真Hub零在途证明。私有源码对应34项曾在本机Python3.9.6普通/-O与隔离ARM64 Python3.6.15 UID65534/0普通/-O运行通过；这些原字节与回证不进入公开仓库，公开checkout不能复现该私有运行。

初始公开版本测试单独35项，逐名保留上述34行为案例并增加生产源码/CAS SHA和pins不变守卫，不与私有34相加。覆盖事务前像/锁、四目标/账不变、失败撤旧与新ALLOW、输出失败同锁撤销、临时件中断重入/上限/符号链接、raw SHA不冒充、改名root/同PID exec、observer/sshd身份、绝对命令、当前cron/timer以及正常业务继续的正反例。公开setUp自行生成小型带PUBLIC_SYNTHETIC标识的231、INDEX、检查点，只在独立加载的测试CAS模块替3个fixture SHA；不需要或读取任何custody原件、received/或私有文件。生产源码与实账/现场pins逐字不变。

该初始公开副本曾以PR105固定基线`5e044f8a8eb695481beca9d37b5cc0b10419fa11`加当时的候选验证：公开preclaim35项纳入完整R51每轮115项。本机Python3.9.6与无网络/无宿主挂载的ARM64 Python3.6.15（UID65534/0）均分别在`-I -B -S`和`-I -O -B -S`通过。此为本地回证，不声称目标Hub3.6.8实跑或本次远端CI通过；基线之后其他R51测试变化须在最终PR重跑并重报计数。

受控stdout保全操作形状（Root最后将STAGE/PUBLISHER/TASK三个常量替成已核最终固定值；不是新增CLI路径参数，也不交给qfmain）：

```python
# Root当前Workbench shell直接执行：/usr/libexec/platform-python3.6 -I -B -c '以下固定程序'
import os, stat
STAGE = '/root/Root最终固定stage'
PUBLISHER = '/usr/local/libexec/quant-fabric/r51/Root最终固定publisher.py'
TASK = 'r51-root实际固定任务id'
if os.geteuid() != 0: raise SystemExit('root only')
d = os.open(STAGE, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
s = os.fstat(d)
if s.st_uid != 0 or stat.S_IMODE(s.st_mode) != 0o700: raise SystemExit('unsafe stage')
f = os.open('publish-'+TASK+'.stdout.json', os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600, dir_fd=d)
s = os.fstat(f)
if s.st_uid != 0 or not stat.S_ISREG(s.st_mode) or s.st_nlink != 1 or stat.S_IMODE(s.st_mode) != 0o600: raise SystemExit('unsafe capture')
os.fsync(d)
os.dup2(f, 1)
os.close(f)
os.close(d)
os.execve('/usr/libexec/platform-python3.6', ['/usr/libexec/platform-python3.6','-I','-B',PUBLISHER,'--publish',TASK], {'PATH':'/usr/bin:/bin','LC_ALL':'C','LANG':'C','TZ':'UTC'})
```

此launcher用execve替换自身，publisher仍是已核Workbench shell直接子，不引入被自动豁免的中间python/管道进程。STAGE须Root事先核定存在/0700/root且祖先可信；stdout名称create-only，不覆盖旧输出、不接受客户端路径。进程结束后Root对该单链0600普通文件做有界读取（建议≤1MiB）并file/dir fsync，核退出码和JSON完整性，再经Workbench官方下载至Mini。Mini核精确raw_inputs全文SHA、四件SHA、request/task/nonce/231前像和300秒期限；不能把另采三份材料与旧PRECLAIM拼造。若程序失败、输出残缺/下载丢失或到期，先status，未认领则新publish先撤旧ALLOW重采；不复用旧输出、不用--check补同SHA。这一文件只是本次完整stdout证据保全，不是第五份权限来源、第二账或新入口。源码stdout行为和冻结CAS均不变。

公开复现直接在checkout运行：

```text
python3 -I -B -S -m unittest discover -s tests -p 'test_r51_*.py' -v
python3 -I -O -B -S -m unittest discover -s tests -p 'test_r51_*.py' -v
```

现有`.github/workflows/r51-access.yml`固定`ubuntu-24.04`与Python `3.11.15`，上述第一条命令自动discover新测试，无需改workflow。公开fixture把随机临时目录直接建在`$HOME`下；要求HOME可写、为本用户所有，CAS使用的祖先目录无022权限且不经符号链接。条件不符会报错，不skip；CI需满足同样前提。冻结审查包应先复制源/测试到可写checkout，不能在444/555包内运行并创建状态。无需复制任何custody原件。只有前述私有34运行才依赖三件真实封存原件，其输入和运行环境保持在受控位置，不是公开CI依赖。

Git映射只有源码、公开测试和本文，不含原账、大原证或模型review日志。测试的硬编码SHA是有意的发布pin守卫；合法修改生产源必须在对应审查/发布中同步核新的固定源及守卫，不能删弱守卫以通过测试。Publisher每个用例清理fixture补丁后另断言pins恢复，避免只在默认类顺序下提前检查。

路径预算上限为80，不是原先有80个修改。以PR基底`68c059f6326862d508ac7d678f02a425be2e12dc`为比较源，初始映射时的PR105基线已有11个物理修改路径，当时新增3个后为14；所有新增/现有改动仍过原字节、总量、秘密与文件类型检查，不新增豁免。后续PR头变化时须重新计算准确bytes/路径数。


此source是绑定2026-10-29原Main交接事实的短期受限入口。现场身份/配置变化须返回具体UNKNOWN再按原证核定，不能把这份固定source当自动更新长期通用监控。源码发布、独立审查、确定性CI不等于已部署/接班成功；现场--check/--publish、原子claim与后效回证仍由Main按原令串行推进。


## 原生 systemd239 取证修正

三个 Service 空数组通过固定 `/usr/bin/busctl` 对已核对象路径逐项读取；只有正确类型、零元素、退出0及空stderr才按空值比较。systemctl省略属性本身不能证明为空。保留真实typed stdout与哈希，非空、缺失、额外输出及超时均返回UNKNOWN。此访问与systemctl使用同类对象路径，不显式调用Manager方法。

当前固定清单补入已实读的69B `v7-schedule.conf`（SHA `0a74ba374f201932025196b62b4ea4d591a9824ec295285847d0f836186efc05`）及实际DropInPaths；历史补证沿原INDEX直达 `R46_HANDOFF_SOURCE_CUSTODY/SOURCE_AUDIT_SUPPLEMENT.json`，保持11177B/cb034…全文哈希。此修正不更改业务服务、进程身份白名单、锁或claim事务。先前UNKNOWN原证保留，新源仍须现场check/publish与Main原子读回。


## 精确 SSH privsep 父子进程观测

保留原Root进程样本和拒绝规则，仅对真实SSH master直接派生的Root `root [priv]` 与唯一真实UID74 `root [net]` 子进程核对完整身份、全部线程子进程和前后读取。分类证据附在每次sample classification，随完整raw_inputs哈希绑定；额外进程、已认证UID0子进程、身份变化及读取失败仍为UNKNOWN。原拒绝日志保留，未据标题或旧日志直接放行。

源码中的固定分类标识描述这一精确privsep形状；它能证明前后观测未见postauth子进程，不能单凭proc形状证明认证事务尚未完成，也不锁定未来状态。原有间隔0.2秒的两次完整检查继续执行。实际Main授权只由新鲜四证明与原账CAS事务形成。


## JSON 往返哈希与本次验证范围

本版在collector完成全部检查、追加prior_publication_artifacts后，且在生成四证明及raw_inputs SHA之前，严格执行一次JSON往返规范化。samples.rows的PID对象键成为JSON字符串，PID字段值仍为整数；完整stdout经JSON解码后重算的raw_inputs SHA与三份source_refs使用同一规范对象，不放宽任何hash比较或引入整数键兼容层。CAS、角色、锁、nonce、300秒TTL及失败撤ALLOW逻辑不变。

历史accc版首次publish虽退出0，完整75171B stdout的raw_inputs SHA经JSON往返不一致，严格读回拒绝，未认领；该stdout（SHA `5d44b88aa1572e62a354777a284abe46b04bd59c391dbb239db389eec821fa34`）和旧proof/失败原证保留。旧请求08:11:35Z到期，不修补、重签或复用。Main先查status，采用新源后只以fresh publish在原事务内撤旧ALLOW，另建r2 capture、使用新nonce并重新核完整读回。

此前149项/轮属于accc版本。本次151项/轮包括新增的CHECK/PUBLISH完整JSON wire往返与全部source_refs/proof hash绑定；相同两项用旧accc源码运行均出现预期hash断言失败，负控保留。本地六轮均exit0：Mac Python3.9.6及隔离ARM64 Python3.6.15 UID65534普通/-O共四轮150通过、1个既有Linux root专用实进程夹具跳过；Linux UID0普通/-O两轮151全通过。该既有root夹具仅在断网、只读、无宿主挂载容器中增加SETUID/SETGID/SYS_PTRACE，用于容器内自有UID74子进程，不代表原生SSH验收。

本次3b18源码的一行差额已获实际Opus5.5/high独立源码复审GO；本次GitHub CI与新源现场check/publish/claim仍须Main逐项取得实际回证。既有native与旧版本CI不能写成本版本通过。
