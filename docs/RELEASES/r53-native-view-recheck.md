# R53 F70 一文件只读重验前滚候选

状态：**R5修复候选，未重新独审、未部署、未获得本版本真实GitHub CI或Hub原生验收**。R4对6400cf的原NO_GO及原反例保留；本文件是Main的具体操作卡候选，不构成允许绕过审查或执行任何服务动作。固定来源和完整hash在相邻spec/build-receipt；不宣称whole Git HEAD部署。

现役Root326/327的27源是25@592e+原执行intake14038@1dc2acf与retention33245@e6f1b；仅account_native_root采用现有184a的67278/b80fc02b。新release `/opt/quant-fabric/06_services/research-executor-v1/releases/r53-native-view-recheck-b80fc02b`，新parent脚本 `/opt/quant-fabric/10_scripts/r53_native_view_recheck_b80fc02b_parent.py`，全部create-only。旧592e/62c源码、manifest/custody、旧wrapper保持。

原错误不是新版view错传False。Root320四件mtime都早于parent出生；Root322旧函数对recheck_current两值均TypeError。旧b3f链full_scope(view)→guard→stream→summary→delta拒当前UNVERIFIED；184a只对精确当前record的view投影允许重验，native_slot/after_start不放宽。原风险/完整旧账/kernel守护继续，只有原serve在真正fresh PASS后才能自然写RUNNING；本工具不构造PASS或写状态。

## 离线交付

在可信Mini checkout使用已review的Python执行：

```
python -I -B tools/r53_native_view_recheck_build.py --build <已核candidate27绝对目录> <新的本地输出目录>
```

该builder仅逐27 SHA核源、生成确定性manifest/custody/parent wrapper与34成员交付，不导入业务模块，不触Root/网络。输出存在即拒绝；BUILD_RECEIPT另记每个成员bytes/SHA。候选原source目录应采用Main已有`B/working/r53-hub-recheck/candidate27`；不得从whole当前checkout拿同名文件替代两件旧执行源。Main随后沿现有认证Root入口逐个create-only上传至固定 `/root/qf-r53-native-view-recheck-b80fc02b`，目录0700、文件0600，逐完整交付SHA核同。禁止tar路径逃逸、覆写未知旧文件、缺件执行或靠复制终端可读字段重建。controller.py整SHA由交付回证与Main核，不由不可信远端文件自报。

Root CLI固定使用既有Freqtrade3.11环境，下面只列形状，**当前禁止执行**：

```
/opt/quant-fabric/06_services/freqtrade/venv/bin/python -I -B /root/qf-r53-native-view-recheck-b80fc02b/controller.py --stage
/opt/quant-fabric/06_services/freqtrade/venv/bin/python -I -B /root/qf-r53-native-view-recheck-b80fc02b/controller.py --inspect
/opt/quant-fabric/06_services/freqtrade/venv/bin/python -I -B /root/qf-r53-native-view-recheck-b80fc02b/controller.py --adopt
```

`--stage`仅验证完整前像、安装新固定源/parent并读回，不发服务动作。只有`STAGED_NO_SERVICE_ACTION`才准单次`--adopt`。CLI无任意path/unit/force/retry/cmd参数；仅Root，非阻塞锁、可信父目录、nofollow/fstat、单硬链源码，所有原SourceManifest27件再核同。固定SPEC整SHA与DELIVERY整SHA都嵌入controller；任意stage manifest、wrapper或source不同字节拒绝。

## 动作前像与串行边界

先沿原IMDS路径禁proxy、禁redirect、3s socket timeout/每响应≤256B核`i-j6c5p1lit9c8w4oq4wlr / cn-hongkong / 47.239.19.85 / cloud-hub-01`，三个请求共用SIGALRM真实9s总期限，依据Root341，不拿账SHA当主机证明。初次stage只读核Main原232账442485/e8f72470…；不claim/更新/倒账。随后adopt、动作后及显式rollback复用已安装固定CAS25400/18b62399…的`respond`固定`engineering ledger-status r51-mini-main-20261029`，不调用CLI/audit/restore/persist，不创建transaction lock。在原锁内核最新原账、唯一原claim33dcf78d…499、完整mac-mini/qfmain writer与无pending，并把已见最高revision及完整bytes/SHA写进本工具STATE以拒绝倒退；同revision换内容仍拒绝。CAS源码先经nofollow、Root属主0600、单硬链及完整SHA读回；不是仅按revision≥232放行。合法同Main修订可在stage之后和rollback之前记入原账，无需冻结S33记账。原native config3523/3aa60d59…、preflight8dff5aec…、execution release_root62c、F70 record3279/f865…、原incident5316/efdf…及activation固定；其目标是7ef而非F70，仍走None/isolated分支，不改optin。

这一合法账验证沿R51现有Root独占原账、原锁、原claim及无pending的信任边界；不声称存在额外签名的逐revision业务字段变更链。READ405的已认证Root终端原屏在00:40UTC显示工程目录uid0/0700、ledger与transaction lock uid0/0600/单硬链、固定CAS uid0/0600/25400B及18b整SHA核同；这是原屏观察转录，不冒已取得完整原JSON字节。动作前仍须程序重新核验，不能仅凭该转录采用。

