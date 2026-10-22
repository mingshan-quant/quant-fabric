# RUN73 五件差额与原 Source 重建

本层归档 Main 曾实际采用的 TLS RUN73/profile806d Source 身份，以及薄入口 R7 的 Sourcecheck 身份。源码托管、CI、服务加载、资源授权、研究结果和经济消费分别验收；当前运行与下一版本读[02唯一当前](https://drive.google.com/file/d/1qsrLm6tpgKmN-vxbxAIKIu2fqib5U1bl/view)。本层没有 Root、Windows、Drive、调度或财务写入，不签发或重放授权。

[冻结来源](../evidence/RUN73-source-forward.json)基于 main `b60faee9`：其 Git tree `7ceeab29` 与本地 PR33 来源 head `c5c143e0` 完全相同，已通过 GitHub 只读接口和本地 tree 对账。101件Source中96件复用，仅新增5件override，共248282B：g `694d81…`、issuer helper `7d48e9…`、Controller `0c207c…`、API entry `c448d6…`、loaded `2c60c1…`。g/helper保留原 claim FD 与锁序，Controller增加实际收到产物的有源身份视图；API原件 f065、行情和策略facts未重算。

旧 k/combined341/m 的精确 Source 和验收保持原字节。新层没有覆盖 `runtime/hub` 的历史成员；原生 Native10 从同一份101输入中的十件重建，不在 Git 再存十份副本。profile、implementation index、R7/owner和Native公开代码身份均全字节冻结；目录中的临时pyc不入可信清单。

```sh
python3 -I -B -S tools/validate_RUN73_source.py
python3 -I -B -S tools/source_build/owned_v2/rebuild_RUN73.py --root . --output /absolute/physical/parent/new-RUN73-Source
python3 -I -B -S tests/test_RUN73_source_contract.py -v
python3 -I -B -S tests/test_RUN73_author_regressions.py held_claim
python3 -I -B -S tests/test_RUN73_author_regressions.py forward_prepare
python3 -I -B -S tests/test_RUN73_author_regressions.py Controller
```

重建复用已有 A3 原依赖/编码算法，重新计算并核精确 RUN73、profile806d、index5341、Native5d40及其公开 owner。输出必须是仓外、物理父目录下的新目录；无覆盖或部署。运行原 profile 验证的 `loaded=False` 路径，业务源码保持惰性。

原作者20项 held-FD测试、8项已退役后prepare测试及Controller25项检查由[显式适配清单](../tests/source_fixtures/run73/CI_ADAPTER_TRANSFORMS.json)在隔离临时目录重放。保留作者原测试字节、旧R1失败反例及完整候选函数；只映射fixture路径和已声明baseline差额。UID、Linux fdinfo、API身份、资源/Canonical/成本成功是明确合成输入，实际本地flock及capsule解析另标，不冒生产回证。

R7 Sourcecheck不证明原cron已采用；原cron R4/5625和daemon m的来源另在[历史归档](M_ORIGINAL_SOURCE_ARCHIVE.md)。本层也不把首个真实成本结果当作已完成，不延旧票或重置T_run。后续资源修法必须另有Source谱系、验证与实际采用。
