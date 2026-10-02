# 回归原始状态与纠正

首次新增离线测试有NameError(first)，原因是Builder把原测试尾部三条断言放入新测试。保留该失败，不归因Git或生产。随后移回原测试，定向分支切换测试通过；完整24项通过，5项原安装器功能恢复通过。生产代码只新增临时delivery_refspec及相应fetch替换，原固定提交/manifest/谱系/托管边界不变。独立技术复核另附原件，不自签Hermes正式接受。

后续独立复核实际复现原安装器在receipt写出后失败、代码恢复而receipt陈旧的缺口。新增/2四目标恢复journal和唯一安装attempt身份；旧/1保留读取兼容。新测试首个runner fixture漏了两项强制非生产/非经济标志，原consumer正确拒绝；补齐fixture后7项测试通过，涵盖换源码与同源码重装、普通异常与硬中断恢复。此测试错误也保留于本轮原生会话，不算生产缺陷或已独验。当前对应原始日志cache-ref-install-tests-builder-r2.raw.log，独立复验另附。
