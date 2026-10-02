# 第四步实际回证：GitHub 工程交付通路

原 Mission：CODEX-QUANT-ROOT-ASCENT-20260909 / g1g2-ascent-20260926，SOP-2.15。
现场截止：2026-10-02 08:36 北京时间（原 UTC 00:36）。
本次范围：Cloud -> GitHub -> Hub 固定身份暂存 -> GitHub 回证 -> 工程侧读回。

## 结论与边界

第四步工程接收通路已真实闭合，接收器已接入原 Hub observer，08:30 自然周期完成。
不要求 Cloud 直连 Hub，不修改已 Published Cloud 环境，不新增 cron、总线、canonical owner 或经济任务写入者。
PR #2 仍 Draft、未合并；其内容暂存不是生产接受。新增经济 Evidence 为 0，原盈利 Mission 仍未完成。
限定独立组件核验为 GO；没有 Hermes 正式签署或生产代码接受，不用下载成功代替这些状态。

## 完整往返

- 私有仓库 aba415319ming/quant-fabric，当前 ID 1400728485。
- 源分支 codex/cloud-engineering-step4，固定交付 commit ebda68d7704f027b9f98c76c3f9fe2fe3f17849f。
- 原 packet 代码 commit da0c91c8444853818b76681541fc4ae778ced977。
- 原 manifest SHA-256 fc8048c165ee0c7342cabc9500d872f89ac828012adf22f56f960b2e7f9941ff。
- task cloud-step4-01a0f9a7，Hub 核 5 个固定文件，祖先关系及两提交同内容均核对。
- 08:08:43 首次暂存；delivery identity 5194427ec50f4b9ae3e75ae07bbe46aceabd665d3361ee37b823dea01fc5e9f1。
- Hub 回证 SHA-256 46c5b0e52244be7b25d9f60c4c89e2e927a888db043161b75b586c7256786c95。
- Hub 自己推送 feedback commit e5245598a6d4871718f9df4e17efeb1d13719bdd 至 codex/hub-receipts。
- 工程 GitHub 连接器读回同一 UTF-8 内容，实际 SHA 与 Hub 字节一致；不是启动新 Cloud 任务的声明。
- 08:10:34 原 Registry 自然记录 PACKAGE_MANIFEST_DEPENDENCY，canonical_accepted=false。
- 08:29:23 原控制锁内 CAS 安装，事务 COMMITTED；Hermes 未重启。
- 08:30 原 observer 自然触发 COMPLETED，同一 identity / feedback commit，无新回证与经济执行。

原始机器证据：[runtime-proof](../evidence/hub-github-step4/runtime-proof.json)、[GitHub读回](../evidence/hub-github-step4/github-readback.json)、[Registry原行](../evidence/hub-github-step4/registry-readback.json)。

## 独立复核、测试与恢复

限定只读 reviewer Herschel 未参与接收器/安装器实现，关闭资源、进程树取消、环境改写、安装中断、重复恢复等两轮 P1。
结论 GO_LIMITED_PERSISTENT_CUSTODY_INTEGRATION，不是 Hermes 签名。实际行为测试由 Builder 执行，不能包装为独立者全套重算。
[复核范围](../evidence/hub-github-step4/component-review.json)。

Mac 99 项选定测试 PASS（19.589秒），Hub 43 项组件测试 PASS（7.633秒）。
失败日志中的 CONSUMER_FAILURE 为隔离负例，不是生产故障。
覆盖错 task/hash/manifest、路径/链接、暂存变更、重复/重放、远端成功本地丢回证、超时子进程取消、资源界限、CAS冲突、硬中断 journal、恢复后原行为。
原始输出：[Mac](../evidence/hub-github-step4/mac-tests.log)、[Hub](../evidence/hub-github-step4/hub-tests.log)。
测试模块和命令见下方；未导入全仓业务、QQ或交易测试。

