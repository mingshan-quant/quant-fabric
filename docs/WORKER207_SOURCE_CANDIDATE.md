# Worker207源码候选与原件映射

本分支只补Git源码来源。原Mission、任务、账、期限及T_run保持；没有安装、签发、切换运行版本、重跑研究或启用真钱。`1.1.23.207`是本批候选源码身份，不能据此判断当前工蜂已加载207。

来源是Main已决定的`composition207-Main-decided-r1/package-source`和同批三叶`hub-source-pair`。353个包内原件逐一按原清单核完整大小/摘要，原[353项清单](../evidence/worker207-source-inventory.original.json)保持原字节：67599B，SHA256 `9313b040f42738cba46474c0f734f74598e2eec693129cd32b263c439306f4a2`。构建输入、作者检查和本地输出只留文件身份与证据范围，未将作者检查升级为独立采用。

[逐叶来源与处置](../evidence/worker207-source-provenance.json)将333项合法文本输入映射到既有`runtime/worker/`，保留包内相对模块布局。相对main `002783159873a60dfb8be211c36e548c97f9c549`，Worker新增308、更新4、原字节相同21；三Hub源码映射到既有`runtime/hub/`（更新1、新增2）。没有另建`versions/207`或第二套执行树，不删除本清单以外的既有文件，不删除在途恢复材料。旧源码保留在Git祖先。

20项不复制：两个压缩/二进制载荷、公开CA信任锚（保留既有*.pem忽略）、机器绑定/安装策略、旧安装与运行验收回证、外部Owner/SOP/scope原件，以及未能按固定占位符模式确认的旧模板。353项清单只记录文件摘要，不包含令牌值或令牌值完整摘要。被排除原件继续保存在原授权存储，本PR不删除或替换；现有Git同名旧文件不因此自动清除。模板只做无值统计：敏感键1项，与Git现有同模板整字节/字段相同；固定占位符分类未确认，公开CID比对为`NO_KNOWN_MATCH`，均不能据此证明真实密钥或已暴露。本次不复制/改写该模板，不擅自轮换。

## 确定性Source检查

```sh
python3 --version
python3 -I -B tools/validate_worker_source_candidate.py
python3 -I -B tests/test_worker_source_contract.py -v
```

检查只核原353项覆盖、333项canonical映射、三Hub叶大小/摘要、文件类型/固定排除项和Python文本编译，并运行固定结构正负例。不import任何Worker、Hub、Freqtrade或交易模块，不读取生产环境/账户/秘密、不触网、不运行PowerShell、不调用模型、不启服务。空的原`__init__.py`按原大小/摘要允许；不以非空要求误拒合法Source。

新[CI](../.github/workflows/worker-source-contract.yml)沿用固定checkout commit `11bd71901bbe5b1630ceea73d27597364c9af683`，`contents:read`、不保留凭据、5分钟超时，无部署或生产Secret步骤。托管runner镜像和Python小版本不是不可变构建环境，必须记录实际版本；本检查不能证明目标解释器CodeType、包可重建或当前进程兼容。线上自然CI尚未执行。导入原字节存在23条Git空白告警（patch上下文/原Python末尾空行），`git diff --check`返回2；这些文件逐叶摘要仍同原件，新增工具/测试/CI/说明无此告警。不修剪原字节来消除告警，也不称该项全绿。

旧`evidence/source-manifest.json`和旧验收测试不改，不为新源码刷新旧摘要。现入口文档继续按原确定性合同检查；旧Oct02历史基线失败及UNKNOWN保留。

## 实际采用仍需的证据

固定Windows Worker与FT编译器/物理Source文件名、最终build facts/INDEX及依赖hash、原签发者/资源/PROFILE、受保护main与不可变tag、认证制品、金丝雀/冒烟和实际加载分别取证。完整包还依赖未入Git的授权原件/公开依赖载荷；本次不声称完整可重建。

生产验收仍是同一真实任务：心跳→领取→2026.9成本计算→D产物→幂等commit/消费→已执行后继。Source推送和CI通过均不能替代该链，也不能抵扣2GB有效研究产量。Main审阅后决定推送/PR；本地提交不代采用。

模型继承`gpt-6.1-sol/ultra`；provider、response.model、不可变build及费用UNKNOWN。本批未向生产Agent提供秘密。
