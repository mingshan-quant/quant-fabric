# R25 RUN102 七件差额与原 Source 重建

本层仅归档冻结的 R25 RUN102、Native10 和薄入口代码身份。Source构建、全角色校验、暂存、Native接纳、活消费者加载、任务执行与成本消费分别取证；本层不签发、部署或改变原账。实际运行、资源和下一门始终读[02唯一当前](https://drive.google.com/file/d/1qsrLm6tpgKmN-vxbxAIKIu2fqib5U1bl/view)。

[来源清单](../evidence/R25-RUN102-source-forward.json)基于main `8dc6e9c9`／tree `76e0f60b`，叠加于[RUN73](archive/source-pre-r39-559bb725/RUN73_SOURCE_ARCHIVE.md)的101件原Source。只保存6件替换和1件新helper `research_expired_unemitted.py`，95件复用；不再复制整102树。冻结角色为36/32/34，总Source2144769B；profile `a194925f…`、implementation index `b3797936…`、RUN目录 `82eabb9c…`。新g `93732ffc…`仍受原131072B源码帽约束。原API f065、Worker、行情与策略facts未重建。

Native10仅替换g，另外9件同Source复用，代码目录 `6c15ed19…`，publication `1c7329bc…`、owners `a83d47d5…`。薄入口 `1cb86761…`与owner `4a39aa67…`为冻结Source；它们不证明新Native已接纳或原cron已切换。清单只含代码/构建身份及外部Source评审摘要引用，不含业务Task、Scope、Registry、签名、凭据或运行账本原件。

```sh
python3 -I -B -S tools/validate_R25_RUN102_source.py
python3 -I -B -S tools/source_build/owned_v2/rebuild_RUN102_R25.py --root . --output /absolute/physical/parent/new-R25-Source
python3 -I -B -S tests/test_R25_RUN102_source_contract.py -v
```

重建先核完整的历史RUN73薄层，然后应用7件精确差额，复用原依赖/编码/内容寻址/profile验证算法，整件核102Source、index、profile、Native10和薄入口。输出必须是仓外物理父目录下的新目录；运行原profile的`loaded=False`校验，不导入业务源码、不建立配置或调度。标准库和纯Source构建助手不签发业务权限。

确定性测试在两个独立目录生成并逐字节比较冻结输出，另验旧RUN73的121文件重建不变、篡改Source/Native owner、新helper缺失、既有输出拒绝和无Task/Scope/ledger输出。隔离构建不代实际Windows/成本运行；R25原作者运行逻辑测试和独立Source评审是另外回证，归档不扩其范围。

旧k/m/RUN73原件和验收保持原字节，后续新版本另叠来源；不复活或延长旧票，不改T_run及日窗。模型请求/配置继承Sol/Ultra；疑难源码切片按原作者记录Astra Ultra请求，实际provider/build及费用UNKNOWN。
