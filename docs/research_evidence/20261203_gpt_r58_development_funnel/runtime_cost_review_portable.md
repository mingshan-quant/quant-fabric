# R58 独立复核：可移植复跑追加记录

原 `runtime_cost_review_wait_probe.py` / `runtime_cost_review_filter_probe.py` 及原结果保留；另存 `*_original.py` / `*_original.json`，不倒改原证。本次新建 portable 脚本，不再依赖旁置源码副本或工作目录。

运行：

```bash
python runtime_cost_review_wait_portable.py --source-root /path/to/candidate-checkout --original-root /path/to/main-25e028f-checkout
python runtime_cost_review_filter_portable.py --source-root /path/to/candidate-checkout --original-root /path/to/main-25e028f-checkout
```

原main固定 `25e028f08be389aaa9bd9f0a2354fb02833223fa`。逐文件严格Git blob核原字节，不做换行归一化或容错接受：alpha_factory `f7b5282f2d44d3e37b25173dedea701d178d9f65`；run_research_block `762d617559210e7b8fe41ec59256171a450a3054`；vec_panel_screen `a32b80be3fdc731d7c2b2ed55290c3ba68e67287`；research_batch `3aac949f955825f61f1e10b83651f01fe746c1c5`。

候选固定字节：development_funnel SHA256 `8bde89ff99dee4ad3cf47b52aa101407d353cdd2e5da64f6249e6ea9090bc636`；vec_panel_screen SHA256 `746d578cf14848c6d34eb4c0b6824be244bf6e1655aa4400aea627c88dab2f40`。不符则直接报错。

WAIT probe 用原main的vec、alpha及research_batch纯函数，明确预载并assert alpha.V来自original-root，不会被candidate或当前sys.path替换。公开数组、原归档加载、输入指纹与磁盘IO仍为明示合成接口；真实评价→族判断→run_block→commit产生WAIT receipt，再交候选selector，6检查PASS。

过滤器probe分别加载原main V与候选V，合成short价格上行的再抵押边界实际生成EXIT/ENTRY两腿。两版本完整结果及原stats相同，候选trace的逐腿费用与原费用守恒；不足最小额/缺源两腿各报UNKNOWN。共7检查PASS。它不调用交易所、不授予实盘资格。

新结果：`runtime_cost_review_wait_portable_results.json`（6检查）；`runtime_cost_review_filter_portable_results.json`（7检查）。两项受审差额的限域GO保持，不扩至现场接入与生产后效。
