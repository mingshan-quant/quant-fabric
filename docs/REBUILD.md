# 固定来源与恢复

从[AGENTS](../AGENTS.md)定位现役规则、职责与队列。节点原账、观测时刻、实际加载tag/配置及原采用回执决定恢复对象；现行授权读[〇章授权](../AGENTS.md#授权只有明山能改)，必要历史按需沿[HISTORY](HISTORY.md)与原采用回执取源。`python3 -I -B -S tools/repository_checks/validate_current_entry.py`只核离线导航，不证明备份、加载或业务恢复。

源码按原采用版本取固定Git提交与[node安装清单](../qf/runtime/mini/node_installation_v1.json)，由[node入口](../qf/runtime/mini/node_runtime_v1.py)生成对应源码清单，再依S11发布采用。Linux测试不代ARM64或现场加载。历史源码在隔离目录沿[HISTORY](HISTORY.md)取所需路径；旧manifest只随同版历史树核验，不直接启动旧命令或服务。组件材料及尚未通过的恢复范围见[部署说明](../deploy/README.md)。

备份沿[现有入口](../qf/runtime/mini/backup_v1.py)及实际launchd参数定位`--backup-dir`：Mini读`LATEST_VERIFIED.json`，Hub复本读`hub/LATEST_VERIFIED.json`，再读指向的归档、manifest和还原回执。按实际范围核任务/失败分母、outbox、反馈游标、模型与数据库绑定；未决回执先查原操作。新副本核验前保上一可用副本，失败只阻相关删除。

既有备份器的`RESTORE_VERIFIED`仅证当次归档的隔离还原和读回范围，不等于整机冷启动、全局同刻快照或交易所已对账。核副本真实落点及独立故障域；本地归档不自动成为异机灾备。恢复不倒退交易、预留和去重账，现场仍须沿原采用路径核运行身份、存量及交易所一致性；缺口记原账与当前队列。

节点准备可用[配置样例](../deploy/mini/node.example.json)和上述安装清单，在已审映射生成的旧布局视图中执行`python3 producer/node_runtime_v1.py --node-config NODE.json --source-root . --source-commit 固定40位版本 --check-paths`只核路径并输出loop计划；数据路径与冻结配置一致，不覆盖任务字段。实际恢复和业务启动由Main接原在途办理，不由本文触发。
