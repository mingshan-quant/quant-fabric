# R53 F70 一文件只读重验前滚候选

状态：**R7首次stage失败后的EOF修复候选，尚待本版本独审、真实GitHub CI及Hub采用**。R4/R6原NO_GO、R7后续GO/CI/固定交付和首次实际失败原件均保留；旧GO不证明本版EOF改动。本文件列出待审操作形状，不授权立即执行。READ407/408完整原件与本次Root新SHA匹配证据分列，不把推导或普通用户容器测试冒充Hub原生验收。新受控stage目录与旧R7目录分开；业务27件payload、release目标、PARENT及DELIVERY保持R7逐字相同，仅控制器、stage配置与当前构建回执改变；不宣称whole Git HEAD部署。

现役Root326/327的27源是25@592e+原执行intake14038@1dc2acf与retention33245@e6f1b；仅account_native_root采用现有184a的67278/b80fc02b。新release `/opt/quant-fabric/06_services/research-executor-v1/releases/r53-native-view-recheck-b80fc02b`，新parent脚本 `/opt/quant-fabric/10_scripts/r53_native_view_recheck_b80fc02b_parent.py`，全部create-only。旧592e/62c源码、manifest/custody、旧wrapper保持。

原错误不是新版view错传False。Root320四件mtime都早于parent出生；Root322旧函数对recheck_current两值均TypeError。旧b3f链full_scope(view)→guard→stream→summary→delta拒当前UNVERIFIED；184a只对精确当前record的view投影允许重验，native_slot/after_start不放宽。原风险/完整旧账/kernel守护继续，只有原serve在真正fresh PASS后才能自然写RUNNING；本工具不构造PASS或写状态。

## 离线交付

在可信Mini checkout使用已review的Python执行：

```
python -I -B tools/r53_native_view_recheck_build.py --build <已核candidate27绝对目录> <新的本地输出目录>
```

该builder仅逐27 SHA核源、生成确定性manifest/custody/parent wrapper与34成员交付，不导入业务模块，不触Root/网络。输出存在即拒绝；BUILD_RECEIPT另记每个成员bytes/SHA。候选原source目录应采用Main已有`B/working/r53-hub-recheck/candidate27`；不得从whole当前checkout拿同名文件替代两件旧执行源。Main随后沿现有认证Root入口create-only交付至固定 `/root/qf-r53-native-view-recheck-eof-b80fc02b`，目录0700、文件0600，逐完整交付SHA核同。旧R7目录、包和固定tag不覆盖。禁止tar路径逃逸、覆写未知旧文件、缺件执行或靠复制终端可读字段重建。controller.py整SHA由交付回证与Main核，不由不可信远端文件自报。

沿标准GNU tar交付时，先核本次固定包整SHA、35个普通文件0600/UID0/GID0、4个子目录0700/UID0/GID0，无链接、特殊文件、绝对或`..`路径，且归档不含stage根或`.`。只在新stage仍为原Root:root/0700非链接空目录时单次extract；使用`--keep-old-files --same-owner --same-permissions`，**不与`--no-overwrite-dir`并用**，不加覆盖或静默跳过参数。stage根仅是`--directory`目标，归档不替换其owner/mode；创建成员会正常改变目录mtime/ctime。任意非0可能已有部分成员，只读核清前不补抽、不清理、不循环重试。原R7首次GNU tar互斥参数错误rc2及全missing/空目录回证继续保留，不改写为成功。

Root CLI固定使用既有Freqtrade3.11环境，下面只列形状，**当前禁止执行**：

```
/opt/quant-fabric/06_services/freqtrade/venv/bin/python -I -B /root/qf-r53-native-view-recheck-eof-b80fc02b/controller.py --stage
/opt/quant-fabric/06_services/freqtrade/venv/bin/python -I -B /root/qf-r53-native-view-recheck-eof-b80fc02b/controller.py --inspect
/opt/quant-fabric/06_services/freqtrade/venv/bin/python -I -B /root/qf-r53-native-view-recheck-eof-b80fc02b/controller.py --adopt
```

