# 12 月 4 日 Mac mini 日常小修隔离复验

[事前冻结与反例条件](https://github.com/aba415319ming/quant-fabric/issues/233#issuecomment-7411318968)。同一份工单、同一有缺陷小函数，三席各自在隔离目录作答。起始 5/14，A（6.1 Sol High）、B（6.1 Terra High）、C（6.1 Terra xhigh）都是 14/14。题测窗口去重、科学重试、成交去重、未知实盘资格、有消费者时保留旧件。不涉及现场下单或更改配置。一个工单不能算整班通过，模型 token、实际账单和长期返工率未知。评测器 CPU 合计 0.102 秒、峰值 10112 KiB，见 scores.json。

在空目录解压 replay.zip，执行 `python3 eval.py baseline`、`python3 eval.py a`、`python3 eval.py b`、`python3 eval.py c`，逐项布尔输出。TASK.txt 和 eval.py 为原题和冻结裁判。压缩包 SHA256 `bac63215a858f0e08b94609a154bb75c74122f6886cb89ddfb7ed4e24f0b19ec`。分支库存原始比对 branches.json 的 SHA256 `d8104806c70b9bfc640c79b8ce1bf0bd312040c3549753db73992ae3503ab661`。基线 main 为 99c2123587610639e2b270c191db9df27be490b4。45 个分支排除 main 和 18 个开 PR 的头，余下 26 个中 21 个带独有提交，5 个是 main 的祖先。分支名及 Git 比对为候选证据，部署、定时和恢复消费者须核实后方可回收。直接删除数为 0。

同口径 [OpenAI Work / Codex Standard](https://learn.chatgpt.com/docs/pricing?codex-pricing-plans=individual) 单位价，6.1 Terra 为 6.2/6.1 Sol 的一半。默认建议只覆盖可独立验收的小修。此前台账研究吞吐、现场账、其他席施工仍在各自原项。