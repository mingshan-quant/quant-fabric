# Mini容量、十万日量与常态选档的隔离复核

[事前冻结](https://github.com/aba415319ming/quant-fabric/issues/233#issuecomment-7407879835)。冻结main `d19c4d11eff2c6fad82e022cd6084dc01be18142`。本次只提供对照及复核，没有修改生产参数、程序、额度或定时模型。

## 内存首槽

[Main 16:02现场](https://github.com/aba415319ming/quant-fabric/issues/949#issuecomment-7404243821)的五个采样只披露4 GiB首槽缺326–563 MiB。测试用原 `core/producer/throughput.py:decide` 和 `supply_core.py`，逐个核Git blob。按已知端点还原扣满2.5 GiB父预算后3533–3770 MiB可用，健康CPU、磁盘、无运行中子任务均为对照假设。非现场遥测的字段在脚本中公开。两端点共12项结果。单任务2/3/4核配8GiB均不给新槽；2核4GiB也零。2核3.25或2.75GiB可各开一个，均无两槽。8GiB首槽差4422–4659 MiB；两份3.25GiB同时准入还差2886–3123 MiB真实可用额。改变VM内存配置是否带来等量可用内存、现场会不会更快、现在是否内存拥堵均须实测。CPU墙时、cgroup峰与RSS各自保口径。

复跑命令（参量为冻结仓库的源码目录）。`SLOTS.json` 与非施工子席独立执行的稳定业务输出逐字相同，SHA256 `eed4afcb932592656b0512817ff59daa860deb1609e361407066255e62b4a0b1`。最初计时包装因无 /usr/bin/time 失败；正式用Python标准库捕获墙钟、子CPU和RSS。本机云进程耗时见RESOURCES.json，仅指这个容量判定。
```sh
python slot_comparison.py /path/to/frozen-quant-fabric/core/producer
python throughput/verify.py /path/to/frozen-quant-fabric
```
[实际同一SDK三档](https://github.com/aba415319ming/quant-fabric/issues/233#issuecomment-7404488615)和[原正式细筛](https://github.com/aba415319ming/quant-fabric/issues/233#issuecomment-7404799984)各有原件。隔离实际工作负载只有一份51笔的计划，全局降低上限尚无重载比较。下一步可先用已有判别在另一代表性重簿与双子并发复核；若合规READY确因同一内存约束排队且宿主无换页压力，再按实际缺口比较扩VM。采用仍归Main。

## 严格日量的复核边界

[原账2330](https://github.com/aba415319ming/quant-fabric/issues/949#issuecomment-7373370290)报12/02 18:05至12/03 18:05 JST滚动24h粗筛去重257758；与16:44报表重叠，不能相加。分层原报告仍保留，截止当前未取得12/04同口径全日逐身份账。对同一科学问题只变费用为5、10、5bp，原XS和alpha两种ID函数均得两个坐标，第三个复用第一个。脚本及原件比对在throughput/，并不说明历史报告已有多少这类派生。原块账--verify可核本账滚动窗，跨源还需按科学身份和原结果/决定合并。合格新题、技术重试和费用重评各自记账；单个窗无法证持续日增。日目标为100000，相当于全天平均4166.67个合规新增/小时，非每小时硬门槛。研究窗无后继与单独块账进度分证，与实盘主线并行。

## 常态模型

[第一组裁判](https://github.com/aba415319ming/quant-fabric/issues/233#issuecomment-7407922960)与[独立冻结的第二组](https://github.com/aba415319ming/quant-fabric/issues/233#issuecomment-7407976526)。三个实际隔离子席分别指定6.2 Sol medium、6.1 Sol high、6.1 Sol xhigh，第一轮不带父会话，各轮同卷、不同席之间不互读。第二轮沿各自席位，未给前轮答案。试卷BLIND.txt和BLIND2.txt保存原文，MODEL.json保各组实际返回的JSON字段与冻结裁判。首组“实际成交费用”可理解为已扣佣金也可理解为成交费率，保留原评分8/9、9/9、9/9；第二组拆开两者，均8/8。两组各只有一份工单；不以字面分得出总体模型优劣。未取得模型每题实际credits、长程调用、重做成本；标准速率不等于本项目单次账单。建议例行工单先用6.1 Sol high，不必默认xhigh，遇难例按原分工触发高阶诊断；既有独审和现场权限不变。未调整平台。

按现行写域回原审10、审4A与互督，生产签包、成交和全户收益均待独立运行原件。