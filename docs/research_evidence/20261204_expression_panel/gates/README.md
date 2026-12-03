# S24 外等待与启用边界：离线原件审计

本目录仅是研究证据与源码探针；不接现场、不读密钥、不提交订单。Main/共享 SOP 未改。

## 原头等待门探针

在 repo 根目录运行（被测文件需匹配 `9dccc67eb6a1c9c239f5603a0ecebe6059c5237e` 的 manifest blob）：

```bash
python docs/research_evidence/20261204_expression_panel/gates/reproduce_wait_branches.py --source-root .
```

`--source-root` 指向源码 checkout，探针从自身所在目录读取 `SOURCE_MANIFEST.json`。所执行的原函数文件若已经变化，会在执行前失败，不把不同头混为同一次检验。无需在证据目录复制 repo 原码。本地有 `original/` 副本时可省参数；发布包不包含该副本。

结果见 `REPRO_OUTPUT.json`，逐门结论、所防故障、最小改法与归属见 `S24_WAIT_AUDIT.md`，初始独立冻结见 `INDEPENDENT_FREEZE.md`。资源数字全为显式 synthetic fixture，不能解释为现场测得峰值。

## 新头单切片探针

对 `8ccb1c4488a1134a65416fb9d01243bf646f9c06` checkout，在 repo 根运行：

```bash
python docs/research_evidence/20261204_expression_panel/gates/reproduce_activation_boundary.py --source-root .
```

该脚本读取 `NEWHEAD_MANIFEST.json`，原样抽取 WireJournal 与受保护 marker 读取函数，仅使用临时 SQLite 和假 vendor。环境选择/订单号语法使用明确 fixture，不是 Root/Worker 端到端验收。结果见 `ACTIVATION_REPRO_OUTPUT.json`，源码先验冻结与差额结论分别见 `NEWHEAD_SINGLE_SLICE_FREEZE.md`、`NEWHEAD_SINGLE_SLICE_AUDIT.md`。

两份 manifest 对应不同头；分别在对应 checkout 运行，勿为通过检验改 manifest pin。除源码本身保持相同 blob 的情况，不能用新头代替原头作证。

## c078 当前头差额复验

当前单切片已另锁 `c07843715acecfa5d5eaa86171b84d828f08f35b`，没有沿用 8ccb 的源 pin 或旧 GO。在该 checkout 根目录运行：

```bash
python docs/research_evidence/20261204_expression_panel/gates/reproduce_activation_boundary.py --source-root . --manifest docs/research_evidence/20261204_expression_panel/gates/CURRENTHEAD_MANIFEST.json
```

独立冻结、差额、结果和限定结论见 `CURRENTHEAD_INDEPENDENT_FREEZE.md`、`CURRENTHEAD_COMPARE.json`、`CURRENTHEAD_REPRO_OUTPUT.json`、`CURRENTHEAD_AUDIT.md`。证据包不包含 `currenthead/` 源码副本。
