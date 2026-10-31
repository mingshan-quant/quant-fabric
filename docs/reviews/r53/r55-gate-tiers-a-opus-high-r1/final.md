# Verdict: **GO**

## 审查范围与依据

本轮按限定范围复审，只看三项：

- 剩余阻断项 R1-B1 的判定顺序修正。
- 它的三条负例路径和组合测试。
- 直接相关接口：`classify_changes` 中归档豁免、证据前缀、删除降级三者的先后关系。

其他未改动的 A1 模块沿用上一轮 high 审查结论，本轮不重审，也不涉及 A2 激活。

使用的输入：
- 审查对象 commit `4af8e96a3103cabf4cb5e4ee42f16ab926bfa57b`，基线 `8cabb2d9…`，subject 的 risk 为 high。
- 五个变更文件的完整 after 源码与 git unified diff。
- 依赖文件：`r53-review-receipt.yml`、`AGENTS.md`、`SOP.md`、`ROLES_SCOREBOARD.md`、`PIPELINE.md`、`test_r53_review_render_v2.py`。
- check-00 至 check-11 原始日志，以及 `TEST_SOURCE_BINDING.json`。后者记录测试前后 HEAD 一致、树 hash 一致、工作区无未跟踪文件。

本轮由 claude-opus-5-5 执行，请求档位为 high；实际生效的 effort 无平台证明。

### R1-B1 修正核对：已解决

位置在 `tools/r53_review_receipt_gate.py:459-463`。当前顺序如下：

```
459 if tier=='ci_only'and row['before']is not None and path not in(POINTER_PATH,'docs/DOCS_ENTRY_VALIDATION.json'):
460  archived=any(...)
461  if path.startswith(('docs/reviews/','docs/archive/','tests/fixtures/','tests/source_fixtures/')):tier='high'
462  elif row['after']is None and archived:pass
463  elif row['after']is None:tier='ordinary'
```

这与上一轮给出的最小修法逐字一致：证据前缀判断在前，同 blob 归档豁免只对其他 ci_only 文档生效。用上一轮的反例逐一推演：

| 反例 | 删除行 | 新增行 | 合计 |
|---|---|---|---|
| 1. `docs/archive/entry-pre-r53-9a8a0d9e/docs/ENTRY_SOURCE_INDEX.json` 原样移到另一个 archive 路径 | 命中 `:461` → high | `path_tier` 判 ci_only | **high** |
| 2. 旧回执 `docs/reviews/r53/mini-loop-…/final.md` 移入 `docs/archive/` | `:461` → high | ci_only | **high** |
| 3. `tests/fixtures/x.json` 移入 `docs/archive/` | `:461` → high | ci_only | **high** |
| 正向对照：`docs/plain.md` 原样移入 archive | 不在证据前缀，`archived`=True → ci_only | ci_only | ci_only（保留 Owner 允许的 archive move） |
| 对照：`docs/plain.md` 直接删除、无归档 | `:463` → ordinary | — | ordinary |

已有证据文件的修改，也会在 `:461` 判为 high，符合上一轮修法的第一步。

### 测试有效性核对：能区分新旧顺序

相关测试在 `tests/test_r55_review_tiers_a.py:69-77`。

- `:69-74` 的循环对三条真实历史路径各做三件事：修改、删除、原样移入 `docs/archive/moved-*`。三种情况都断言 high。
- 旧顺序下这些用例会失败，所以它们是真回归测试，不是空测。理由如下：
  - `:73` 先写入 `'original archive move\n'`，再原样移动。
  - 因此删除行的 `before` 与新增行的 `after` 在 mode、git_blob、bytes、sha256 上完全相同，`archived` 确实为 True。
  - 旧顺序会走 `pass`，结果是 ci_only，与断言的 high 不符。
- 三个新增路径 `moved-ENTRY_SOURCE_INDEX.json`、`moved-final.md`、`moved-x.json` 互不冲突，跨轮次的累积状态不影响判定。
- `:76`、`:77` 的两条对照用例保证修正没有把普通文档的合法归档一并收紧。
- 原始日志 check-02 和 check-03 在本 HEAD 上，以正常模式和 `-O` 模式各跑 10 个用例，全部 OK。
  - 由于 `-O` 也通过，测试不依赖 `assert` 语句。
  - check-00 和 check-01 中旧的 48 个用例、check-04 和 check-05 中 render 的 13 个用例都未回归。