`--stage`仅验证完整前像、安装新固定源/parent并读回，不发服务动作。只有`STAGED_NO_SERVICE_ACTION`才准单次`--adopt`。CLI无任意path/unit/force/retry/cmd参数；仅Root，非阻塞锁、可信父目录、nofollow/fstat、单硬链源码，所有原SourceManifest27件再核同。固定SPEC整SHA与DELIVERY整SHA都嵌入controller；任意stage manifest、wrapper或source不同字节拒绝。

## 动作前像与串行边界

先沿原IMDS路径禁proxy、禁redirect、3s socket timeout/每响应≤256B核`i-j6c5p1lit9c8w4oq4wlr / cn-hongkong / 47.239.19.85 / cloud-hub-01`，三个请求共用SIGALRM真实9s总期限，依据Root341，不拿账SHA当主机证明。初次stage只读核Main原232账442485/e8f72470…；不claim/更新/倒账。随后adopt、动作后及显式rollback复用已安装固定CAS25400/18b62399…的`respond`固定`engineering ledger-status r51-mini-main-20261029`，不调用CLI/audit/restore/persist，不创建transaction lock。在原锁内核最新原账、唯一原claim33dcf78d…499、完整mac-mini/qfmain writer与无pending，并把已见最高revision及完整bytes/SHA写进本工具STATE以拒绝倒退；同revision换内容仍拒绝。CAS源码先经nofollow、Root属主0600、单硬链及完整SHA读回；不是仅按revision≥232放行。合法同Main修订可在stage之后和rollback之前记入原账，无需冻结S33记账。原native config3523/3aa60d59…、preflight8dff5aec…、execution release_root62c、F70 record3279/f865…、原incident5316/efdf…及activation固定；其目标是7ef而非F70，仍走None/isolated分支，不改optin。

这一合法账验证沿R51现有Root独占原账、原锁、原claim及无pending的信任边界；不声称存在额外签名的逐revision业务字段变更链。READ405的已认证Root终端原屏在00:40UTC显示工程目录uid0/0700、ledger与transaction lock uid0/0600/单硬链、固定CAS uid0/0600/25400B及18b整SHA核同；这是原屏观察转录，不冒已取得完整原JSON字节。动作前仍须程序重新核验，不能仅凭该转录采用。

parent前像3210301/birth173030584，稳定时三cgroups各只该PID。parent额外成员必须直接PPid、自身birth不变且不早于parent、各组≤32；仅固定`/usr/bin/systemctl`、`/usr/sbin/iptables`或`/usr/sbin/ip6tables`，以及fork后exec前完整cmdline逐字等parent或退出中cmdline为空者，可进入同一个有界瞬态等待。这些成员均不作为稳定状态通过，只读等到三组严格只剩parent才通过。已有parent及post-start复核最多等4s；单次start整体仍限12s且首见PIDbirth不变，不再发start。其他命令、错误PPid、超员、过早或换birth、持续成员仍拒绝。bot3209920/birth173023173、三个controller成员都3209920/3209927/3209928仍精确相等，专属unit独立active/running。原parent unit1456/c49e…需逐字同，所有来源由Root330/328固定。任何前像不同停止本次候选，不刷新为猜测的新值继续。

