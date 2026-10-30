# Verdict: **GO**

**审查对象**

- reviewed commit：`58d05587fae85f1167224d7a97ad6b3aeb1fdd03`
- base：`32f63d41b54dcbc06da571a779de9ab911834ce9`
- risk：high

**审查方式**

- 只读提示内的帧，未调用工具，未连接 SSH、Drive 或 MCP，未写入任何文件。
- 没有执行环境，所有 SHA256 和 git blob 都**未重算**。只做了帧内一致性核对和字节数手算。
- 不继承 R6 或 A 的 GO。R6 和 A 的产物只作为 API 按 hash 消费的数据看待；API 自身的源码与测试逐行重审。

**GO 的范围**

本 GO 只针对 API1 源码：一个离线只读的历史 SOP 权威证据读取器。它不等于以下任何一项：

- 入口 step0 启用
- SOP 新头发布
- 运行时或业务采用
- 迁移 0/5
- 24h 观察开始

B_R1 的 B1、M1、L3 仍未修复，归 consumer2 处理。

## 一、帧内一致性核对

| 项 | 结果 |
|---|---|
| 改动集 | 6 项改动（4 修改＋2 新增）；1401＋2＝1403，等于 `source_tree.files`；非范围文件 1397，等于 1403−6 |
| `TEST_SOURCE_BINDING` | 前后 tree 同为 `1cc08512…`/1403，等于 subject；HEAD 为 58d0；porcelain 为空 |
| workflow 字节 | 2659→2893，差 234B。新增四行 37＋42＋76＋79＝234 ✓ |
| binding 字节 | 808→850，差 42B。三个键各加前缀 `historical_r6_`（14B×3），`v1`→`v2` 等长 ✓ |
| pointer 字节 | 66B，等于 canon 形式；`receipt_dir` 与 subject 一致；符合 `[a-z0-9][a-z0-9-]{7,63}` ✓ |
| `DOCS_ENTRY_VALIDATION` | 6500B 不变；workflow 的 pin 同步为 `c01e3eac…`/2893，与 check-00 的输出一致 |
| binding 期望键 | 11 键与 `expected_binding` 逐键、逐类型一致 |
| R6 回执五文件 hash | 与依赖帧的 after sha 一致：`e8d8…`、`3a2e…`、`a25a…`、`14be…`、`7f26…` |
| 1064B 原回执 | state、commit、tag、tag object、Drive ID、cold read 与 pointer 的 sha、`pointer_bytes` 856、业务三字段，均与代码常量一致 |
| 测试数 | 测试文件 157 行，含 19 个方法（14 迁移＋5 新增），与 check-18/19 的 `Ran 19` 一致；方法映射中各方法的断言计数与源码逐一吻合 |
| 20 项原始日志 | 字节数手算：check-01＝98＋29＝127、check-10＝99、check-13＝97、check-18＝138＋98＋29＝265，均与 `TEST_RECEIPT` 一致 |
| E2（远端 tag） | `ls-remote` 的 stdout 143B，tag 为 `61af4a20…`，peel 到 `1927a677…` ✓ |
| 首次迁移失败 | 失败点在 traceback 第 58 行 `for key,value in cases:`，与现源码第 58 行一致；现 tuple 已含 `('migration_deliveries_accepted',False)` |

## 二、类型化身份、状态与恢复核对（无阻断）

**身份**

- tag 链做了四重核对：commit 类型、tag 类型、ref 等于 tag object、`^{}` 等于 commit。
- SOP 与 R6 全部五个文件均从**固定 commit 1927 对象**读取，并做 SHA256 比对。
- 带有 `--no-replace-objects`。
- 子进程会剥离 `GIT_*`，并设置 `GIT_CONFIG_NOSYSTEM` 和 `GIT_CONFIG_GLOBAL=/dev/null`。
- binding 做精确键集和精确类型比对，`True` 不等于 `1`。

**状态**

- `entry_step0_complete`、`business_or_consumer_adoption`、`online_link_readback_verified` 是恒定字面量 `False`，没有任何代码路径能把它们变成 `True`。
- `header_publication_status` 按 phase 派生，已修复 B_R1-L1。
- 任何失败都走 `UNKNOWN_UNVERIFIED`，并且 `ok=False`。

**恢复**

- 纯读，无写面。
- 超时（5s）只调用一次，不重试，有测试 `tests/test_r53_sop_authority.py:139-144` 覆盖。

**未连接**

