# 0.22.1 Cutover / Forward-Restore Candidate

状态：可执行候选，作者未部署、未调用生产入口；只交 Main 与当前独核者。
本文件不是生产验收，也不替代 Main 的现场资格。运行文件以 `RUNTIME_PINS.json` 和 `DELIVERY_FREEZE.json` 为准；早期 `FREEZE.json` 保留为前像，不作当前入口。

## 固定对象

- OLD：当前正式 0.22.0 `e06df9c2eae6901f4c88f464e0ae6e753c0428b8`，PM key `27c9158dc9ed6c2a`。
- NEW：已构建 0.22.1 `297552a9d646119871391d202509822cd86330df`，PM key `63c8dcc7e7cc9b8e`，facts SHA `ac049c4d9c997f33560e7aed9776e79b12110262dcac86342094ba3b07f33a42`。
- 唯一服务 `hermes-gateway-cloud-hub.service`；原 HOME `/opt/quant-fabric/09_configs/hermes`；原 source pointer `/opt/quant-fabric/06_services/hermes/hermes-agent`。
- 原 wrapper SHA `9996862d0e9098318ba988aa9bc1f7c988af13217f66fc8fb5b044b4c7cb87e3`。只使用原 wrapper 的 source pointer / PM launcher，不改 unit、环境、Root SDK 或日报代码。
- 原 writer transaction lock + OLD/NEW `.install.lock` 非阻塞加锁；运行身份另核 HOME/host 两个 singleton 的原 inode 和内核持有人。CAS 是这些协作锁下的前像替换，不宣称对任意 root 写者提供内核 CAS。

## Main 的分阶段入口

独核后由 Main create-only 暂存三个运行文件 `control_support.py`、`cgroup_v1.py`、`SOURCE_PINS.json` 及当前 `RUNTIME_PINS.json`，核同内容与实际资源。作者没有暂存此控制入口到 Hub。下面是分阶段定义，不能整段盲跑。

```sh
PY=/opt/quant-fabric/06_services/python/cpython-3.11.15-sqlite-3.53.1-hermes-v0205/bin/python3.11
D=/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r10-r2-business-continuation-20261010/continuation-20261015/mandate-1qsr-actual-continuation-r1/hermes0221-upgrade-r1/cutover-definition-r1
TX=h221-main-unique-id
install -d -m 700 "$D/runs/$TX"
"$PY" -I -S -B "$D/control_support.py" observe
```

TX 必须由 Main 选未用的 `[a-z0-9-]{1,64}`；目录已存在不代表可重试原 phase。每一 phase 都先写唯一 intent、后写 result，任何不明结果先对账，不自动重做。

1. `hold --transaction "$TX" --main-execute`：绑定当前 OLD PID/start/exe/cwd、原 HOME 双 singleton 与 pointer；create-only 原 `.drain_request.json`，禁止接管已有 hold。
2. `bind-pm --transaction "$TX" --main-execute`：只新增原 HOME 的 NEW PM link，保留旧 PM 与 Cloud 日报的物理 SDK。
3. Main 从原进程生产者确认 chat / cron / managed / API / deferred / tool 等实际在途。状态 aggregate=0、active_work=null、时间戳或一个 ack 都不是该证明。确认后：`supervised-stop-old --transaction "$TX" --main-execute --main-actual-drained`。程序核 5s 新鲜 drain、同一 owned marker、同一 PID 代际及原 supervisor 策略，写 planned-stop 后立即提交原 unit 的非阻塞 stop；提交不等于退出。
4. Main 观察正常停止；`forward --transaction "$TX" --main-execute --main-actual-drained` 再核精确 unit inactive/success、cgroup 无成员/子组、旧 PID 代际退休、HOME/host singleton 无持有人、原 PM 与 pointer 前像，才 CAS 到固定 NEW。没有 DB 操作。
5. `start-new --transaction "$TX" --main-execute`：只准固定 NEW pointer/PM，在原 unit 非阻塞 start。intent 明记“提交后可能已有 runtime DB 写入”；即使启动返回失败，也不推定没有写入。没有自动 release 或旧版回退。
6. Main 对新实际进程/解释器/source/PM、原 HOME/双 singleton、scope/SDK/resource 消费者和必要原业务做相称独核。然后 `release-hold --transaction "$TX" --main-execute --main-native-and-current-state-accepted`。只删精确自有 marker，仍核 native draining/0/5s；不能删其他 ESTOP/hold。这里的接受由 Main 外部证据承担，CLI flag 不是机器验收。

每次 CLI 全程 20s；systemctl 子命令 4s、流各 8KiB、输出总上限 16KiB。长停止由原 systemd 继续，操作者用独立只读观察对账。失败退出 2，保留 controls 和原件；不 forcekill Gateway、不改 restart 策略。

## Forward-Restore 定义

这是**保留 NEW DB/WAL 写入、重新验证并显式再启动同一固定 0.22.1**，不是“已验证恢复为已知健康态”的承诺。代码没有 `restore` CLI，生产 phase 的唯一 pointer CAS 目标是 NEW。

- 初次 `start-new` 失败且原 owned hold 仍在：同一 TX 先由 Main 判明原 job 终态；`forward-restore --transaction "$TX" --main-execute --main-forward-recovery-authorized`。只有 NEW pointer 精确前像、PM link、有效 owned hold、MainPID=0、允许的 failed/inactive 状态及 cgroup/singleton 全空才通过。它不改 pointer、不打开/回卷 DB，只落恢复决定原件。
- 然后一次显式 `start-new-after-forward-restore --transaction "$TX" --main-execute`；用不同 intent/result 保留首个失败。仍需 Main 新 native 证据后才 release。确定性同错不盲重启，转交 NEW 版本内的局部修复；需要不同修复候选时重新冻结其身份并独核，不改本候选。
- 若切换已经 release，后来需要恢复：新 TX 用 `hold-new` 绑定当前 NEW。运行中仍需新 native 在途证明并 `supervised-stop-new`；已 failed/inactive 时 `hold-new` 也必须先证 cgroup/singleton 全空。随后同上 `forward-restore` 和显式再启动。
- 有未知活进程、未退出 scope、外来 singleton、过期 marker、漂移 pointer/PM 或不明提交时只保留现场，不自动继续。若任何 phase 留 intent 无 result，先检查真实对象及 job，不能靠补写成功回执或删除 intent 重跑。
- 不做任何旧 source-only downgrade；新 runtime ledger 下旧版可读消息不代表能承担完整会话生命周期。也不要求旁线新复制大 DB、恢复旧快照或再次执行 FTS 修复。当前 FTS 恢复原件只保留引用，其旧前像不被重放。

## 本轮资格边界

控制候选仅做本地真实文件/锁/CAS/FIFO/小子进程与显式模拟 native 源的测试；真实 Linux systemd、旧 PID 退休、cgroup、原进程 native drain 与新 Gateway 启动尚未执行。没有伪造 independent GO。现场切换仍由 Main 持有，新 reviewer 只需审本 delta 与已成隔离候选，不需重新制造研究 grant、迁移全部老会话或验收 Cloud 日报源码。

资源仍按现场新鲜余量至少 25% 和既有磁盘余量规则；不修改服务内存/CPU、采购或共享预算。没有 Root SDK 升级、冻结或绑定约束加入本候选。
