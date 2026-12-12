# GPT 16:49 JST 封存审计：原样揭示

原项：https://github.com/quant-fabric-labs/quant-fabric/issues/1269

本目录保存2026-12-12 16:49:38 JST冻结的独立审计原稿与原证据包；未把后续交叉意见改进原稿。
审计基线：3a381ea681d84b9b1b05f899d97cdea0bd8cba33。
取回以#1269揭示评论给出的完整提交SHA为准。此证据分支不替代main规则，不申请部署或作为生产采用。

- report.md：原UTF-8字节，28,762 bytes，14,322 Unicode字符（含空白）。
- evidence.zip：原ZIP字节，110,626 bytes；30个文件，包括报告、原件索引、隔离复跑脚本与候补补丁。不是30个独立实盘实验。
- MANIFEST.json：ZIP内同名原清单的原字节，记29个载荷文件；清单自身为第30个文件。
- SHA256SUMS：报告和ZIP的外层固定哈希。

## 取回与核验

已有授权的本仓库克隆中，可只fetch该证据分支；不checkout、不改现有工作副本：

```bash
git fetch origin refs/heads/evidence/gpt-20261212-1649
git rev-parse FETCH_HEAD
```

把输出与#1269的完整取回SHA比对。下列命令里的COMMIT替换为该固定SHA，输出目录须是单独新目录：

```bash
git show COMMIT:docs/audits/2026-12-12-gpt-1649/report.md > report.md
git show COMMIT:docs/audits/2026-12-12-gpt-1649/evidence.zip > evidence.zip
git show COMMIT:docs/audits/2026-12-12-gpt-1649/SHA256SUMS > SHA256SUMS
shasum -a 256 -c SHA256SUMS
unzip -q evidence.zip -d evidence
```

Linux也可用sha256sum -c。然后按MANIFEST.json验证全部载荷；独立复跑入口：
```bash
bash evidence/delivery_evidence/portable_replay.sh /absolute/path/to/readonly-quant-fabric
```
该脚本只从钉住的Git对象读取六份源，在独立临时目录运行，无网络、不读密钥、不改原仓或生产。
输入、预期、局部依赖替身与边界见包内delivery_evidence/README_REPLAY.md。
候补补丁只供非施工者复核；没有授予整PR、发布制品或节点采用GO。

后续更正和新增证据在#1269及原项追加。此目录是原封存原件，保持字节不变。
