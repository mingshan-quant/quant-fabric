# Worker165实际采用与D只读失败回证

事实时点：北京时间2026-10-10 00:26；原UTC保留在原件。本条是原Mission同批增量，不是新研究分配或整批完成。

## 实际增量

Worker165已由原Hub发布与Windows更新链采用，23:50:50（UTC15:50:50）新SYSTEM进程启动，generation `ecc31737e15047e3b30515d6ea3a8657`。更新任务144及原治理/认证/租约canary有原结果；不是仅修改版本字符串。包SHA256 `7206d08bea15a437d69c97069ee31919df81654e12d57a56d3b4f7c64b7b95a3`，源码SHA256 `a4536f966de93e9e562e62c71caeb5cf7eee732cfc788f001e0c2edee33da0b6`，manifest身份 `ddb000d7c00161c1c4e864ac24865b55fc7fd7f488379b49f5f4abe2ad85a2fd`。

增量是缺少可用IANA时区数据时读取固定官方tzdata2026.4数据成员，不执行wheel代码、不改全局TZPATH、不用固定UTC+8代替历史规则。官方依赖、差异、完整哈希、14项适用源码测试和发布器20项检查在[源码索引](MANIFEST.json)。原164失败保留，165实际后续失败不能被这些本地通过覆盖。

## 原链真实任务

`qf-worker165-D-readonly-20261009-001` 00:21:10由原准入CLI登记commit6844，Worker165在6846形成唯一claim `b3a9ec50219443b4b05bf2cec910253f`，00:21:31回传failed6847。claimed/running是同一claim的两条合法投影，不是两次执行。结果身份 `result:9b900277e551dfbe361e69a9d4aa62c80e62361cd56eb836960795eded97c50b`。

结果为`D_readonly_bootstrap_held`、`exception_class=ValueError`、`engine_started=false`；失败code/stage未输出，没有D采样报告。不能据此确定某个路径缺失、宣称时区已经在Windows完整通过、或报告D盘业务日净增长为零。原错误被保持，001不自动重派。

完整原件SHA256 `c830909c1d268619d63bd0f899536921ae0c290e00c31c01d1eef3c38595f80c`，见[native原件及调用索引](NATIVE_MANIFEST.json)。非作者独核确认SQL采用和原生失败分别成立，见[实际结果核验](actual-review/RESULT.json)及[追加索引](ACTUAL_REVIEW_MANIFEST.json)；不构成Hermes研究签署。00:28心跳仍是同一165进程，task/claim为空，不因失败重启或反复派发。

## 查重修复及采用

原Builder caller在intent之前对整个outbox做LIKE搜索触发5秒保护，未启动原CLI、未登记任务。第一次限定tasks域仍传回5496行/38174142B，实际4.966806秒，未将临界成功接受为可靠修复。

最终R3复用原任务域，SQLite直接匹配顶层task_id，包含尚未投影的已提交任务，不设LIMIT、不改数据库/索引、不放宽5秒。现场样本0.081940秒，执行计划仍SCAN outbox；不是冷读基准或普遍速度保证。原CLI仍在admission_guard中再次去重。9项增量独核通过，原有效范围复用。

00:20:07持原lock保全旧caller/REVIEW，CAS替换已审两件；同一未派taskID通过真实dryrun，再分别唯一ingest。原R1失败和R2近超时记录保留，未改退出码冒充成功。见[独核](caller-review/REVIEW.json)及[部署](native/SQL_R3_DEPLOYMENT.json)。

## 研究主线与责任

- parent R4和完整120-bar材料R1的Hub隔离通过继续有效；不重做维护010。
- 已有profile163真实诊断确认现场DSH包metadata与官方`@deepseek-ai/dsh@0.2.0-rc.2`逐字相同，但原已审入口是0.1.5-rc.1。只有metadata匹配，entry/lib、依赖及profile语义尚未资格；不能只加版本白名单。该源码和R6完整发布仍归原Cloud。
- 原Cloud任务`01a0fea2-92db-7268-a6ac-326d6661102f`最后可读状态idle；新消息投递因ASB history WebSocket超时为UNKNOWN。没有可核Owner审批对象，不能让Owner反复盲点。Cloud分支未被Main改写。
- Dots新消息返回thread not found，不能据此认定其被删除或撤销责任；本增量实际消费未证。Git发布/Google读回不等于Dots领取。
- 原Hermes `t_6d3eba11` 已持久接收前一增量comment5，未由此产生新grant/签署/Registry消费。新的D失败由Main/Huygens定位，独立者复核；不存在已证自动研究后继。

本段新增Provider调用0、新经济结果0；原两次物理请求和最坏风险4.390912元保留，实际归因账单UNKNOWN。100元是完整任务共享总帽，不因修订重置；Codex订阅/模型成本无本段可用账单，不能称整项工作免费。

Windows正式Freqtrade仍2026.8、D盘2026.9候选；Hub已接受限定2026.9保持。D盘06:00业务日2GB上限保持，实际完整净增长及持续吞吐未证，未开放重写准入。新成本后研究、2026.9正式切换与自动后继仍未闭合；不预签实盘资格。

## 保存与恢复

小型源码/差异、依赖身份、测试、原生回证进入PR9原分支。完整包与原运行前像保留Hub，市场大包/live数据库/凭据不入Git。只回退受影响新代码需要原锁和实际状态核对，不覆盖后来数据库或旧结果。

本机和Hub原件已保存；Google01采用随后独立全文读回收据，Obsidian仅适用摘要另证。受拒02保持STOP，03不因测试通过自动晋升。原业务窗口不倒填，00:21新事实属于10月9日06:00至10月10日06:00窗口。
