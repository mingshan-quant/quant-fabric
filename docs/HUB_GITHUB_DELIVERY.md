# GitHub -> Hub 工程接收

本组件沿原 Mission 第四步增加工程托管能力，不建立新调度器，不接受或部署 PR，不产生经济 Evidence。PR #2 继续 Draft，Codex Cloud 已 Published，无需直连 Hub 或继续修改环境。

## 当前通路

Cloud 将已提交代码与 manifest 放入私有 `aba415319ming/quant-fabric`（ID 1400728485）。Hub 用独立 Deploy key，经 `ssh.github.com:443` 拉取；公钥由 Owner 在 GitHub 登记，私钥仅在 Hub 受保护目录。GitHub 写权限实际覆盖整仓；组件只向 `codex/hub-receipts` 推送，不是平台强制分支权限。撤销该 key 可停止仓库访问。Mac SSH443 仅为安装/维修后备。

既有 `hub_cognitive_observer.py` 在取得原控制锁后调用接收器（现役 root cron 为每30分钟，不是已删除的 Mac 循环）。接收器有独立去重锁、至少300秒间隔、45秒总预算、单次一份交付、256MB Git cache 上限和恢复空间检查；进程组超时清理，输出在运行中限额监测，不新建 cron、服务或常驻进程。认证失败、资源不足或冲突持久保存并等待下次原调度，不影响原研究路径。

## 请求入口

`codex/hub-deliveries` 分支的 `docs/hub-delivery-requests.json` 是有界工程请求入口。该分支由现有工程责任方写入，不是经济分配或生产部署入口。队列一次只含一份请求；历史请求、回执在 GitHub 和 Hub 保留。后续工程把明确的 task、源分支、40位 commit、manifest 路径及64位 SHA-256 写入此文件，提交并推送。首次请求示例已入仓。

Hub 本次配置允许该私有仓库内 `codex/` 源分支用于工程暂存，绝不授予验收、合并或生产执行权；后续普通 Cloud 分支无需 Mac 修改配置。每份请求仍必须指定精确分支、commit 和 manifest pin。分支头用于定位可达历史，不采用 latest-file-wins：必须验证请求 commit 在允许分支及已核实基线历史中，随后只读固定 commit 的 blob。仓库 ID 是本次已通过 GitHub 连接器核实并配置的身份；SSH Git 协议不会返回数值 repo ID。仓库重建必须重新核身份、基线和授权，不仅复用同 URL。

## 内容与边界

支持现有 `quant-fabric/cloud-engineering-packet/1` 和文件集相同语义的 `quant-fabric/hub-engineering-manifest/1`。manifest 绑定仓库、task、代码 commit/tree、文件路径/字节数/hash、`engineering_custody_only` 与 `production_execution=false`。最多32文件、单文件2MB、总文件8MB。只支持工程目录，拒绝隐藏路径、凭据/密钥/数据库/日志、路径穿越和 Git symlink/submodule；不执行取得的代码。

首次交付 `ebda68d7704f027b9f98c76c3f9fe2fe3f17849f` 含最终 Cloud 回证；原 packet manifest SHA-256 为 `fc8048c165ee0c7342cabc9500d872f89ac828012adf22f56f960b2e7f9941ff`，绑定代码提交 `da0c91c8444853818b76681541fc4ae778ced977`。接收器保留这两层，核祖先关系和两处同文件字节，不改写旧 manifest。

同 task 改 commit/manifest 会冲突，不覆盖旧身份；合法 successor 用新的执行 task 身份并保留来源。暂存后的文件、manifest 或回执变更均 fail-closed。部分写入经原子目录发布恢复；同身份重放沿用原 received_at，不制造新回执。反馈 push 不 force；冲突下一原周期重新对账，不改写远端历史。

## Hub 安装与恢复

Python 使用已运行的项目 Python3.11，不使用 Hub 默认3.6。先按原证据核 observer SHA，运行选定隔离测试，再在原控制锁内 CAS 安装：

```sh
python3.11 deploy/hub_github/prepare_identity.py
python3.11 deploy/hub_github/install.py --source tools/hub_github_delivery.py --config deploy/hub_github/receiver.example.json --expected-observer-sha256 EXPECTED
```

安装不重启 Hermes、不变更原计划；真实凭据不入 Git。安装回执、小型 preimage 与事务 journal 在 `04_reports/github_delivery_receiver_install/`。半完成安装不通过 COMMITTED/身份门；`--recover-transaction JOURNAL` 先核每个当前目标和小型 preimage，再恢复，拒绝覆盖后来其他修改。`install.remove_hook` 只删除本组件精确函数及调用并编译验证，其他后续修改保留；不以旧数据库/全树快照覆盖现在生产。隔离测试验证异常回退、硬中断恢复和去钩后原行为。需要暂停时只撤本钩或关闭本配置，保留暂存/回执历史；独立验收不由安装 helper 自签。

## 接收、Registry 与后续责任

暂存目录 `11_packages/github-delivery/staged/<identity>/`；持久状态/receipt 位于同一组件目录。Registry 附件 `04_reports/github_delivery_custody/<identity>/manifest.json` 标记 `PACKAGE_MANIFEST_DEPENDENCY`，不会将下载包当新冻结生产交付、自动签署或重复通知。独验/部署仍由原 Hermes/Registry 依据有效权限办理；若原验收资源不足，明确待办，不补伪造签名。

工程侧读取 `codex/hub-receipts:receipts/<identity>.json`，核 request 身份、固定 commit、manifest hash、Hub received_at 及 `STAGED_VERIFIED_NOT_ACCEPTED`。Google/Obsidian 只发布非秘密状态和原件索引，覆盖分别留证，不能用 GitHub 回执代证云盘或镜像完成。

Dots 的下一入口：已 Published 的原 Cloud environment + 本仓工程分支/PR；发送工程请求至上述 GitHub 分支，读取回证分支。此能力不证明 Dots 已绑定、主动运行或具生产部署/经济预算权。发布代码、合并 PR、独立接受、生产部署各自是不同状态。
