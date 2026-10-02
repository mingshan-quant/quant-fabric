**GO：本次 R72 notification、pager 及限定部署工具技术复核通过，可由主线程部署以下精确版本。未发现剩余阻断缺陷。**

前次迁移、fixture probe、候选 SHA pin 缺陷已修复；receipt 检查已前置。原 flock、durable before-send intent、UNKNOWN/SENDING 禁止盲重试均保留。

独立离线重跑：**notice 19/19、pager 19/19、deployment 3/3 全通过**。审阅前后 hash 一致。

**精确 SHA-256**
| 文件 | SHA-256 |
|---|---|
| [consumer.py](/Users/dengmingshan/Documents/阿里云分布式量化项目组/.codex-work/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r72-recovery-20261002/source/runtime/hub/qf_knowledge_publication/consumer.py) | `c1d503c470fed478478ada41c47bef7e6a3a01fd0ffa878650d3ae6a3f79dab0` |
| [verify_drive_knowledge_scope.py](/Users/dengmingshan/Documents/阿里云分布式量化项目组/.codex-work/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r72-recovery-20261002/source/runtime/hub/verify_drive_knowledge_scope.py) | `cf518e0104b40b540ef10c32327095a9b84fac5d92e915e18422b522242092a3` |
| [deploy_r72_notice_fix.py](/Users/dengmingshan/Documents/阿里云分布式量化项目组/.codex-work/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r72-recovery-20261002/source/scripts/deploy_r72_notice_fix.py) | `2ef262f995cab3bc714b308c2df41f622fe873eb2369f5adf220e24a8c4d338f` |
| [test_knowledge_notice_episodes.py](/Users/dengmingshan/Documents/阿里云分布式量化项目组/.codex-work/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r72-recovery-20261002/source/tests/test_knowledge_notice_episodes.py) | `f0b03a592d27448907a6d003e461ef5be8e871ccd697c254ae4e38745f657f67` |
| [test_drive_scope_pagination.py](/Users/dengmingshan/Documents/阿里云分布式量化项目组/.codex-work/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r72-recovery-20261002/source/tests/test_drive_scope_pagination.py) | `a622fe86ed73b6473b82489dd3dbfe05d634ef0e5a68ac9262e01b6171fe8471` |
| [test_r72_deployment.py](/Users/dengmingshan/Documents/阿里云分布式量化项目组/.codex-work/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r72-recovery-20261002/source/tests/test_r72_deployment.py) | `f71abe8aaa3fe891884988646739b382b97ff02322b5a13671c916b1abc29181` |

验证解释器为 **Python 3.12.14**，未验证生产 3.11。未改文件、未执行生产路径、未访问网络或凭据、未外发。

此 GO **仅限上述版本的技术部署判断**，不表示已部署或自然周期已验收，不代 Hermes 历史 R13、canonical 或整个 Mission 接受。精确模型 ID 不可见。
