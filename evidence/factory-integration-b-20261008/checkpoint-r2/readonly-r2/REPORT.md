# Scoped Profile R2：安全点冻结交付

状态：**Builder返修及单个loss fixture已完成并冻结，待Carver独核；真实query仍HELD，未部署。**
Main已要求停止追加测试/remote调用。本次收尾只离线保全原件、RESULT、HANDOFF和manifest，不等待另一Agent、不另开资格轮。

## 已修范围

Carver R1实证C1/C2及旧原件保留。R2只改资格controller：
- stop、client kill、wait独立try/finally；异常逐项保留，stop timeout不能跳过kill/wait，kill失败也不能跳过wait。
- cgroup-only残留、未知mapping/PID/unit观察、cleanup异常/未wait、超时均FAIL_HELD，阻断下一case；不是事后offline检查替代runtime闸。
- 测得cgroup mount映射，而不只假定标准路径。未改installed observer/receipt/guard/Root/Cloud/Worker。

限定源码回归最终10 tests通过，原C1/C2反例也先按R1 AST复现。`REGRESSION_FROZEN.json`绑定最终controller SHA；前两次开发回归原件另存，非额外native资格轮。
mock回归是源码分支证据：本轮没有向Hub注入真实stop timeout/任意cgroup残留，不扩大为全部异常路径原生资格。

## 唯一 Native 执行

nonce `a84b6be1693b`，单unit `qf-scoped-r2-a84b6be1693b-controller-loss.service`。
原始回证时间 `2026-10-08T18:08:16.070137+00:00` / 北京时间 `2026-10-09T02:08:16.070137+08:00`。
本机含SSHwall **8.633098s**，native suite **6.339445s**，独立witness **6.120942s**，一次native attempt，无重试/扩suite，无R1八case重放。
原systemd239、固定native解释器、单元ledger process-local ReadOnlyPaths、原147-op child guard保留；未open活Canonical/SQL，没有模型、真实query或生产observer动作。

真实时序：main196441和异session后代196442确在同一实测cgroup且存活 -> 独立witness196439持有原生Unit.Ref（仅保留metadata） -> kill控制run_case的controller196438并wait得到 **-9** -> witness见unit仍 **active** -> 无显式stop介入，manager lifetime触发终止/清场 -> 采原生terminal属性 -> 释放Ref。
这不是R1 client_cancel：这次死的是controller，不是仅systemd-run客户端。witness为其兄弟进程、不同PGID，原controller finally不能在SIGKILL后代行收尾。

### 真实终态，非0或配置PASS

同一InvocationID：`947d2f2c37364c57babf83ebf16f31e7`。
`ActiveState=failed / SubState=failed / Result=timeout / MainPID=0 / ExecMainCode=2 / ExecMainStatus=15`。
service main真实终态是被信号终止（Linux CLD_KILLED，SIGTERM15），**不是正常退出0，也不是“exit code2”**。异session后代的完整waitstatus未捕获，不由manager配置猜成SIGKILL9。
原始terminal在collect前保留；Unit.Ref不改变RuntimeMax=5s/TimeoutStop=1s/KillMode，只防止终态metadata过早GC。witness返回0仅说明自身完成；独核结论未签。

## Cleanup 与 Session

witness用当时mountinfo测得`name=systemd`的mount30/device0:27/root inode1，精确unit cgroup.procs先含196441/196442，随后路径不存在、pids=[]、known=true。
controller196438、client196440、main196441、后代196442的proc stat均 **MISSING**；这次不是把zombie与missing混为一谈。Ref释放成功。
Suite已wait controller(-9)/witness(0)，两项cleanup errors=[]。witness前无显式unit stop；最后保全收尾stop为 **5 / Unit not loaded**，stderr原样保存，不改记stop成功0、不以notfound独证清场。
exec session **69168已最终读回exit0**（工具chunk `cd9c09`）；无本线程已知未释放exec session。所有本轮离线收尾命令同步退出，无新remote调用。这里只依据已有执行原件，不宣称当前主机全局进程审计。

## 限制与交接

R1失败/原件不改，WAL仍`SQLITE_IOERR_SHMMAP`；R2没有WAL/rollback/完整原receiver重测。只证明这次固定可信fixture的controller死亡及manager自动清场，不是完整OS sandbox、不覆盖SSH真正失联/整suite死亡/重启/恶意root逃逸。
无真实DB内容、canonical查询、CAS安装、观察器修改、Root治理写面、Cloud/Worker写面、模型、生产采用或Builder独验签署。
`HANDOFF.json`对齐Main既有Carver R2受影响独核；Carver当前WAITING、未给新资格。不由Builder重复派工/自签，Main一次交原独核者。真实query/部署继续HELD。
完整终态/cgroup/witness及实际非零结果见`EXECUTION.json`、`native-stdout.json`；`RESULT.json`只作可读投影；所有source/raw/failure/开发回归与CarverR1输入身份见`MANIFEST.json`。