READ407的parent show原文300B、typed bind原文558B、mountinfo原文6877B，与READ408的parent extra原文825B、typed tmpfs原文8B及mountinfo/stat构成旧前像格式与内核证据。READ408在2026-10-30T05:05:09.005947至05:05:09.027852 UTC期间核到同一PID3210301/birth173030584；parent挂载namespace `mnt:[4026532359]` 与采集器 `mnt:[4026531840]` 不同且前后稳定。旧 `/root` 是该namespace中的tmpfs mask，mount和superblock两层均为rw；两条原bind的per-mount为ro。`shared:407/408/409` 是传播信息，namespace不同不等于MS_PRIVATE。READ408的TemporaryFileSystem真原值是 `a(ss) 0`，ProtectHome的静态mask不在显式数组中。此前“旧/root只读”的假设不成立，不能继续沿用。原始文件及来源索引见 `tests/fixtures/r53_systemd239_read407/` 与本轮READ408夹具；仓库内16件raw夹具仅追加`.txt`扩展以满足既有文件类型规则，原始字节不变；ORIGIN的`raw_files`仍保原Hub文件名，新增`fixture_files`旁映射，原CUSTODY及采集path/time/hash均不改。本机完整采集包、CUSTODY及时间更正在Main固定原件目录保留。Root采集器Python3.6.8不是parent解释器版本证据，不能据此替换既有Freqtrade3.11运行环境。

旧rw mask只在内部 `old_preimage` 检查窗口接受：先核原来源、旧release及完整原unit文件1456B/c49e…，再核唯一原PID3210301/birth173030584；窗口内及结束时仍核unit、PIDbirth、独立namespace和原挂载。任何原unit或source漂移都不能打开例外；窗口退出即清除，无CLI绕过参数。该例外只承认已固定的旧进程事实，不适用于新PID或撤回时重启的旧代码。

