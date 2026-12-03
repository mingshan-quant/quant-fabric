# 清理与最终反馈交接复现

冻结提交：`bf49c2d0289faf9b133043571f0c9f0e344c8a52`。此目录只交证据与可复跑脚本；不含生产改动。

## 复跑

在本地已检出该提交、具备项目 Python 依赖的环境中运行：

```sh
python repro_pending_rotation.py --repo-root /absolute/path/to/quant-fabric --output /absolute/path/to/repro_pending_rotation_results.json
```

脚本不依赖旁边的 `source/`，交付无需附整仓源码；`--repo-root` 必须指向冻结检出。本次本席的取源切片仅用于隔离检验。运行前按 SHA256 核验六个真实入口文件，错字节就退出，未导入工程、未创建实验账。哈希源已逐个与冻结 Git tree 的 Git blob SHA核同；早期本地取源多一个末尾 LF，已修正并在精确字节上复跑，结论相同。

六个核验对象：`executor/native_test_rotation.py`、`executor/read_delivery_v1.py`、`executor/feedback_v1.py`、`executor/freqtrade_consumer.py`、`executor/freqtrade_supervisor.py`、`executor/intake_v1.py`。预期哈希在脚本常量和结果JSON内。

## 范围

真实执行：冻结 `Consumer._authoritative`、只读 `collect_native`、`Feedback.publish`、`persist_feedback_snapshot`、`native_test_rotation.consider`，实际 SQLite 数据库/写锁、pending字节、selection SQL及配置CAS；全部数据在临时目录中。

替身范围：选择合格候选、运行准备、OS/systemd停止、计划生成、行情和账户刷新。运行的是 DRYRUN 分支，没有真实LIVE分支、真实 Freqtrade 进程、网络、交易凭证或生产访问；不能由这个测试断言今晚现场三笔反馈已丢。它证明相同源码控制流在最终反馈持久化失败时仍可选后继，且后继同接口投递不会读取原包 pending。

## 预期结果

1. intake实际SQLite `BEGIN IMMEDIATE` 产生 `SQLITE_BUSY`，投递返回 `PENDING_RETRY` 且原快照保留。
2. `consider` 原实现仍把原run记 `STOPPED`，transition为 `SELECTED`，配置选择后继。
3. 释放锁后后继正常投递可返回 `PERSISTED`、新增0条；原pending字节不变，旧三条event仍是0。
4. 显式用旧record重试才让event总数从0变3；再重复一次仍3条。

第四点中返回对象可能显示 `persisted=0, duplicates=3`，这不矛盾：`persist_feedback_snapshot` 先发布保留的pending，新增3条；再发布这次当前快照，发现相同3条重复。函数返回的是第二次 `publish` 的结果。实验同时直接读取event表的总数，不能只看返回中的persisted数。

## 结论约束

`ACK` 不等于回放已完；当前Mini持久处置允许 `REPLAY_PENDING`。清理应按包副本、运行输入、账库、outbox、历史公钥、必要原证及恢复件的实际消费者分别定。原件留住允许修复，不等于常驻恢复已存在；人工显式调用也不算O1自动闭环。

本席未改 Main 已认领的 Hub 执行写域。生产修复由 Main 接原失败反例施工；不要仅添加 `assert state == PERSISTED` 后宣称修完，因为旧Worker已停止、transition仍可能留在 STOP_INTENT，必须同时验证下一自然槽/重启的原消费者续办。
