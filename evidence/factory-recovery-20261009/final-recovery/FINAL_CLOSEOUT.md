# 最终增量：旧版恢复限定闭合

独立读取时间：2026-10-09北京时间11:31:13.641143（UTC 03:31:13.641143）。

**结论：OLD_0215_RECOVERY_LIMITED_CLOSED；0.21.6升级仍未完成。**

本次只补此前guard陈旧及维护退出缺口，复用11:26:55/11:27:36原服务、PID264235、旧源码/解释器及C1七项核验；没有重新采样service、读取DB、执行guard或变更cron/keeper。此前RETURN_TO_MAIN.md及RESULTS.json保留原时点判断，本增量覆盖其中“guard待刷新/维护待退出”的当前状态，不改写历史失败。

## 新原件与实际读回

- GUARD.actual.json：1725B，SHA256 2b13e3b689668277d6d999b5ab0da88cf552dec22588b8fcd7a17a00b9a33247。Main于11:29:23执行，returncode=0；stdout解析与其report一致。
- 实际guard状态文件：684B，SHA256 09de6d88e3406e7a293546f7e5fbd322fcb8de6db680f5a2b09bea098115633c，匹配Main原件及本次要求。PASS，五项检查均true，版本0.21.5、commit f97608f178d1ffeca59860195ab7da295f7c8e5f；包含QQ connected、gateway running/active及固定发行/launcher/adapter验证。这是恢复后的新记录，不再沿用06:01旧FAIL。
- MAINTENANCE_EXIT.actual.json：485B，SHA256 d2dcd37989c63084e4c18a850203ed4be6072067f2b5c9ca487dd77e25437bd5。Main于11:30:08完成退出，upgraded=false、restored_version=0.21.5、gateway_pid=264235。
- 当前crontab只读摘要：1241B，SHA256 00028728231a332fd053d83e7f76c08de1728561ea6d5dbc45470fcd7f0b8ea3，与退出记录及指定原身份完全一致；qq_soul_healthcheck.py和daily_report.sh各1条非注释活动项。未输出完整cron正文。
- 当前keeper263159不存在，/tmp/quant_fabric_qq_soul_healthcheck.lock既无文件也无symlink。本核验没有发送任何signal；pidfd TERM执行机制沿Main原操作，不以进程缺席反推信号方式。

## 限制和保留

guard原stderr的“Could not find platform dependent libraries <exec_prefix>”保留在原始回证；本次returncode0、五项PASS，未出现新的阻断反例，不将warning抹除或升级为已修问题。

本结论仅闭合旧版恢复及本次维护退出。W3升级600秒超时、R4恢复102.5957秒及失败原件全部保留；新0.21.6没有COMMITTED/生产接受，原COMMITTED gate不变。cron重新启用不等于随后自然周期已经执行；未做QQ消息回环、付费模型、研究、经济/资金动作，不签Hermes Registry或整批接受。

下一接收者：Main可收口本次旧版恢复维护阶段；0.21.6升级返修仍由原实现/集成责任链承担，不能把旧版恢复成功写成升级成功。没有新增Owner动作或后台任务。

本次仅本review本地保存：FINAL_DELTA_READONLY.json（4361B，SHA256 6dd2d0067d0d5f68eee380eca0b89e3da802d1a7c30b2ad3bdb9665d07194297）、FINAL_RESULTS.json及本回证。Google/Git/Registry发布交Main原链，本核验未宣称已发布或已被下游消费。

