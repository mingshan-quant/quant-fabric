# R40 跨页有效候选计数反例

冻结源：`a0319b12fa62d6a9d1ff74bc9c3a2372904f8943`。原任务：https://github.com/aba415319ming/quant-fabric/issues/233#issuecomment-7307009640 。

`probe.py` 和 `result.json` 是原执行脚本与原输出；两隔离上下文复算一致。不是现场数据，不证明现场重复数量，也不把两式视为普遍代数恒等。

在该冻结源码根运行（依赖原项目 NumPy 等，不需要网络、交易钥或现场目录）：

```sh
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python tools/research_evidence/r40_cross_page/probe.py
```

脚本只读原工具，以原 V.synthetic 生成 1500×30 数据，在临时目录走原 factory → commit → bound_receipt_bytes → credited_ids。funding 第 3 页第 38 式和第 4 页第 88 式，同页被原 Diversity 判冗余；分页后两式、两周期共 4 个 ID 均入净新账。原失败及多重检验分母不在本探针中改写。

最小现场判别沿原 R37：用已存同窗/同币池输入只重建这两式的实际秩、掩码并核对应回执；无须重跑置换。信号不同或未同时计新即限定/推翻现场影响。修复由正在施工的 Main 整合，本分支仅保原反例，不是部署或合入请求。
