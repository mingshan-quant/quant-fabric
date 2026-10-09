# RETURN_TO_CLOUD / R5-TIMEOUT-001
本包供Main单次入仓后排队给原Cloud，不打断其当前cost-liveconsumer任务。
本次仅整理既有证据，未执行新探针、访问Hub、写MainGit、调用模型或发布生产。

## 固定目标
- R5 payload：cd79bc9b6f320f9fe8d5c4ddaa5964083fd17795
- R5 metadata：efac44a5b6f4736ba03459175630acc1eb7fb913
- namespace：evidence/governance-send-once-r5-20261009
- manifest：42118813c10952c99c445bdefa453317091514577b3b2ef072ebf2c740110ab7
- REPORT原件：71bfbe1487d0adcf58ec8e0691a3075a79861b15500980f1a968a1b8add6e239
- RESULTS原件：9d508f8b63daf6db4f8c2103153ad6b7af9cdb1805dca6365aa9c5f0396f9c20

## 唯一代码返修
R5 runtime/sdk_once_policy.py 的 RequestTimeoutBinding.narrow_client，第80-81行要求SDK.timeout为httpx.Timeout。
实际Hermes/OpenAI将合法显式provider/model timeout保留为float，导致较小值无法使用。
A：provider.request_timeout_seconds=120，model不设置；构造成功，narrow_client报timeout_client_shape。
B：provider.request_timeout_seconds=240，model.deepseek-flash.timeout_seconds=90；真实SDK及_client_kwargs均为float90.0，报同错。
两份case原始结果完整附带，均没有到达wire。不得把它们改写成网络失败、费用不足或成功防护。

## 最小复验方法
1. 按manifest核本包和固定Cloud R5闭包，不从当前分支浮动读取候选。
2. 读取两份case及installed身份；必要时用probes内原已执行脚本理解fixture、bwrap私有HOME和调用次序。这些是历史探针原件，不是新增探针或执行授权；不要直接启动整个旧launcher，也不要碰真实业务--inspect-request。
3. 在原适用隔离harness中用上面A/B配置，实际构造AIAgent→policy.apply→RequestTimeoutBinding.narrow_client；读取SDK.timeout及_client_kwargs.timeout类型，之后核最终HTTPX四项值不扩大原配置。
4. 修复应兼容安装SDK的合法有限正scalar并保留四项Timeout对象行为，不接受bool、NaN、无穷或错误形状；保持provider/model优先级和420上界。不得通过删除较小配置、提高超时、改生产config或放松漂移拒绝来通过。
5. 对改变的归一逻辑做适用正反例，保留冲突、config/env/client漂移、stream/nonstream及重建检查；R4未改的单预留/截断/零重试范围复用，不重跑全库。
6. 原成本消费者写面仍由当前Cloud turn处理；本项作为之后的有界费用候选返修，Main负责现场验证与接收，不与其竞争改同文件。

## 版本边界必须重新判断
现有实证仅适用于Hermes0.21.5/f97608f178d1ffeca59860195ab7da295f7c8e5f、
Python3.11.15、SQLite3.53.1、OpenAI2.24.0、HTTPX0.28.1、httpcore1.0.9、python-dotenv1.2.2。
**0.21.6未验。Owner/Main已说明主生产即将迁入0.21.6；本包不能沿旧pin给新生产签GO。**
修方应先核Main给出的迁移后实际安装身份及受影响timeout/client机制；旧source pin不匹配必须准确保留差异，不能自动更新白名单或把0.21.5结果冒作新版本资格。
源码修复可在原Cloud离线推进；真实新安装兼容需按实际版本做限定独验。生产已迁新版本时，不为复验旧包恢复或修改健康生产。

## 已通过范围与探针纠正
必要wire对照在WIRE_COMPARISON.json，明确是从原native结果提取，附原文件身份。
默认stream及当前kwargs重建为30/420/420/30秒；nonstream为420/420/420/420秒。
nonstream原总pass=false系探针误要求stream显式false；原wire校验已通过且SDK省略该字段，原件不改。
env-drift首次探针顺序错误及r2准确拒绝均保留原索引，不作为本次Cloud返修。
本包两项小值失败是真缺陷，不能以上述探针纠正消掉。

## R4复用与不可扩权
固定Git：12df35fd6d0fbf9a110e793e627771dce056a12b
路径：evidence/governance-installed-transport-20261009/
R4_REFERENCE.json列出实际git show读回的报告、结果、安装身份及九项launcher原件hash；无需再次复制整组R4。
R4的600/1800原失败保留；旧未知费用、1.60 HELD、2.17未批准不变。
本包不含新批准，不填未来amended_owner/reviewed_send_qualification pin，不签Hermes业务结果或Registry。

## 接收与下一动作
- Main：核本包manifest，单次提交原适用分支，保留具体commit，待原Cloud当前cost-liveconsumer自然检查点后排队。
- 原Cloud：只修合法scalar兼容及受影响范围，交固定新候选、差异和限定测试；不要把本包当生产0.21.6采用令。
- Main/适用独立者：按届时真实安装版本验证与裁决。
本整理完成不声称Cloud已领取、Git已推送、Google已发布或治理额度已放行。

