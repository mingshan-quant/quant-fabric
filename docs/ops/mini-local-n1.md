# Mini local-only N1 的启动与撤回

本候选让现有单父 Loop 在同一个 ARM64 容器/PID 域持续研究；producer 为 research-01，显示名为研究工蜂一号。签包、上传、N>1、24 小时窗均未启用。旧历史只有经原签名验证的 Hub 3363 结果；总 trial 与失败基数为 UNKNOWN_NOT_RESET，不得用于声称 DSR/PBO 有效。旧 semantic 命中持久 RETEST、引用原 receipt/首次时间，不执行 FT；未命中仍 UNKNOWN、0 个可计首次发现。lookahead/recursive 同冻结输入的原件门保持有效。

本页的命令供 Main 审后执行。本次只提交源码/蓝图与有界恢复核验，没有安装 LaunchAgent 或采用 resident 服务。

## 已核约束与进入条件

Mac mini UID 501；autoLoginUser=macmini；FileVault Off；pmset autorestart=0；用户 LaunchAgents 可写，未发现现存项目/Colima/Docker 自启项。现有 quant-fabric VM 是 aarch64、14 CPU、41973616640B。仅复用此 VM，不创建新 VM、不改挂载或全局权限。用户登录后的自启链可准备；真实冷启动和断电回电仍 UNKNOWN，autorestart=0 不能冒称断电自恢复。

正式采用前必须具备：Main 固定提交与高审回执、精确 43 文件 source manifest、新 schema2 node.json、来源已核的最新完整状态种子与 NODE_INPUT_MANIFEST、只读公开数据和 mini_data_manifest。当前已验水位是 60 个 COMPLETE、240 段实际 FT 原件及 60 份本地未签名 outbox，不得退回较旧水位重新领取已完成任务，也不得为旧说明制造 RESERVED44。新增源码不重写旧 immutable input version bbced2ca…。主目录、密钥、Docker.sock 和整个工程均不得挂入容器。Root 的 Hub 容量和 server C3 不构成本地 N1 的启动依赖；上传仍单独等待它们。

较早的 ARM 静态恢复核验保留 43 个 COMPLETE、172 段实际 FT 原件、1247 项原文件与 RESERVED44，无新增 FT，没有调用 Loop.iteration。此后原 Loop 已执行第44项，再自然续完16项，累计60/240、第三计划自然耗尽；独立完整备份在该静止水位还原2017文件、24333385B。上述均为原时间戳证据，不能充当 resident 启动或冷启动验收；资格与首次发现仍为0。

## 固定提交构建和输入装配

Main 冻结本候选后用 tools/build_mini_runtime.py，从该完整 40 位 commit 构建到全新 release 目录。构建器只用 git show 固定字节，不用工作区。将最新已验60水位完整备份中的非 source 输入、账、60结果、240段原件和本地 outbox 复制到 release；先核归档、完整清单与逐文件原 SHA，并核静止回证及无并发写者。43个构建源码必须与最终已实跑的43文件表逐件相等；新构建 manifest 的 source_commit 及整 manifest SHA 随新 Git 提交更新，不能把它们冒充旧回证的整 manifest SHA。不得复制旧 source 覆盖新构建，不得重生成计划、改 COMPLETE/预留状态或旧结果，不得把新 source hash 写回旧 immutable input 的来源。为全部非 source 文件单列 NODE_INPUT_MANIFEST，historical_dedup=UNKNOWN。差额、未清在途或无法证明一致性时停在 UNKNOWN，不回退旧快照盲重算。保留完整旧 capsule/public key 和 input 原件；此步骤只落盘、不运行 Loop。

node.json 取 schema_version=2、node_id=research01-native、platform=darwin、producer_id=research-01、display_name=研究工蜂一号、root=新 release 绝对路径、data_dir=专用公开数据绝对路径；runtime 固定 kind=colima-arm64、docker_context=colima-quant-fabric、cpus=14、memory_bytes=34359738368、concurrency=1、total_threads=4。image 必须为：

```text
freqtradeorg/freqtrade@sha256:ffa963a33bae681258e22da0679b72ffd0639ab4c23163f34e6d0a9fe7fdd6de
```

source_commit 和 source_manifest_sha256 由本次构建真实读回。python 指向经核的本机解释器。先只运行 adapter 默认计划，不加 --execute；其精确 runtime/data inventory 校验必须通过。采用资源限制：factory 4 CPU/32GiB/PID256，总线程4，VM保持14CPU40GiB；原磁盘 guard 保留 max(5GiB,5%) 空闲。本地 outbox 上限4096项/128MiB，包含将写入 raw 大小；达到后 WAIT_CAPACITY、保 RESULT_READY、30s重检。该128MiB是本地引用队列上限，不是整个 FT 原件目录的磁盘配额。

## 公开 GET 缓存与启动蓝图

公共缓存只开放 Binance 四条 fapi GET path，禁账户/key/订单/POST/CONNECT；使用现有 host.lima.internal:1082 出站代理，无宿主监听。研究容器只有 Docker internal 网络，缓存容器连接该 internal 网和 bridge。缓存代码卷只读，仅含 public_market_proxy_v1.py 和 PUBLIC_PROXY_PLAN.json；另有一个持久状态卷。首次新卷必须保留同 plan 的旧 ledger/metadata 原件及已计新增字节，不清零2GB账。