- `validate_current_entry.py` 未改动，且不含模块名，`tests:131-133` 有断言。
- 模块没有 `__main__`，也没有任何持久化输出。

**B_R1 处置复核**

| B_R1 项 | 处置 |
|---|---|
| L1 | 已修 |
| L2 | 环境变量向量已修（缺口见下文 L1） |
| E1 | 已补：20 项原始流、`TEST_RECEIPT`、`TEST_SOURCE_BINDING` 全部内联 |
| E2 | 已补 |
| L4 | 本 API 每次运行约 2.7s，不构成超时风险 |
| B1、M1、L3 | 本 PR 未触及，base 字节不变，未引入新回退 |

## 三、发现（均为非阻断）

**M1** `tools/r53_sop_authority.py:101`、`tests/test_r53_sop_authority.py:127`：phase 命名混淆了"历史回证"与"当前生效"

- **反例**：在 actual main 上，`inspect(ROOT)` 返回 `ok=True`、`authority_phase='GIT_SINGLE_CANONICAL_EFFECTIVE'`。同一棵树里，以下三处都说"候选、未生效"：
  - `SOP.md:3`：「未完成时仅为候选」
  - `AGENTS.md:3`：「Git为候选」
  - `DOCS_ENTRY_VALIDATION.json`：`OFFLINE_R53_CANDIDATE_NOT_EFFECTIVE`

  测试同时把这两种相反的状态锁定为预期。此外，即使 Drive 指针日后被改回，离线 API 仍会报 EFFECTIVE。目前没有消费者，所以不阻断。但 consumer2 如果直接采用这个字段，就会出现两个机器源互相矛盾。
- **最小修法**：把 phase 改名为 `HISTORICAL_RECEIPT_GIT_SINGLE_CANONICAL`，或者在输出中增加 `phase_basis:'OFFLINE_HISTORICAL_RECEIPT_NOT_LIVE_READBACK'`。consumer2 接入前，必须先与入口 phase 对平。

**M2** `tools/r53_sop_authority.py:82-84`：R6 subject 只比对了 hash，没有绑定到固定 SOP blob

- **反例**：R6 审查的是 `fe52b78`，固定版本是 merge `1927`。如果合并时解决冲突改动了 SOP.md，或者 R6 subject 中 SOP.md 的 after sha 不等于 `dc16ae…`，`inspect` 仍会返回 EFFECTIVE，并附带 R6 GO。读者会误以为固定 SOP 本身经过了 GO 审查。R6 的 `INPUT_SOURCES.json` 只按引用提供，我无法证实或排除这种情况。
- **最小修法**：
  1. 解析 subject，要求 `reviewed_commit=='fe52b78…'`，且 `changes['SOP.md'].after.sha256==R53_FIXED_SOP_SHA`（如果 SOP 不在 changes 中，则核对 base 版本）。
  2. 用 `git diff --quiet fe52b78 1927 -- SOP.md` 或 `git rev-parse 1927^2` 绑定 merge 关系。
  3. 要求 cold read 的 `reviewed_source_commit` 也一致。
  4. 补一条负例测试。

**L1** `tools/r53_sop_authority.py:58`、`tests:114`：gitfile 重定向能绕过"本克隆"检查，且测试名过度声称

- **反例**：取一个不含 `.git` 的 archive，在里面放一个 `.git` 文件，内容为 `gitdir: /另一完整克隆/.git`。此时 `--show-toplevel` 仍等于 root，tag 链从外部仓库读出，结果 `ok=True`。内容仍受 SHA 约束，所以影响仅限于"本克隆含 tag"这一属性。
- **最小修法**：要求 `rev-parse --absolute-git-dir` 等于 `root/.git`，并且它是真实目录。或者把测试名和 docstring 收窄为"仅环境变量向量"。

**L2** `tools/r53_sop_authority.py:45-49,60-64`、`tests:28,55-62`：所有失败共用同一个 issue 字符串，这些字段检查实际不可达

- **反例**：原回执已被 1064B 的 hash 钉死，所以任何字段变异都会先被 hash 检查拦下。删掉第 45–49 行和第 60–64 行后，19 项测试仍然全部通过，测试证明不了这些检查存在。
- **最小修法**：输出内部原因码（例如 `evidence_reason`），并在每个测试中断言具体原因。或者明确删除这些冗余检查。

**L3** `tools/r53_sop_authority.py:112` 与 `:50`：回执被读取两次，解析和 hash 用的不是同一份字节