parent前像3210301/birth173030584，稳定时三cgroups各只该PID。parent的额外成员只容直接PPid且argv0为固定`/usr/bin/systemctl`、`/usr/sbin/iptables`或`/usr/sbin/ip6tables`、自身birth不变、各组≤32的瞬时子进程；只读等到三组严格只剩parent才通过。已有parent及post-start复核最多等4s；单次start整体仍限12s且首见PIDbirth不变，不再发start。未知命令、错误PPid、超员、换birth或持续成员拒绝。bot3209920/birth173023173、三个controller成员都3209920/3209927/3209928仍精确相等，专属unit独立active/running。原parent unit1456/c49e…需逐字同，所有来源由Root330/328固定。任何前像不同停止本次候选，不刷新为猜测的新值继续。

`--adopt`先持久STOP_PENDING再只发一次parent stop；确认旧birth消失、unit not-found/PID0且三cgroups全可见空或全已移除，部分可见不放行。保bot同PIDbirth/cgroup。然后持久START_PENDING，只发一次同名`qf-native-supervisor.service`的新parent。不是stop/restart bot；不会删原start-attempt/重签preflight。新parent保128MiB内存及无swap、CPU25%、Tasks32、Root UID/NNP、ProtectHome=tmpfs和原两条只读bind。实际kernel caps与新parent cmd/env/PIDbirth回读；另回读unit的ProtectHome、两BindReadOnlyPaths、UMask0077和LimitCORE0，并核`/proc/PID/mountinfo`中/root为只读tmpfs、两bind及其子挂载为ro。新wrapper启动先核旧两条custody链和新27完整字节，再exec新PYTHONPATH。native config/release_root/worker程序/风控/账全部不改。

最后仅回`ADOPTED_NOT_HEALTH_ASSERTED`。Main另以既有Root原只读收源核fresh gate reason/reconciliation/snapshot、原bot同birth和订单/资金保护，不能把parent活着、RUNNING字样或本地29测试当现场PASS。旧会话/进程/原件不删。正式24h/业务裁决另依原门，不能由这次代码修复提前宣告。

## 中断、未知与代码撤回

STOP/START/ROLLBACK_*_PENDING在任何fork之前落盘。命令timeout、断管、KeyboardInterrupt或进程被SIGKILL/OOM都不代表没执行；只查`--inspect`和原固定状态，不重发stop/start、不编辑phase/清flag、不自动回滚、不自动恢复健康。`inspect`单独报告`STATE.next.json`是否残留，不清理、不重放。真实本机SIGKILL夹具证明留下START_PENDING且CLI逻辑拒绝第二次adopt；没有真实Root进程树排空承诺。

代码撤回仅在本次回证为`ADOPTED_NOT_HEALTH_ASSERTED`且新parent PIDbirth、原bot、config、原Source和Main账仍核同时，由Main明确单次调用已审`--rollback-code`。它串行停这一个新parent，起原已保全wrapper/原26+旧account源，保同caps/bind；终态`ROLLED_BACK_CODE_ONLY_NOT_STATE`。不撤原资金账、订单、去重、outbox、receipt、时间或采样，不把旧b3f已知fail-closed当健康恢复。未知/非终态不能用此入口撤回；要先独立核对迟到动作和实际parent，再受审处置，不提供手改回执解锁。

## 真实验证范围

本版本50项合同/可信路径/错误pin/CAS/顺序/中断/cgroup三布局/IMDS反例，普通及`-O`分别取原日志。Mac有一项真实/proc子进程测试明确skip；全新Linux3.11普通uid隔离容器实跑全部50项，含真实direct-PPid/argv0子进程，容器无网络、无host mount且cap-drop ALL。慢header反例只连一次性loopback HTTP，不连生产IMDS。原6400失败反例、修补过程失败及本版本新日志分存，旧PASS不冒新源。固定CAS真实文件、原ledger/lock在普通临时目录合成夹具实跑，合法233采用及234撤回、未知writer/claim、倒退/bool revision、锁忙、空或非法pending都覆盖。CI逐字比对已提交的PARENT/manifest/custody文本、metadata、controller和build-receipt完整34成员。Linux两次完整确定性build逐字同并等于新Macreceipt，26件原源及184a的candidate27不变。

实例HTTP、Root服务、Root数据库、签名及原生采用均未执行；真实SIGKILL只杀本地夹具子进程。独立实际混合27的原11 guard+旧3链测试另由Main已有sidecar提供，不冒Kernel/财务验收。本版本GitHub CI与Root原生均待Main取原证；固定test及直接依赖路径触发过滤，无部署权限、无定时。Main已重新核远端main仍为1927a677；本候选先绑定该实际基点独立复审，不等待Mini分片。后续共享workflow合入仍须保全双方检查。R4 subject不能复用。
