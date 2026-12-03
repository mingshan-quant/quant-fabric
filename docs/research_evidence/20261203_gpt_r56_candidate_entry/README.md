# R56：已准备候选为什么尚未被选用

冻结工程头：`b603b7bd79ad27c782199856fa50341de6b62607`。

结论：Main 16:32 JST 报告 c845d913 已有正式 LIVE 准入回执及 PREPARED，但未启动；原 selector 在 LIVE 有仓时会在扫描候选前早退。粗筛晋级、开发最小额资格、保护准入、准备、选用、自然信号和订单分别取证。本目录不宣称已直接读取 Hub 机器原件或完成带仓生产采用。

## 文件

- [candidate_independent.md](candidate_independent.md)：先于本轮现场/别席评论写定的独判，原字节保留。SHA256：`1db3422d627879a8ae6e333a2e6b44e7ea3099e21f1bbcebee302b0c22a657cb`。
- [candidate_findings.md](candidate_findings.md)：各段状态、原帖链接、尚缺原件及对新主路的范围说明。
- [source_manifest.json](source_manifest.json)：实际读过的19份冻结 Git 原文件，含 Git blob 和原字节数。
- [probe_result.json](probe_result.json)：下面可移植入口的包装验证输出。
- [run_probe.py](../../../tests/source_fixtures/r56_candidate_entry/run_probe.py)：无第三方依赖的 Python 标准库入口。

脚本链接以仓库根为基准可从 `tests/source_fixtures/r56_candidate_entry/run_probe.py` 打开；运行不依赖任何先前 R55/R56 临时目录、此前会话文件或 SDK。

## 复跑

从本提交的仓库根运行，`--main-root` 指向冻结工程头的检出目录：

```bash
python tests/source_fixtures/r56_candidate_entry/run_probe.py \
  --main-root /path/to/quant-fabric-at-b603b7bd \
  --output docs/research_evidence/20261203_gpt_r56_candidate_entry/probe_result.json
```

只读 `--main-root/executor/native_test_rotation.py`。不会导入该检出中的生产模块，不读取账户、钥、生产库或网络。临时状态在系统临时目录内创建并自动清除。输出路径可省略，此时只输出 JSON。

执行前同时校验：

|身份|固定值|
|---|---|
|Git blob SHA-1|`1de3dd5a9bc8b69f07dd3d4b5f17f66e55a29555`|
|文件 SHA256|`0a1a9607c7e48cc4b82a5906747ac54a34a6ca70573e398a1871bd679b3bd0e3`|
|文件字节数|52004|

脚本验证的是这些原文件字节；不会以目录名或 Git 当前分支名替代内容身份。变更后的 selector 不接受本结论，必须另取差额。

## 实际验证范围

执行未修改的 `due`、`consider`、`_consider_held_test`、`rank_evidence` 等 AST 函数；生产导入替换为无副作用占位，以合成持仓和原轮换时钟观察控制流。

结果：有仓 LIVE 在到期前、到期后且已3平仓两种条件均返回 None，候选扫描0次；已空仓的30币包在未满足轮换触发时亦0次。原排序先看证据，因此“新发布”不必排首。排序夹具不是三份真实候选的独立重算。

这是**原源码分支判别**，不是 SDK 全链验证、现场装机证明、实际 c845 包资格重算、真实交易或收益证据。可移植包装在同一固定源上执行成功只证入口可复跑，不新增研究发现，也未重复 R55 的39/20。

## 后续路线

根席已采用固定策略类读取验签规则数据、每币净目标和原单写者为主路；双退出栈保留备用。见 [Claude16:57](https://github.com/aba415319ming/quant-fabric/issues/949#issuecomment-7371649337) 与 [原审4切片](https://github.com/aba415319ming/quant-fabric/issues/233#issuecomment-7371670538)。

新主路尚待实际消费者与原生验证，不改变本目录对 b603b7 的结论；也不以本探针阻塞该施工。
