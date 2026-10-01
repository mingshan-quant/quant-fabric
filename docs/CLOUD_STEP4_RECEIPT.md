# 第四步 Cloud 工程回证（PARTIAL）

记录截至 2026-10-02 07:22 北京时间。本回证属于原
`CODEX-QUANT-ROOT-ASCENT-20260909 / g1g2-ascent-20260926`，没有创建另一个量化项目或生产任务。

## 执行身份与实际采用

- 仓库：`aba415319ming/quant-fabric`，配置选中私有仓库 ID `1400728485`，工作目录
  `/workspace/quant-fabric`，分支 `codex/cloud-engineering-step4`。
- 平台环境 ID：`ccarenv_b64_Y2NhcmVudl9kYjdlZGJiZWMxMTg4MTkxOGFkNDNkZGRmZjc5ZmFlMw`。
- 平台 thread/session ID：`01a0f9a7-6e9c-710b-88c7-798e709b207d`；实例 session ID：
  `ba6d1800f25d4750b10a91f8a8a006dc`。工程回证关联键 `cloud-step4-01a0f9a7`
  是本执行者的文件关联标识，不是伪造的平台任务 ID 或 Hub grant。
- Owner 说明环境已发布且本轮为 Cloud 工程新任务；实际命令在 Cloud `/workspace` 执行。
  当前可调用配置工具读的是 bound draft；没有运行时 publication-status 工具。
  这些环境/thread ID 与前序准备记录相同，不能从 ID 自行证明一次新机器恢复或独立新任务验生效。
- 模型请求 GPT-6.1 Sol / High / Standard 已接收。当前工具未提供实际模型路由、推理档位
  或速度元数据，未实际切换或宣称已生效；三项实际值记 `UNVERIFIED`。
- 采用 SOP-2.15 仓库同身份执行副本，SHA256
  `582ecc6d69852770baeb10d330ff627872e5837302527328d5b41cdf5b12094f`。
  本轮已完整读取正文；Drive 直读失败，不声称取得最新 Drive 正文。
  Owner 本轮允许 Cloud 工程，阶段性“本次不启用 Cloud”不再挡该范围；长期权限保持。
- `AGENTS.md`、`REBUILD`、`HANDOFF`、当前接口源码及冻结状态已读取。
  新 Drive 接棒 ID `1bAsVzYl91o6Z1GDOb1VDsmuPAlVpwwFG` 读取被代理拒绝；
  最新**实际可读**状态仍是仓库 2026-10-02 03:24 北京时间快照，不代证当前 Hub。

## 已完成的云端工程与持久保存

起点与远端 main 均为 `01de4660b52055b09d09fef0092e0bde714401f0`。
工程提交 `da0c91c8444853818b76681541fc4ae778ced977` 已 push 至上述 Cloud 分支。
成果为 `deploy/cloud/install.sh`、`deploy/cloud/check.py`、`tools/cloud_delivery.py`、
`tests/test_cloud_delivery.py`、`docs/CLOUD_ENGINEERING.md`。

- Python 3.11.16 隔离环境及可重复安装已实际运行；没有启动服务。
- 提交后干净工作区检查通过：44 + 11 + 12 = **67 项测试**，0 失败，0 跳过。
  源码完整性核对 5,061 文件与 5,813 别名，3 个新 Python 文件静态编译通过。
  原 `runtime/candidates/archive` 完整编译复用前序准备阶段的真实成功记录，不重称本轮全量测试。
- 五文件 packet 已由 committed Git 字节构建并本机核验，manifest SHA256：
  `fc8048c165ee0c7342cabc9500d872f89ac828012adf22f56f960b2e7f9941ff`。
- 已从 HTTPS 远端新建 single-branch/no-checkout clone，读回同 commit 的全部五文件，
  大小及 SHA256 与 packet manifest 一致。此为 **GitHub 源码往返**，不是 Hub 往返。
- 历史 manifest、支持索引、文档和标签原字节保留；不为了清理旧措辞使冻结来源失真。
- 补做扫描时，前序 `compileall` 的 5 个本执行者生成的 CPython311 缓存触发凭据标记规则，
  首次 scan exit 1 保留为失败。仅这 5 个生成缓存移到 clone 外隔离目录，未改源文件或
  waiver；移动清单见 `evidence/cloud-step4/generated-cache-quarantine.json`，最终 scan 单独留证。
- 本轮来源阅读视图、提交后检查、packet manifest、远端读回与配置 draft 已入
  `evidence/cloud-step4/`。该目录不是 Hub/Google 的替代账本。

代码与回证在同一个 Cloud 分支持久保存。回证后续提交的 ID 以远端 branch HEAD 为准；
这里固定引用经过执行验证的工程提交，避免自引用 commit/hash。

## Hub 分支：真实结果与具体缺口

自动提取的既有期望身份：`cloud-hub-01` / `i-j6c5p1lit9c8w4oq4wlr` /
`cn-hongkong` / `47.239.19.85`；历史 SSH 用户 root，本轮 Owner 证实 Mac 用 SSH443
且仅密钥认证。Cloud 无 Mac 文件访问，未搬运 Mac 凭据。