`--adopt`先持久STOP_PENDING再只发一次parent stop；确认旧birth消失、unit not-found/PID0且三cgroups全可见空或全已移除，部分可见不放行。保bot同PIDbirth/cgroup。然后持久START_PENDING，只发一次同名`qf-native-supervisor.service`的新parent。不是stop/restart bot；不会删原start-attempt/重签preflight。新parent保128MiB内存及无swap、CPU25%、Tasks32、Root UID/NNP、ProtectHome=tmpfs、UMask0077、LimitCORE0和原两条只读bind，另加唯一 `TemporaryFileSystem=/root:ro`。不加mode选项，也不采用 `ReadOnlyPaths=/root`：v239同路径排序去重可能用READONLY替代TMPFS，丢失mask而暴露宿主真实/root。官方[排序去重](https://github.com/systemd/systemd/blob/v239/src/core/namespace.c#L372-L430)及[两轮挂载/只读处理](https://github.com/systemd/systemd/blob/v239/src/core/namespace.c#L1244-L1285)支持本次最小强化的源码推导，供应商主机实际加载结果仍须单独验证。

所有新启动，包括撤回旧代码的新PID，都必须经固定typed getter核得唯一 `a(ss) 1 "/root" "ro"`，并在同PID/birth、unit和namespace前后夹取中核 `/proc/PID/mountinfo`：/root仍为tmpfs mask，mount和superblock options均ro；原两bind目标及其子挂载均per-mount ro，不要求其底层ext4 superblock为ro。属性或内核任一项不符即停止后续写入，不能只凭SPEC静态hash、unit文本或进程存活放行。新wrapper启动先核旧两条custody链和新27完整字节，再exec新PYTHONPATH。native config/release_root/worker程序/风控/账全部不改。

READ407在实际systemd 239（239-82.0.4.5.al8.5）上读到 `BindReadOnlyPaths=[unprintable]`；READ408的TemporaryFileSystem同样不可由show显示。R6的重复key机制描述按官方upstream239不成立，但其原解析合同阻断成立，手写单行空格夹具也不能代替真实字节。新代码保留全部标量重复key拒绝；两个结构属性分别只用固定 `/usr/bin/busctl --system get-property` 读取固定PARENT总线对象、Service接口及属性，不暴露任意unit/path/method参数。Bind返回须是两条完整 `a(ssbt)`，source和destination精确对冻结spec、ignore_enoent=false、flags=MS_REC16384；重复、多余、非递归、可忽略缺失、转义或额外尾部数据均拒绝。TemporaryFileSystem严格只收原前像空数组或新启动唯一/root/ro，调用处按前述窗口选择，不接受缺项、多项、错路径或附加选项。官方[v239 getter](https://github.com/systemd/systemd/blob/v239/src/core/dbus-execute.c#L507-L578)给出两种结构合同；新PID的单项输出仍是待实际加载验证的要求。每次getter继续经原 `bounded` 六秒总期限、输出上限、干净环境和非空stderr拒绝；不依赖v239不覆盖get-property的CLI timeout选项。D-Bus配置值不能代替实际namespace和mountinfo核验。

最后仅回`ADOPTED_NOT_HEALTH_ASSERTED`。Main另以既有Root原只读收源核fresh gate reason/reconciliation/snapshot、原bot同birth和订单/资金保护，不能把parent活着、RUNNING字样或旧R5本地50测试当现场PASS。旧会话/进程/原件不删。正式24h/业务裁决另依原门，不能由这次代码修复提前宣告。

## 中断、未知与代码撤回

STOP/START/ROLLBACK_*_PENDING在任何fork之前落盘。命令timeout、断管、KeyboardInterrupt或进程被SIGKILL/OOM都不代表没执行；只查`--inspect`和原固定状态，不重发stop/start、不编辑phase/清flag、不自动回滚、不自动恢复健康。`inspect`单独报告`STATE.next.json`是否残留，不清理、不重放。真实本机SIGKILL夹具证明留下START_PENDING且CLI逻辑拒绝第二次adopt；没有真实Root进程树排空承诺。

父进程stop确认最多20秒，不代表systemd已等满自身停止期限；READ408的825B原文已实测 `TimeoutStopUSec=1min 30s`，动作前仍须读取实际unit。旧parent若停止较慢，或以非0退出留下loaded/failed而不能被GC成not-found，本工具会保留`UNKNOWN_INSPECT_ONLY`：可能旧parent已停而新parent未启，gate随后过期并阻新开，独立bot继续管理存量。这不是恢复成功，也没有本工具内的自动reset-failed、延长等待后重发或第二次start入口。Main须先只读取实际unit/PIDbirth/cgroup和迟到动作，再为确有必要的额外处置固定单独受审方案，不能手改phase或用代码撤回入口解锁。

stage在安装后的第二次完整前像复核若遇SQLite busy或其他瞬态失败，也会留下`UNKNOWN_INSPECT_ONLY`，此时新release可能已经存在。本工具不会删除安装物、清理`STATE.next`、重做stage或自动采用。先只读核STATE和每件已安装字节；任何继续动作须另固定并受审。`/proc/PID/mountinfo`仍限64KiB；READ407/408的实际parent原件均为6877B，没有扩大cap的依据。systemd-run非空stderr仍判UNKNOWN，不能因警告文字或猜测而忽略；本轮只读采集没有替新start取得stderr或证明启动成功。

代码撤回仅在本次回证为`ADOPTED_NOT_HEALTH_ASSERTED`且新parent PIDbirth、原bot、config、原Source和Main账仍核同时，由Main明确单次调用已审`--rollback-code`。它串行停这一个新parent，起原已保全wrapper/原26+旧account源，保同caps/bind并继续要求唯一TemporaryFileSystem=/root:ro及新PID内核双ro；旧代码不获得旧进程rw例外。终态`ROLLED_BACK_CODE_ONLY_NOT_STATE`。不撤原资金账、订单、去重、outbox、receipt、时间或采样，不把旧b3f已知fail-closed当健康恢复。未知/非终态不能用此入口撤回；要先独立核对迟到动作和实际parent，再受审处置，不提供手改回执解锁。

## 真实验证范围

R7首次实际stage在`old_preimage`、`STAGE_PENDING`之前以`parent_home_mount_CHANGED`退出；完整stderr1178B、后续inspect完整stdout1143B保留，inspect为receipt null、无STATE.next、retry false，原parent/bot及UNVERIFIED未改。Root新读取的完整mountinfo为6877B，SHA与READ407/408相同；标准`dd bs=65537 count=1`实际只取3940B，SHA等于历史原件前3940字节，漏掉offset6103处唯一/root行。这里复用的是与fresh远端SHA完全匹配的历史字节，不冒重新下载原件。该现场反例确认单次`os.read`的短读不代表EOF，未形成任何旧R7可重复stage授权。

本版`proc_raw`在同一个NOFOLLOW/NONBLOCK描述符上累积到正请求返回空字节的明确EOF；默认65536B、stat4096B、scalar256B的原帽不变，额外一字节即拒绝，错误、EAGAIN或超时不返回partial，不重开、不seek、不忙等，任何退出均关闭fd。新增固定1秒monotonic循环预算，EOF返回前亦核期限；它不冒可抢占kernel syscall的硬超时，原IMDS/getter/服务等待整体期限不变。所有原PID、unit、namespace、挂载双层ro/rw、两条bind及子挂载、cgroup与env安全谓词不改。

独立12项新回归覆盖6877原件的3940+2937+EOF、细碎短读、精确cap与cap+1、空EOF、描述符和NOFOLLOW、错误/中断/期限，以及额外cgroup PID、env尾和rw子挂载不得漏看。普通与`-O`显式进CI，新模块路径单独触发。最终候选必须以相同源码重新执行原81项及新12项Mac/Linux N/O、确定性builder和必要合同/预算检查，原始日志绑定本次Git对象；本说明不将前一source-only运行或旧R7结果转成新版本通过。Mac的实际Linux case须保skip口径，Linux普通uid无网络/无host mount容器真实执行另记，均不代Hub Root验收。下面R5/R6回证数字均为完整保留的历史范围。

旧R5的50项合同/可信路径/错误pin/CAS/顺序/中断/cgroup三布局/IMDS反例普通及`-O`原日志继续保留。Mac有一项真实/proc子进程测试明确skip；当时全新Linux3.11普通uid隔离容器实跑全部50项，含真实direct-PPid/argv0子进程，容器无网络、无host mount且cap-drop ALL。慢header反例只连一次性loopback HTTP，不连生产IMDS。旧PASS不冒本私有新源通过；本次新增fork/exit瞬态及年龄边界原失败与修复后日志另存，未重跑实际Linux容器或生产Root。固定CAS真实文件、原ledger/lock在普通临时目录合成夹具实跑，合法233采用及234撤回、未知writer/claim、倒退/bool revision、锁忙、空或非法pending都覆盖。CI逐字比对已提交的PARENT/manifest/custody文本、metadata、controller和build-receipt完整34成员。旧Linux两次完整确定性build逐字同并等于旧Macreceipt，26件原源及184a的candidate27不变。本轮重新固定修改后的controller/SPEC与完整34件交付，normal及`-O`日志、精确source绑定和BUILD_RECEIPT须共同进入最终交接；旧R5 receipt不能代替该绑定。新增READ407/408真实原件测试与明确标识的合成负例共同覆盖typed getter、旧前像窗口及新启动/撤回严格mask；本轮完整normal及`-O`各81项：80通过、1项真实Linux/proc测试在Mac明确skip；两份原始stdout/stderr与精确私有测试对象40e1ed7d见相邻冻结回证，不沿用旧50项数。

实例HTTP、Root服务、Root数据库、签名及原生采用均未执行；真实SIGKILL只杀本地夹具子进程。独立实际混合27的原11 guard+旧3链测试另由Main已有sidecar提供，不冒Kernel/财务验收。本版本GitHub CI与Root原生均待Main取原证；固定test及直接依赖路径触发过滤，无部署权限、无定时。本轮私有修复基于实际managedtree对象e3a79170588ee24374209d69f776450f0b9a4ef3，最终审查对象须由Main重新固定，不能沿用旧1927或R4/R6 subject。后续共享workflow合入仍须保全双方检查。