先将固定镜像的 `docker --context colima-quant-fabric image inspect <上列digest>` 原输出保存为 image-inspect.json。下列 draft 只生成文件/精确 argv，**不会执行 Docker 或 launchctl**；路径由 Main 固定为本次 release/node，不能用 HOME 或整个工程作为 data/source。

```sh
"$QF_PYTHON" "$QF_REPO/tools/mini_launchagent.py" --draft \
  --node-config "$QF_NODE" --image-inspect "$QF_IMAGE_INSPECT" \
  --public-state "$QF_VERIFIED_PUBLIC_STATE" \
  --python "$QF_PYTHON" --colima /Users/macmini/.local/bin/colima \
  --docker /Users/macmini/.local/bin/docker --bundle "$QF_DRAFT"
"$QF_PYTHON" "$QF_REPO/tools/mini_launchagent.py" --prepare \
  --plan "$QF_DRAFT/plan.json" --bundle "$QF_BUNDLE"
```

QF_VERIFIED_PUBLIC_STATE 只能是已核 ledger.json + exchangeInfo.json 两个公开原件的专属目录。draft 校验 plan_id、metadata SHA、计费上限与旧 charged_new_bytes，生成 proxy_contract.json、只读代码/计划、public-state 原件副本、PROVISION_COMMANDS.json。Main 对精确 argv 清单逐条执行前先确认固定 network/container/两个 volume 均不存在；已有对象或未知结果必须先核状态，不盲重放 volume create/cp。先执行 finite seed、读取 PUBLIC_CACHE_SEED_VERIFIED，再创建停止的缓存并连接 internal 网；清单不启动缓存或研究。

首次采用和每次启动，mini_launchagent 校验真实 image ID、完整 Cmd/ENV、两 exact 卷/读写、网络/caps/NNP/CPU/内存/PID/restart，无额外端口/设备；network-none 的只读有限 helper 核卷内两文件 bytes/SHA。之后才启动缓存和同名 factory。标签仅作附属绑定，不能作主机身份。初次部署对象的实际 namespace/内容读回尚未取得，不能以合成反例替代。

## 用户 LaunchAgent 操作

准备输出仅为可审文件。审查通过且缓存真实原件 gate 通过后：

```sh
"$QF_PYTHON" "$QF_REPO/tools/mini_launchagent.py" --install --bundle "$QF_BUNDLE"
/bin/launchctl print gui/501/com.quant-fabric.research01
/Users/macmini/.local/bin/docker --context colima-quant-fabric inspect qf-mini-research01-native
```

每次 --run 先检查既有 Colima profile marker，再启动该 profile，核缓存，调用原 adapter 的 --execute --resume-existing --public-egress-network qf-mini-public-research01-native。factory 的 Docker restart policy=no，由 LaunchAgent 管生命周期；缓存为 on-failure:3。没有第二个研究调度器。[Docker 的启动策略说明](https://docs.docker.com/engine/containers/start-containers-automatically/)也要求避免让 Docker 和宿主管理器同时竞争同一容器的重启。

暂停新研究应先通过既有 S.atomic 写 state/research_control.json（schema1、pause_new=true、pause_upload=true），读取原 Loop 已观察 pause_new；当前子进程允许完成。随后 --pause 只停自动启动包装器，不 kill factory/FT，不代表业务已停。具体写入命令为：

```sh
/Users/macmini/.local/bin/docker --context colima-quant-fabric exec \
  --user 1000:1000 qf-mini-research01-native python -I -B -c \
  "import sys,pathlib;sys.path.insert(0,'/qf/runtime/producer');import supply_core as S;S.atomic(pathlib.Path('/qf/runtime/state/research_control.json'),{'schema_version':1,'pause_new':True,'pause_upload':True})"
"$QF_PYTHON" "$QF_REPO/tools/mini_launchagent.py" --pause --bundle "$QF_BUNDLE"
```

恢复时以同一命令把 pause_new 改 false（pause_upload 仍 true），再执行 --resume。撤回用 --withdraw；只移除本工具拥有的用户 plist、保留容器/卷/账/原件/bundle，业务暂停仍须先按上条执行。

```sh
"$QF_PYTHON" "$QF_REPO/tools/mini_launchagent.py" --resume --bundle "$QF_BUNDLE"
"$QF_PYTHON" "$QF_REPO/tools/mini_launchagent.py" --withdraw --bundle "$QF_BUNDLE"
```

install/resume 返回请求已发出，必须读回 launchctl、Docker State、source 和业务 continuation/job 进度，确认原60结果/240段及本地 outbox 保留、没有重新领取已完成任务，方能写“当前运行”。后续真实重启需另读回 boot 时间/用户域/VM/factory/PID birth/原60与新后继；没有这些原证时保冷启动 UNKNOWN。

## 尚未接通的外部链

Host 的受限 package/result/summary IO 和签名接口尚未采用，研究容器无私钥；新阶段结果保持 LOCAL_UNSIGNED_RESEARCH_RESULT，不冒 PACKAGED，也不反复 pack_error。跨 producer 旧回执兼容 R7 已合入候选客户端，但仅在有限本地 policy 授权且上传/feedback/closedjobs 真使用时生效，local-only N1 不需开启；未带入 executor/server C3。反馈游标全量补课、Hub容量/7日余量、N2/N4、重连演练、24小时窗和正式切换仍独立待验。
