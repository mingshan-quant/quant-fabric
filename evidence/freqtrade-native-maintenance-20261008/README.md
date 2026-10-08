# Worker146维护源码与原件入口

这一范围继续原FT升级任务，不是新项目或正式研究采用。Worker144已成
维护、145真实运行、Maint001真实失败，以及146限定诊断后继分别保留身份。
Windows正式研究仍2026.8；D盘2026.9候选已安装，不由新Worker版本代证切换。

`source-manifest.json`保存当前146 client/API/核心/进程/health源码SHA、
28份小型原件及外存路径。原Maint001于6187 failed/fence match，未启动engine。
001不重放，146诊断仅定位未知输入，不削弱claim/hash/成本/进程/上传门。
两份原Cloud调用闭包P2由原Cloud返修，146仍使用其已限定独核的r1；
更新后的r3未被暗中混入旧manifest。Root、旧费用、数据及经济原件不改。

安全clone检查：

```sh
python3 -B tools/maintenance/freqtrade_20261008/verify_worker146_sources.py
python3 -B tests/test_api_pending_activation.py
python3 -B tests/test_worker_lifecycle_custody.py
python3 -B tests/test_worker_lifecycle_maintenance.py
python3 -B tests/test_freqtrade_candidate_health.py
python3 -B tests/test_process_scope_exit.py
python3 -B tests/test_health_bounded_process_exit.py
python3 -B tests/test_freqtrade_core_route.py
```

完整core测试还需要两个注明身份的外部小型Cloud fixture，命令及来源见
originals/core-maintenance-abi-r1/preflight-r6/REPORT.md。不是受限数据库，
不是行情大包，不要求把旧原生引擎再次跑一遍。不要全仓库discover。
旧`verify_custody.py`刻意对应b835/144，不拿它认证146；新入口使用上面的验证器。

部署、原生领取/结果、签署、Registry与新经济证据仍分层。正式受理
t_0feef415已原Kanban唯一登记，14份输入已补齐，但blocked/run0不等于
Hermes已领取或签署；新有效资源须由原治理真实办理。Default main的陈旧
规则文字不覆盖固定Drive的实读SOP-2.18，也不借本页绕过其旧PR/02拒绝。
