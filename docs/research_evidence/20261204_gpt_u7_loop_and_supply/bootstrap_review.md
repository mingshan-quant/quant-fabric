# reproduce.py 交付入口独立复核

结论：**GO，限本次冻结入口与实际 snapshot-cache 输入的离线复跑。Git对象模式未实跑，保未验。** 未复跑四臂经济实验、未调用生产或网络接口。

被审入口：`u7/publish/docs/research_evidence/20261204_gpt_u7_loop_and_supply/reproduce.py`。
入口 SHA-256：`33f66c516b2b5c19272f92db690a3fa25c342edbd70b48b282e25a2ffd592677`。
审者未编写/修改此入口；只读代码与冻结源后独立执行一次。

## 独立执行

```bash
python u7/publish/docs/research_evidence/20261204_gpt_u7_loop_and_supply/reproduce.py --snapshot-cache /workspace/scratch/48ad96244375/u7
```

本次输出 `/tmp/qf-u7-replay-igfiopo1`，输入/运行收据在 `u7/bootstrap_review_receipt.json`。总exit=0，stderr为空。

| 子脚本 | exit | wall秒 | child CPU秒 | 累计child peak RSS KiB |
|---|---:|---:|---:|---:|
| prompt/repro.py | 0 | 0.046782644 | 0.046344 | 11648 |
| fourarm/repro.py | 0 | 0.317848740 | 1.215353 | 31880 |
| pr1065/reproduce_witnesses.py | 0 | 0.060802555 | 0.060383 | 31880 |

整个入口独立测得wall=0.510161994秒、child CPU=1.404272秒、累计child peak RSS=31880 KiB。RSS是进程子任务累计高水位，不是逐脚本独立峰值；这些均为离线判别复跑成本，不是四臂经济实验成本。

输出核同：

| 输出 | SHA-256 | 与冻结输出 |
|---|---|---|
| prompt/COUNTEREXAMPLES.json | `710b51ad8c56cd74e8e9fc7ba95950609d7e4507e807c329699d03e6afec9593` | 相同 |
| fourarm/RESULT.json | `c8747da3864c2b024947d34ba26b5624cc9659f57d6fa970df34f1b6950d7e45` | 相同 |

PR1065脚本已核其8份冻结源码blob与反例断言，exit0；入口没有把其stdout另作固定输出SHA比较，此项只报断言复跑通过。

## 路径、保原件与范围

- 默认仓库路径 `ROOT.parents[2]` 对 `repo/docs/research_evidence/任务目录` 正确指向repo。
- 默认新建临时目录；显式 `--output` 使用 `exist_ok=False`，已存在目标会失败，不覆盖旧输出。脚本没有删除、清理、Git写入或网络调用。
- 本次清单所有冻结相对路径均位于目标子目录内，无绝对源路径或 `..`。Git调用采用参数列表，无shell字符串执行。
- 主源与PR1065源逐blob核同；仅允许已知多出的一个结尾换行在临时恢复字节中归一化，原cache未修改。
- 独立包装器在运行前后对交付目录及使用的源码/公开缓存共65份文件逐SHA比较，全部不变。子脚本只向新临时副本落输出；没有把原源码副本再塞入发布目录。
- 两份metrics恢复后由四臂脚本核#1042原SHA，最终冻结RESULT再次核同。没有把576行旧数据改称新增就绪产量。

## 有限缺口

`snapshot-cache`分支读取 `pr1042_evidence.json` 时未单独核其固定Git blob；该文件内被消费的URL/SHA受到真实ZIP和冻结结果双重约束，但未消费的HTTP时间等provenance元数据不受入口的字节一致检查。因此本GO仅覆盖当前已用快照和输出，不能推广为“任意cache中的整份#1042来源元数据均已核同”。若后续入口要宣称整份来源原件验证，最小改法是为该JSON补固定blob校验并沿现有单换行归一化；无需重做经济实验。

Git对象路径在代码中按固定blob或完整#1042提交读取，静态未见写操作；本容器未实跑其对象可达性/恢复，明确**未验**，不以snapshot成功代替。

## 差额复核：#1042来源整件blob校验

结论：**GO，初审唯一的来源整件未校验缺口已关闭。** 保留以上初审原文；本节仅覆盖入口读取#1042 evidence.json的三行差额，不另作全面重跑或经济实验。

新入口SHA-256：`03dacb7585c5b486d4959357de083c3465abce9ac1411450ffc79c571ebf886a`。

已独立核到：

- 新入口统一调用 `get_blob("40a1341ab8b184509690e832c91ccd2cc456d742", Path("fourarm/originals/pr1042_evidence.json"))`，cache与Git对象分支都受同一固定blob校验，随后只向临时副本写入。
- 原cache为13,490字节，其原样blob为 `4afc1e30148e33089b1e957a1b67b9f73167c41b`；仅移除追加的一个结尾换行后，blob精确为原#1042冻结件 `40a1341ab8b184509690e832c91ccd2cc456d742`。没有修改cache原件。
- 审查时仅将新读取段在内存中逆替换为初审旧读取段，重建脚本SHA精确等于初审 `33f66c516b2b5c19272f92db690a3fa25c342edbd70b48b282e25a2ffd592677`，证明无夹带其他入口改动。
- `get_blob` 对既不原样匹配、也不在只移除一个结尾换行后匹配的输入抛错；未消费的HTTP时间等元数据现在也归入整件字节验证。

本次没有重新执行整个入口；沿用初审未变部分实跑证据。root报告新入口复跑通过属施工方回执，不冒本席另一次全链实跑。Git对象模式在本席仍**未实跑**。
