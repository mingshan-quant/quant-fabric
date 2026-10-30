# 固定来源与恢复

当前入口须在含固定tag和完整Git对象的克隆中运行，`git archive`副本不具当前权威核验条件；先运行`python3 -I -B -S tools/validate_current_entry.py`，历史有效规则、本次候选与实际发布回证从[AGENTS](../AGENTS.md)续接。Core发布从[模板](../core/release_template.json)与[构建器](../tools/build_engineering_delivery.py)按固定commit产生原三件工件，再走S11实际采用；构建不签业务结果。

历史恢复在仓库外隔离目录选择固定`953039b6d9741f0029e42eed7b3328ba97aabf25`及所需目录，使用`git archive`后核目录、清单和完整hash，旧命令、凭据及服务不得直接启动；[HISTORY](HISTORY.md)给源指针，旧导入manifest只随同版历史树复验，不在当前树运行旧默认baseline verify。

Linux核心测试属于兼容验证，Mini还须按S32完成节点配置、新身份、原输入重放、备份实还原、串行切换与唯一24小时窗实测，不代ARM64或生产采用。

节点准备入口：[配置样例](../producer/node.example.json)与[目录白名单](../producer/node_installation_v1.json)，使用`python3 producer/node_runtime_v1.py --node-config NODE.json --source-root . --source-commit 固定40位版本 --check-paths`只核并输出原loop计划，不启动、登记或迁移；数据路径须与冻结研究配置一致，不覆盖任务字段。
