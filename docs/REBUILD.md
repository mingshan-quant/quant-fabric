# 固定来源与恢复

当前入口先运行`python3 -I -B -S tools/validate_current_entry.py`，现役规则与发布采用回执从[AGENTS](../AGENTS.md)续接。Core发布从[node_installation_v1.json](../producer/node_installation_v1.json)与[node_runtime_v1.py](../producer/node_runtime_v1.py)的固定commit生成当前源码清单及NODE_SOURCE_MANIFEST.json，再按S11由Main采用；准备源码不签业务结果，也不证明现场已加载。

历史恢复在仓库外隔离目录选择固定`953039b6d9741f0029e42eed7b3328ba97aabf25`及所需目录，使用`git archive`后核目录、清单和完整hash，旧命令、凭据及服务不得直接启动；[HISTORY](HISTORY.md)给源指针，旧导入manifest只随同版历史树复验，不在当前树运行旧默认baseline verify。

Linux核心测试只证兼容，不代ARM64或生产采用。节点切换和恢复依根SOP及原采用回执核验；持续业务小时、闭环数与缺口沿原账和02记录。

节点准备入口：[配置样例](../producer/node.example.json)与[目录白名单](../producer/node_installation_v1.json)，使用`python3 producer/node_runtime_v1.py --node-config NODE.json --source-root . --source-commit 固定40位版本 --check-paths`只核并输出原loop计划，不启动、登记或迁移；数据路径须与冻结研究配置一致，不覆盖任务字段。