- **反例**：如果两次读取之间文件被替换，被解析的 dict 就不等于被 hash 的字节。由于所有被消费的字段都被常量钉死，目前不会得出错误结论。
- **最小修法**：只读一次，先算 hash，再解析同一份字节。

**L4** `tools/r53_sop_authority.py:104,115`：深层嵌套 JSON 可能直接抛出 traceback

- **反例**：在 2048B 上限内写入约 1024 层嵌套的 `[[[…]]]` 作为回执或 binding。Python 3.11 的 json 会抛出 `RecursionError`，而它不在两处 except 中，结果是 traceback，与测试名 "refuses_without_traceback" 不符。这仍是失败关闭，不会误放行；3.12 及以上取决于 C 递归上限，我未实测。
- **最小修法**：两处 except 都加上 `RecursionError`。

**L5** `tests:26,131`：测试用 locale 编码读写文件，另有无用 import

- **反例**：在 `LANG=ja_JP.eucJP` 下，`write_text` 写出非 UTF-8 字节，`tests:102-105` 会误报失败（失败关闭，属于噪声）。另外 `tests:3` 导入的 `ast` 和 `hashlib` 未使用。
- **最小修法**：改用 `write_bytes(x.encode('utf-8'))` 和 `read_text(encoding='utf-8')`，删掉无用 import。

**L6** `tests:131-133`："未连接"只针对 validator 一个文件做了断言

- **反例**：如果 `tools/r53_status_projection.py` 导入了本模块，测试仍然通过，但 API 已经连接到一个消费者。
- **最小修法**：扫描全部跟踪的 `*.py`（排除本测试），断言没有 `r53_sop_authority` 的 import 或 `spec_from_file_location` 引用。

**L7** `.github/workflows/entry-contract.yml:63-64`：平台 CI 未实跑

- **反例**：所有证据都来自本地 macOS（BSD time），平台 CI 没有运行过。如果 ubuntu-24.04 runner 上没有 `/usr/bin/time`，会以 exit 127 失败（失败关闭）。`pull_request` 的 checkout 在 `fetch-depth: 0` 下是否带上附注 tag，也只有 ls-remote 作为间接证据。
- **最小修法**：改用 bash 内建的 `time -p`。首次 PR CI 的原始日志须留存，作为采用前取证。

## 四、未审与不认证

- **Full-B 迁移声明**：87723a4 上 54 方法的保留、14 方法 normalized AST 全等、40 方法延后，这些依据的原文件不在帧内。本 GO 不认证这项迁移映射，只认证 58d0 上 19 个测试的现文。映射清单的内部计数（14＋40＝54、各方法断言数）是自洽的。
- **R6 主题与 A 的 final**：R6 的 `INPUT_SOURCES.json` 和 A 的 `final.md` 只按引用提供，本次未审，与 M2 相关。
- **其他消费者**：base 中是否还有其他读取 binding v1 键名的消费者，没有全树可查。check-00 和 check-01 都通过，作为旁证。

## 本次可能漏检/误报/建议新增检查

**可能漏检**

- 未重算任何 hash，所有核对都基于帧内声明。
- 我无法确认 R6 subject 中 SOP.md 的 after sha 等于 `dc16ae…`（M2）。如果不等，M2 应升级为阻断。
- 未见全树，不能排除 base 中有 binding v1 的读取者，也不能排除有其他模块 import 本 API。
- 未见平台 CI，GNU time 和 tag 的抓取行为未实证。

**可能误报**

- M1：如果团队约定 `authority_phase` 只表示"历史回证 phase"，可降为 L。
- L4：3.12 上未必能复现。
- L7 中 GNU time 的问题：如果 runner 镜像已预装 `time`，则撤回。

**建议新增检查**

1. 把 R6 subject 中的 SOP 字节和 reviewed commit 与 1927 绑定（M2）。
2. 输出原因码，并逐个断言（L2）。
3. 校验 `absolute-git-dir` 必须是 `root/.git` 的真实目录（L1）。
4. 全仓扫描，断言没有本模块的 import（L6）。
5. 在 except 中补上 `RecursionError`，并加一条深嵌套 JSON 负例（L4）。
6. 首次 PR 平台 CI 原始日志入档，并比对两次 `-v` 的耗时（L7）。

INPUT_SOURCES.json SHA256: 87e2bd46c5041ab71cef2406827659636eaab81af839e43843a6214e5e25c081
Blockers: 0