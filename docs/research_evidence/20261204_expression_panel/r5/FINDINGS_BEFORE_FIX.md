# R5 非施工复核：修复前裁决

## 结论

原 B `e3864b8c895fb6f5a1e7823973638481294a1d56efbd7ab83221380604adc1d1` 及原 C `9326352b4eaebe8a459a4d7defb669e732b35b9fbbd78f6981b43f464bbf8a63` 均存在原实现接受域内的可复取行为差异，当前不能采用。初轮 B 常规工况通过记录不删除、不改写，也不抵消后来的具体反例。

冻结依据见 `INDEPENDENT_FREEZE.md`。先完成该独立冻结，之后才读取候选实现。下述可变对象反例由 root 转交施工者发现，两个 C 反例由 root 提议；本席分别构造输入并以冻结 A 直接复算，不把提议或作者结论当测试预期。

## 已核普通路径

- 原始 `tests/test_expression_panel.py`：最初 15 通过、1 因缺官方调度器源码跳过；后来取得官方 `2026.11` 的 `interface.py`，核 Git blob `2df5679398681559754b74559aae5154630f1149`，原 A 和 B 各 16 项全通过。
- `run_001/RESULT.json`：固定 seed 20261203、30 币、337 小时、六表达式，436 个成对观察全相同：376 个完整输出、60 个原有异常。列、索引、dtype、值、浮点原始字节，以及 callback / peer / funding 的调用事件逐项比较。
- 原版先完整执行并保存输出，再执行 B；A 调纯计算 391 次，B 为 203 次。该分母包括大量必须失效的反例，不能拿这个比值代替固定重复负载性能结果。每个六式的 30 币重复路径，B 仅首币计算。
- 六个 B 单文件包 48,108–48,130 bytes，均低于 50,000；纯 points 一致；包内相同池两币调用纯计算计数 `[1, 0]`。
- 所有成功、原有异常、源文件快照及 SHA 留存；候选源码在本轮前后 SHA 稳定。

## 原 B：可变对象绕过深复制

原 core `_numbers` 使用 `to_numpy(dtype=float)`，会接受实现 `__float__` 的对象。独立复现把 P00 的 close 单元换成该对象，第一次输出与原数值帧逐字相同；同 clock 原位把对象内数值乘三：

| 实现 | 修改前 score | 修改后 score | 与原版修改后一致 |
|---|---:|---:|---|
| A | -0.021218081637945474 | 1.9363457550861636 | 是 |
| B e386 | -0.021218081637945474 | -0.021218081637945474 | 否；panel_long 也不同 |
| C 9326 | -0.021218081637945474 | 1.9363457550861636 | 是 |

原因是 `DataFrame.copy(deep=True)` 没有递归复制对象单元；缓存快照与 provider 留着同一个可变对象，`equals` 仍返回相同。该反例在冻结原 core 中被接受；未核现场是否使用这种单元，不能称现场已发生故障。

建议的最小修复是对不能证明单元不可变的帧直接沿原 `evaluate_panel` 执行，不额外拒绝原版输入。修复后仍需重核该具体反例、实际字符串路径以及改动影响的既定回归。

## 原 C：新增序列化要求改变原行为

1. **无关 peer attrs 不能 pickle。** 在其他币 DataFrame.attrs 放入 lambda。A 与 B 全输出 SHA 相同且成功，C 在计算前抛 `AttributeError: Can't get local object 'main.<locals>.<lambda>'`。原 core 不消费这项 attrs，也未声明它必须可 pickle。
2. **同规格两包加载后的 class identity。** 用真正的 renderer 生成两个相同规格 strategy 文件并以不同策略模块名正常载入同一进程；保留生成 core 的真实 sys.modules 注册。A 与 B 的第一个实例在第二包加载后继续给出完全相同输出；C 由首次成功变为 `PicklingError`，指出首实例 PanelSpec 与注册模块的同名 class 已不是同一个对象。renderer 的私有 core identity 不含 adapter，pickle 引入的 class identity 依赖使原来可工作的情形失败。

这两项只证明源码局部接受域回归；未核 Main 是否携带这类 attrs，或现场是否在同一进程并存同规格双包。

## 原件、复跑与边界

- `serialization_002/RESULT.json`：三反例的完整数据、错误类型/消息/栈、包 SHA 和大小；每次实际输出另存压缩 pickle。脚本 `check_serialization_boundaries.py` 使用普通 checkout 参数，无本机绝对路径。
- `serialization_001` 是复核脚本失败原件：初版使用 `patch.dict(sys.modules)` 恢复整个模块表，误删了生成 core 的注册。该轮不能用于认定 C 包故障；修正测试桩安装方式后，`serialization_002` 单独完成上述真实模块注册条件下的复现。
- 11 份原源码按冻结 Git blob 核同，见 `SOURCE_MANIFEST.json`；官方调度器另有来源 SHA。
- 本轮 Freqtrade 未安装，adapter 使用 `IStrategy.__init__` 基类桩；官方调度器测试仅执行原 AST。没有 SDK、S24、部署、生产或盈利 GO。

下一验点：等修复 adapter 新 SHA，绑定新文件后只对修复涉及的输入边界及既定必要覆盖复验。性能选择由 root 的冻结三臂实测与正确性结果共同裁决；本席不把 B 描述成已证快于 C。
