# 首次基线版本与身份（历史）

此表是Oct02导入切面，不是当前已部署版本。当前规则读[固定SOP](https://drive.google.com/file/d/1Fy42Fv9ZV-ptE9ZeXpSzkrQYRk3Asu-m/view)，运行事实读[02](https://drive.google.com/file/d/1qsrLm6tpgKmN-vxbxAIKIu2fqib5U1bl/view)。

| 身份域 | 本批事实 | 不可替代的证明 |
| --- | --- | --- |
| 工程源码 | 首次真实 Git 导入；Mac 项目根此前 master 无提交，Hub 项目根无 Git | 当前提交/文件树/来源 manifest |
| 当前 GitHub 仓 | aba415319ming/quant-fabric，ID 1400728485，Private | 连接器元数据与实际 Git 推送/远端 clone；旧 ID 1400610610 仅历史 |
| SOP | 同身份执行副本 `docs/archive/legacy-baseline-20261002/docs/SOP-2.15.md` | 原 Drive ID、实际内容 SHA256；不是 Root 变更 |
| Hermes | 0.21.5，提交 f97608f178d1ffeca59860195ab7da295f7c8e5f | `evidence/hermes-upstream.json`、生产指针快照、上游锁；本批不重装 |
| Freqtrade | Hub 2026.8 源码提交 9f10e357a93c1dcf10c2a2b367659214d89c073e | 上游元数据及 `third_party/freqtrade/project.patch`；不推断历史/Windows执行版本 |
| Worker | Hub 当前发行源码 1.1.23.132 | 源码 VERSION/hash 与正式历史注册；不等于当前在线 |
| 部署/接受 | 早期已接受范围复用；材料 V2 / R13 尚未正式接受或部署 | 原签署、Registry、部署消费者，不由入仓重签 |
| 经济结果 | 本批 0 新增；既有正负、INVALID、费用、消耗保留原身份 | 原始执行/result/evidence/canonical，Git commit 不是经济证据 |

`main` 为完整源码保管基线，包括明确标识的历史/未接受候选。`codex/material-v2-r13-candidate` 是同一导入时点的候选研究分支，不代表批准生产部署。基线 tag 绑定首次冻结，不移动 tag 伪造旧接受。后续有意义的修改用 PR，Builder 与相应独立验收分开。

第三方历史 Git 版本按原提交保留引用；未见 Git 的局部状态模块保留字节与来源，但不凭目录名断定其全是自有补丁。无法确认的旧 vendor 差异仍可从原存储继续核验，不能宣称已完成生产复现。
