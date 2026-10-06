# Cloud 工程接续入口

项目 `aba415319ming/quant-fabric`，私有仓库 ID `1400728485`。原 Mission 为
`CODEX-QUANT-ROOT-ASCENT-20260909 / g1g2-ascent-20260926`。

## 当前原任务入口（2026-10-06）

继续原 `TASK-Source24-loader-validation`，活动分支为 `codex/source24-loader-offline-20261003`；任务 ID、已交付代码提交与真实来源见 [CURRENT_CONTINUATION.md](../CURRENT_CONTINUATION.md)。本任务已采用 [SOP-2.18 固定执行副本](https://github.com/aba415319ming/quant-fabric/blob/568d155258f7a7fd1961c68dd07926b9d5186cea/docs/sop/OPERATING_PROFILE_SOP-2.18.md)，不宣称全部代理读入或生产接受。Environment 窗口只用于配置，建议名 `ENV-quant-fabric-cloud-template`，Published 是模板保存；历史完成窗口标记 Archive。本次未改平台名称或创建任务。

## 历史：2026-10-02 第四步入口

下文保留当时 SOP2.15、分支、前置与未证状态，不代当前 task 的领取结果，也不是每个限定后继都须重跑的安装/测试清单。现阶段原生 PR GraphQL Forbidden 保持，不重试、不绕路；Mac 保持唯一现场集成责任。

2026-10-02 Owner 第四步授权允许已发布 Cloud 环境开展隔离工程、远端源码交付和获准 Hub
暂存往返。基线文档中的“本次不启用 Cloud”描述已结束的导入阶段；金融、生产、独验、预算、
具体任务停止及受拒目标边界继续适用。先读 `AGENTS.md`、`docs/REBUILD.md`、
`docs/HANDOFF.md` 和最新实际可读接棒，不把服务连通当部署或签署。

SOP 唯一来源 ID：`1Fy42Fv9ZV-ptE9ZeXpSzkrQYRk3Asu-m`，合法执行副本为
`docs/SOP-2.15.md`。本轮接棒来源 ID：`1bAsVzYl91o6Z1GDOb1VDsmuPAlVpwwFG`。
直读失败时记录失败和采用副本的 hash/时点；不声称读到了该新接棒的正文。
冻结时点 `docs/STATUS_20261002_0324_BJT.md` 仅供历史接续，不能代证 Hub 当前状态。

## 本机复建与检查

使用现有 `/workspace/quant-fabric` checkout；任务已隔离，不自动创建 worktree。
Mac 与 Cloud 用独立工作区及分支；本轮分支为 `codex/cloud-engineering-step4`。
保留 Mac 既有入口，不覆盖他人在途工作。

```sh
cd /workspace/quant-fabric
bash deploy/cloud/install.sh
/workspace/.work/stdlib-venv/bin/python -I -B deploy/cloud/check.py \
  --task YOUR_TASK_ID --output /workspace/.work/YOUR_TASK_ID-check.json
```

安装只保留 Python 3.11.16 与 clone 外 venv，不改系统解释器；uv 保留下载校验和 TLS 验证。
脚本幂等复用有效环境。所选 44 + 11 项基线测试和交付工具测试均为明确模块，
不发现全仓库业务测试、不导入交易/QQ/模型入口。检查报告包含命令退出码、实际测试数、
提交、脏工作区状态及新 Python 文件 hash；测试失败、超时或零测试均不能报通过。
API/Hermes/Freqtrade 全环境另行兼容性核验，现有离线能力不证明其依赖完整。

新改动只增加 Cloud 工程文件；原 manifest、支持索引、基线文档与标签保留原字节。
因此原 `baseline_guard.py verify` 仍可复用，不追溯改写冻结来源。

## 提交与小型交付包

有意义的修改及时 commit 和 push；PR 用于评审，不自动合并。
`tools/cloud_delivery.py` 从指定 Git commit 的固定五个非秘密工程文件打包，
不包含活数据库、行情、密钥、日志或安装环境，也不复制整个 checkout。

```sh
/workspace/.work/stdlib-venv/bin/python -I -B tools/cloud_delivery.py pack \
  --repo /workspace/quant-fabric --commit FULL_COMMIT --task YOUR_TASK_ID \
  --out /workspace/.work/YOUR_TASK_ID-packet
/workspace/.work/stdlib-venv/bin/python -I -B tools/cloud_delivery.py verify \
  --packet /workspace/.work/YOUR_TASK_ID-packet --commit FULL_COMMIT \
  --task YOUR_TASK_ID --manifest-sha256 MANIFEST_SHA256_FROM_TRUSTED_RECEIPT
```

包固定绑定仓库 ID、任务、完整 commit/tree、文件大小与 SHA256。核验时期望的
manifest hash 必须来自独立可信的发送回证，不能只信包内自报值。
接收端使用从核验过的 Git 提交取得的工具；不先执行未知包内代码来建立其自身信任。
拒绝路径穿越、符号链接、额外文件、内容变更和任务/提交错配；输出目录必须全新且位于
clone 外 `.work`，不覆盖旧成果。校验成功只标 `VERIFIED_LOCAL_BYTES`，不是 Hub 回执或独验。

## Hub 往返的必要前置与验收

复用既有通信，不另造总控、端口或常驻协调器。仓库所记录的 Hub 期望身份是
`cloud-hub-01`、`i-j6c5p1lit9c8w4oq4wlr`、`cn-hongkong`、`47.239.19.85`；
这些是待比对的既有值，不是本轮连通证明。

1. SSH443 必须实际承载 SSH、可达、具 Cloud 获准身份及已核主机公钥；保留严格主机密钥校验。
   不把 HTTPS egress proxy 当任意 TCP/SSH 隧道，不迁移 Mac 私钥或索取聊天秘密。
2. 若 SSH 不适用，仅采用已有合法 HTTPS 接口及其受信 CA、最小权限认证与真实交付合同。
   现有 `runtime/api/main.py` 的 `/health` 不提供完整机器身份；Worker claim/result/evidence
   是现有工蜂合同，不能冒用 local-01 或向其生产任务账本提交 Cloud 测试。
3. 先读最新 Hub 接棒及既有任务占用/基线入口；生产目标只有一个在途集成者。
   未核当前占用不能认领或修改生产。单独 Git 分支不等于取得 Hub 锁。
4. 确认实际允许的暂存目录后，以新任务目录排他写入小包；读取真实 hostname/instance/region/IP、
   状态和当前占用，再按任务/commit/manifest hash 核接收及内容读回。若身份、基线或占用冲突，
   停止相应写面。暂存成功不重装 Hermes、不启交易、不等于投产。
5. 持久记录协议、目的地、身份观察时点、收到的路径/hash、独立读回、失败与解除条件；
   无 Hub 回证保持 `BLOCKED`，不能由本机包核验自动升级。

当前环境配置 draft 与正在运行的实例分别核。网络 allowlist 或秘密绑定保存到 draft
不表示运行时已改变或环境已重新发布。设置保存后只针对发生了实质状态变化的操作重验；
需要复用到后续任务时由平台发布并在新任务验生效，不虚构发布动作。

### Cloud 专用 SSH 凭据的准确配置要求

优先使用由 Hub 接入责任方登记公钥的独立、可撤销 Cloud Ed25519 身份，限定本 Mission
读证/工程暂存权限；不复用或搬运 Mac 私钥。本轮无可达登记入口，未生成或登记新身份。
不要为准备密钥而在普通 VM 快照中长期留下一份未受控私钥。

若平台提供**原始秘密注入**，私钥变量名为 `QF_CLOUD_HUB_SSH_PRIVATE_KEY`，仅在
Environment Secrets 的受保护值输入中设置。若使用平台的**秘密文件挂载**，非秘密路径
变量为 `QF_CLOUD_HUB_SSH_KEY_FILE`，指向只对执行身份可读的 Cloud 专用密钥文件。
配套非秘密参数为 `QF_CLOUD_HUB_SSH_HOST=47.239.19.85`、
`QF_CLOUD_HUB_SSH_PORT=443`、`QF_CLOUD_HUB_SSH_USER`（历史为 root，实际新身份待核）、
`QF_CLOUD_HUB_SSH_KNOWN_HOSTS_FILE`（受信主机公钥文件的路径）。
只给指纹不能自动生成 known_hosts；必须沿既有可信入口获得完整公钥后核其指纹。

当前可调用的 draft secrets 合同是 **HTTPS proxy 替换**，不是 SSH 原始私钥注入。
`allowed_domains=[]` 只记录一个不生效的需求；它不会自动提供可供 OpenSSH 使用的私钥。
不能把代理 placeholder 写成私钥文件，也不能把私钥作为 HTTPS Authorization 发送。
因此本轮不保存一个假称可用的 SSH secret 绑定；只保存以上准确名称及所需平台能力。
公钥登记、可信主机公钥、受保护原始秘密/文件注入和 SSH443 路由四项都实际具备后，
才能使用该 SSH 分支。若平台不提供这些能力，需由既有接入责任方提供支持 HTTPS 的工程
接收合同，而非本执行者擅自新开服务或冒用 Worker token。

## 知识、原待办与 Dots

GitHub 是源码与工程回证入口，不充当 Hub canonical 任务队列。实质输入与执行者回证沿
既有 01 链发布，02 决定通过实际获准消费者更新，足够验证才晋升 03；独立受拒的 02/403
对象维持原拒绝，不换路径绕过。普通待传、缺账户权限、代理拒绝和缺最新来源分开记录。
Hub/工蜂机器原件、Google 内容读回、Obsidian 镜像覆盖分别报告，不以 commit 代证全部同步。

R13 正式独验/Registry、运输 V2 Source24 资格/加载器/生产 CAS、request002 接续以及真实
成本后经济证据仍须最新 Hub 接棒和合法资源决定。Cloud 可接收工程诊断责任；
不伪造 Hub 已登记/独验已接收，不重置已耗 65 次预算或重复付费执行 request001。

Dots 可引用此分支、完成回证及环境/任务 ID。此入口仅为下一步准备，主动委派与实际领取
必须随后独立实测，不能预写接通。