接收器 SHA-256 4be244e3abcd23e3dd1e054abd04128dd631192783dbffd3d01ffb5a46d64976。
安装器 SHA-256 a1d98adf6049388ddad52c7242da15f4bb656b719e9e6d8d956e665de37509e8。
Hook 后 observer SHA-256 6bdd6f5d22b6c1d0720de7165fe8470c74a8bea6aa31daffbc99cee0cb9d5c19。
本轮运行采用模型 gpt-6.1-sol / high，来自实际 turn_context；速度 Standard 的实际生效未证，不声称 Ultra。

恢复不覆盖 live DB。小型原件及 journal 在 Hub 04_reports/github_delivery_receiver_install/；
安装恢复须持原控制锁，核旧/新 hash；后续其他修改冲突时拒绝覆盖。
关闭 enabled 配置或按 install.remove_hook 精确去钩可暂停本接收分支，历史暂存/回证保留。
限定隔离恢复已测；未在生产强制断电或恢复旧数据库。

## 后续执行者与 Dots 的入口

1. 复用已 Published 原 Cloud 环境及本私有仓；先读 AGENTS.md、现行 SOP、最新原 Mission 状态。
2. 工程改动 commit/push，生成明确 task/commit/tree/file/hash 的版本化小型 manifest。
3. 在 codex/hub-deliveries 分支更新 docs/hub-delivery-requests.json，单份有界请求绑定源 codex/ 分支、固定 commit 和 manifest SHA；旧 task 不换身份，合法 successor 另有来源。
4. Hub 原调度自动核验与暂存，只返回 custody；从 codex/hub-receipts 的 receipts/<identity>.json 读回。
5. 适用独验、生产部署和经济分配沿原 Hermes/Registry 权限另行办理，不由此队列授予。

完整协议：[HUB_GITHUB_DELIVERY.md](HUB_GITHUB_DELIVERY.md)。
原 Cloud 文档的直连阻塞为当时原始事实；此通路已替代“必须先直连”的前置，不改写冻结 ebda 原件。
Dots 的实际绑定/派发尚未执行，下一步可调用上述环境及任务入口；无需为 SSH/HTTPS 直连再配置 Cloud。

## 资源与知识覆盖

同挂载点 /dev/vda3，08:36 采样总量41881894912B、已用32468451328B、可用7477800960B，df 82%，inode16%。
Git 接收缓存13656KiB，上限256000000B。与本轮进场比约47MB增长包含并发生产写入，不能全部归因本接收器。
没有重拷数据库、清理唯一原件或扩盘。原75%硬线已撤回；当前容量治理仍沿现役压力规则。

本机原始证据与本仓文件已保存；Google 上传/读回和 Obsidian 本轮摘要由 publication-receipt.json 单独记录，不以本文预称完成。
此 GitHub 自动回证已部署；Google 本轮会话上传不等于新建 Hub 无人知识发布。
现有 Pub/Registry 分工不更改，受拒 02 目标不触碰。

## 未完成范围

- PR #2 / #3 未合并，未授予生产接收或经济权限；原 Mission 后续研究与正式接受另需现役消费者/有效资源。
- 仅一条自然调度周期已证，不能宣称长期零故障。
- Dots 实际调用未证；Cloud 环境 Published 沿用户与先前 Cloud 回证，不假称本轮重发环境。
- 没有新经济结果、实盘优势或资金启用证明。

本步无新增必要 Owner 动作。Hub 原 observer 是下一持久接收者；后续工程方写入指定 GitHub 请求即可，不要求 Mac 在线。

## 复建检查

Python 3.11+，Linux 安装器；不把 Mac 当 Hub。选定隔离命令：
```sh
python3 -m unittest tests.test_hub_github_delivery tests.test_hub_github_install tests.test_hub_github_identity tests.test_cloud_delivery tests.test_baseline_guard
```
Mac 的 TMPDIR 必须为实际非 symlink 目录，避免 /var -> /private/var 触发既有 Cloud 路径保护。
Hub 只运行前3个组件模块。配置、安装 CAS 和原生凭据位置见协议，凭据不入 Git/知识库。
