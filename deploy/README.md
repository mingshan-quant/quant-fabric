# 部署与恢复定义

`systemd/` 为当前 Hub 启用入口的只读定义，含原路径和 scope/hash。它们不适合原样在 clone 中启动：需要合法的原 canonical、签署资格、实时配置、账本和凭据；不能用基线复原覆盖生产后来写入。

`requirements-api-snapshot.txt` 来自现役 API Python 3.11.15 的实际分发名称/版本；`requirements-hermes-snapshot.txt` 来自现役 Hermes 环境。两者不是同一个环境，不把全部项目依赖塞进 Hermes。第三方 pyproject / uv.lock 在 `third_party/`，上游 commit 与项目补丁分开。

仅为后续独立复建说明，不在本批执行部署：

```sh
python3.11 -m venv .work/api-venv
.work/api-venv/bin/python -m pip install -r deploy/requirements-api-snapshot.txt
git clone https://github.com/NousResearch/hermes-agent.git .work/hermes-upstream
git -C .work/hermes-upstream checkout f97608f178d1ffeca59860195ab7da295f7c8e5f
git clone https://github.com/freqtrade/freqtrade.git .work/freqtrade-upstream
git -C .work/freqtrade-upstream checkout 9f10e357a93c1dcf10c2a2b367659214d89c073e
git -C .work/freqtrade-upstream apply --check ../../third_party/freqtrade/project.patch
```

依赖快照的外部 wheel 可得性、不同平台兼容与全部服务启动不由离线测试代证。安装只在明确隔离目录和资源预算内；不读取受限 DB 或注入真实交易秘密。

生产切换先核服务/lease 与适用排空、变更身份及独立接受，保留最小原环境和配置恢复链，只切对应入口。恢复不能回灌过期 SQLite 快照；数据库/会话/账本当前写入必须保全。Hub 核心恢复不得依赖离线工蜂。