| 操作 | 实测结果 | 能证明与缺口 |
| --- | --- | --- |
| 默认 `ssh -G cloud-hub-01` | 系统 SSH include 文件 owner/permissions 检查失败 | 用任务明确配置可避开坏 include，不改变认证/主机校验；没有修改系统文件 |
| 严格主机校验、BatchMode、显式 IP:443 的 SSH 连接 | exit 255，`Connection refused` | 未到 SSH 身份认证；不能断言 Hub SSH 服务宕机，也不能以 Mac 成功代证 Cloud 路由 |
| `https://47.239.19.85:18443/health` | curl 56，代理 CONNECT 403，HTTP 000 | TLS/应用尚未响应，未证身份、CA 或 token 有效性 |
| Drive SOP 与新接棒直读 | curl 56，代理 CONNECT 403 | 代理拒绝与文件分享/OAuth 权限分开；停止重试，不换路线绕过 |
| GitHub API 仓库元数据 | `Forbidden` | Git HTTPS读写已另证；现有 GH_TOKEN 为 `[SET]`，不因此索要重复 token |

Cloud SSH config、known_hosts、常规 key 文件及可见 Hub 专用变量为 `[MISSING]`。
没有真实 Hub hostname/instance/region/IP 观察、当前任务占用、获准暂存路径或接收读回，
因此 **Hub 工程往返未完成**。没有生产写入、lease 认领、Hermes 重装、模型调用或交易。
Cloud 接受本轮集成工程责任，但不能声称已取得同一 Hub 目标的唯一在途锁。

最简凭据路线：Cloud 专用可撤销 Ed25519 公钥由 Hub 既有接入者登记，并提供受信主机
完整公钥；私钥只经安全原始注入/秘密文件挂载。准确变量名为
`QF_CLOUD_HUB_SSH_PRIVATE_KEY`（仅支持 raw-secret 时）或
`QF_CLOUD_HUB_SSH_KEY_FILE`（安全文件的非秘密路径）；详见工程入口的配套参数。
当前 draft secrets 仅支持 HTTPS 代理替换，不能提供 OpenSSH 原始私钥；未保存虚假的可用绑定。
还需 Cloud→Hub SSH443 路由实际可用。缺接入能力时，仅采用有权既有 HTTPS 工程接收合同，
不能把 Worker 接口当通用 staging 或给它投递 Cloud 假任务。

## 设置、PR、知识发布与原待办

已保存并读回 draft revision 2：`install_script`、更新后的 `start_skill` 和网络允许域
`api.github.com`、`drive.google.com`、`47.239.19.85`；保留 package_managers preset。
无新增 secret 值或账号权限。精确配置见 `evidence/cloud-step4/environment-config-draft.json`。
保存不执行脚本、不改变已观察的运行时路由、不等于重新发布；本轮没有执行平台发布。
设置经有权界面保存/采用后重验网络；为后续任务持久采用需由平台发布并在新任务验证。
网络允许域不会修复 SSH 原始 TCP 路由或自动取得 Hub 密钥。

PR 正文已准备于 `evidence/cloud-step4/pr-body.md`。GitHub API 受拒时不盲重试创建；
**尚无实际 PR**，不编造编号或链接。API 生效后创建同一分支→main PR，不自动 merge。

本轮 01 来源/回证材料已在 Git 持久托管，Google01 **待传/未读回**；新 Drive 接棒为
**代理拒绝/正文未取得**。原被拒 02/403 目标未写或重试；02 决定消费者未更新，03 未晋升。
Hub/工蜂本轮原件接收未证，Obsidian 本轮覆盖未证；旧 rev977 只保留为历史事实。

原 G1/G2 待办已由 Cloud 读入并保留：R13 正式独验及 Registry、运输 V2 Source24 资格/
加载器/生产 CAS、request002 接续和合格成本后经济证据。**Hub/独验/Worker 实际领取未证**，
不重置 65 次旧预算、不重跑已拒 request001，不把工程能力记为盈利。

## 下一接收者完成检查

Dots 或新 Cloud 任务可引用当前环境 ID、thread ID、原 Mission、远端分支、
`docs/CLOUD_ENGINEERING.md` 与本回证；这是入口引用，不是已实测 Dots 主动委派。

下一责任者先从远端取得该分支，核最新 HEAD 和工作区；复用提交绑定的 67 项回证。
Cloud 定向检查使用内存 compile，避免新 pyc；若确需完整 compileall，请用
`python -I -X pycache_prefix=/workspace/.work/独立缓存 -m compileall ...` 将新缓存放到 clone 外，
不扩大 publication waiver，也不把字节码入仓。源文件静态通过与缓存边界扫描是两项证据。
有实质配置状态改变后才重验对应网络/认证；先取得 Hub 身份、占用与获准暂存范围，
然后完成任务/commit/hash 绑定的排他暂存、接收及独立读回，将真实回执及时 commit/push。
API 可用后创建 PR；按实际获准 01 链上传新材料并同内容读回，02/03 与 Obsidian 分列。
没有这些证据仍报 PARTIAL，不能只凭本地 packet 或 Git 推送打勾为完成第四步。