- CI 接入：`.github/workflows/entry-contract.yml` 增加了路径触发，并以 `-I -B -S` 和 `-I -B -O -S` 两种参数运行新测试。

### 本 PR 自身的分级

本 PR 中，`tools/r53_review_` 和 `.github/` 下的改动判 high，`tests/test_r55_…` 默认判 high，pointer 和 DOCS_ENTRY_VALIDATION 判 ci_only。合计为 high，与 subject 的 risk 及 Opus 5.5·high 要求一致。

pointer 指向 `docs/reviews/r53/r55-gate-tiers-a-opus-high-r1`，与 subject 的 `receipt_dir` 相同。

## 非阻断发现

**N1 — 测试只断言合计风险**
- 位置：`tests/test_r55_review_tiers_a.py:71,72,74`。
- 问题：三处只断言 `classify_changes(...)['risk']=='high'`。目前每次只有一行能产生 high，所以测试有效。但以后如果新增行也被判为 high（例如修改了 archive 新增文件的规则），删除行的证据前缀规则即使退化，这些测试也发现不了。
- 最小修法：增加两个断言：
  - `self.assertEqual(r['paths'][path],'high')`
  - `self.assertEqual(r['paths']['docs/archive/moved-'+Path(path).name],'ci_only')`

**N2 — 末尾的降级覆盖可以绕过证据前缀规则（仅理论可达）**
- 位置：`tools/r53_review_receipt_gate.py:470`。
- 问题：`unused_python_deletion` 在最后执行，会把 tier 不为 ci_only 的删除行降为 ci_only。对 `tests/fixtures/*.py` 或 `docs/archive/*.py` 这类只有声明的模块，被删除时可以被降为 ci_only，从而绕开 `:461` 的意图。
- 现实可达性：真实仓库中存在 `.yml`、`.sh` 等不在白名单内的扩展名，也有大量带 import 的 `.py`，`:441-442` 会让该函数返回 False，所以实际不可达。此逻辑也不是本次改动引入的。
- 建议在 A2 处理：在 `:470` 增加条件 `and not path.startswith(<四个证据前缀>)`，并补一条合成负例。

**N3 — 已声明的未完成项（不计为本次阻断）**
- 证据前缀的大小写折叠冲突，例如 `Docs/Reviews/…`。
- 历史遗留回执的准入。
- `r53-review-receipt.yml` 仍由外部冻结的 fce 检查器执行旧的 `verify`，尚未切换到 `verify-tiers`，control 和 pin 也未同步。

Owner 原文和处置说明都已把这几项列为 A2 未完成。本 GO 不表示这些项已解决，也不表示策略或业务已启用。

## 放行条件说明

本 GO 只覆盖 R1-B1 的修正及其直接测试。合并前仍需取得精确 HEAD 上 GitHub CI 的原始通过日志。本次输入只有本机冻结副本上的原始日志，GitHub 托管 CI 的日志不在其中。

## 本次可能漏检/误报/建议新增检查

- **可能漏检**：
  - 未逐字节重审未改动的 A1 模块，沿用上一轮 high 结论。
  - 未独立计算 `INPUT_SOURCES.json` 的 hash，下方尾行使用 Main 提供的值，由冻结检查器负责绑定。
  - `check-06` 和 `check-07` 的字节与 hash 完全相同，这对耗时 0.000s 的确定性输出是合理的，但我无法从日志本身区分两次独立运行。
- **可能误报**：N2 在真实仓库中实际不可达，标为非阻断。如果 Main 能证明 A2 会整体替换该函数，N2 可以撤回。
- **建议新增检查**：
  - 按 N1 增加逐行断言。
  - 按 N2 增加证据前缀下 `.py` 删除不得被降级的负例。
  - 在固定反例集中加入"证据或回执文件以同 blob 归档移动"这一条，以后每月重测召回时覆盖本次的 B1 类缺陷。

INPUT_SOURCES.json SHA256: 07047032f8e3eb26eab8b4ec6bcece63c8f9796b89e55c598fa7cfb05a48215f
Blockers: 0