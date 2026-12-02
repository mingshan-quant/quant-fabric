# 文档差额复算

报告绑定PR1040 head `eac13ba97f3898fd1ef92b1b67846de9de69e7f6`。将该提交的已有无钥检出传给脚本，不把最终新head代入旧结果。脚本不读取/更新实际交班位，不发送评论；151条评论是显式合成反例。

```sh
python -B docs/research_evidence/20261203_gpt_six_item_review/review/probe_docs.py \
  --candidate-root /absolute/path/to/checkout-of-eac13ba
```

本轮已有检查在该候选源上用标准库unittest执行：

```sh
python -m unittest discover -s tests -p test_r55_entry_docs.py -q
python -m unittest discover -s tests -p test_repository_budget.py -q
```

结果15和50项通过。最初pytest入口因环境未装pytest不能运行，随后使用这些测试本身采用的unittest；不是将失败试验删掉。测试通过只证明这些断言，不给#1040语义GO。SVG语义按源核，独立浏览器视觉核验缺可执行文件，结果未证。
