# 部署与恢复定义

Hub每次发布的读回必须执行实际入口`/usr/local/sbin/qf-live status`，保留完整输出、退出码、入口使用的解释器与源码路径。不能用另一虚拟环境的导入测试或直接调用Controller替代。现有入口模板为`runtime/hub/qf_live.sh`：采用固定发布时只渲染发布路径，使用与Hub父监督相同的API虚拟环境；不安装另一套依赖，也不执行on/off。status失败则本次发布读回未通过，保原错并修。

`systemd/` 为 Hub 启用入口的只读定义，含原路径和 scope/hash。不能在 clone 中原样启动，也不能用基线复原覆盖生产后来写入；采用须核合法的原 canonical、实时配置、账本及权限。

## 依赖身份与固定来源

`requirements-api-snapshot.txt` 保留 API Python 3.11.15 的分发快照。Git 中的 `requirements-hermes-snapshot.txt`、`third_party/hermes/pyproject.toml` 和 `uv.lock` 则是旧固定版材料（包元数据 0.21.5、Python <3.14），不再称为现役 Hermes 重建清单。旧引用 `f97608f178d1ffeca59860195ab7da295f7c8e5f` 保留作版本沿革，处置前仍须核恢复消费者。

2026-11-06 只读核到的 Hermes 身份：

- 源码 `b200f5bc60e31588ba2cb60e288029c4a54ba5fa`，已跟踪源码无改动；运行解释器为 Linux x86_64 CPython 3.14.9+20261021。
- 源码、实际安装 workspace 与 Mini 保管的完整 `uv.lock` 均为 1244771 B，SHA256 `e7314b3489730fd1832e53d79979bb01986246e657058766ed09372fb30fbf70`。锁含 356 个解析包，实际安装为 104 个，不混计。
- workspace 的 pyproject 比上游仅少 `exclude-newer = "3 days"` 一行；它是已存在的构建差额，不授权重解析或升级依赖。包元数据 `0.0.0` 不能代替应用版本身份。

以下为 API 隔离依赖准备与固定源码取源示例，不在本批执行；不是 Hermes 完整安装、服务启动或生产切换步骤：

```sh
python3.11 -m venv .work/api-venv
.work/api-venv/bin/python -m pip install -r deploy/requirements-api-snapshot.txt
git clone https://github.com/NousResearch/hermes-agent.git .work/hermes-upstream
git -C .work/hermes-upstream checkout b200f5bc60e31588ba2cb60e288029c4a54ba5fa
git clone https://github.com/freqtrade/freqtrade.git .work/freqtrade-upstream
git -C .work/freqtrade-upstream checkout 9f10e357a93c1dcf10c2a2b367659214d89c073e
git -C .work/freqtrade-upstream apply --check ../../third_party/freqtrade/project.patch
```

## 已保管材料与未完成验收

沿[现有恢复入口](../docs/REBUILD.md)及原账读取 Mini 保管件与原始回执，不在 Git 复制安装包：

- `hermes-agent-b200f5b.source.tar.gz`：89650715 B，SHA256 `1f7d43fa1a515283929a739c42e10bf8d48910e523eccec74b2a2bece858d2b5`。
- `hermes-cpython-3.14.9-20261021-linux-x86_64.install_only.tar.gz`：76270309 B，SHA256 `dfa4c5a40c47f338f41658017be550c72247c391e6bfb1fa4da03ebc8451abdf`。
- 上述完整锁和固定 wheel 原件；源码/解释器/锁于 2026-11-06 再次核同。包原件可得、组件还原、依赖重建、业务启动、冷机恢复分别验收，不能互代。

既有原件证明解释器离线标准库/SQLite、固定 104 包的 RECORD 与所测 native 导入通过；**原 `pip check` 失败保留**：browser-harness 0.1.13 声明 Pillow==12.3.0，而固定锁及现役安装为 Pillow 13.0.0。该上游 override 冲突未证明全应用兼容，不能为消除告警盲目降包。局部 canary 不等于浏览器、日报或完整应用通过；完整冷机恢复未验。

日报原 SDK/PM 闭包 `f6f3f8b09786d752` 仍有消费者，与上述 Hermes 运行环境分别核依赖；不得因应用升级就一并替换或清退。第三方来源、依赖锁和项目差额须按同版核证，不把全部项目依赖塞进 Hermes。

本轮离线复核：104个安装分发的159条适用基础及显式传递extra依赖声明无缺包，仅上述Pillow版本冲突；未知根extra不作已覆盖。103个非editable分发各有至少一份与Hub CPython3.14/x86_64/glibc2.32标签相容的保管wheel，不等于实际导入或冷机通过；同名版本仍须按ABI选件，共用缓存中的CP311 cffi不能混给CP314，也不能因此当垃圾删除。Hermes本体仍走固定源码及保管构建材料路线。

冷启动预验应运行可丢弃的恢复副本，隔离网络、HOME/config及生产安装路径。现役同版CLI在解析参数前可能清理源码字节码/写指纹、按安装身份运行home bootstrap；因此不能在生产目录把`hermes --help`或`--version`当作无副作用的只读验收。本批没有调用这些入口。

生产切换先核服务/lease 与适用排空、变更身份及独立接受，保留最小原环境和配置恢复链，只切对应入口。恢复不能回灌过期 SQLite 快照；数据库、会话、账本当前写入必须保全。Hub 核心恢复不得依赖离线工蜂。安装或演练只在明确隔离目录和资源预算内，不读取受限 DB 或注入真实交易秘密。
