# 已采用Worker192源码增量

本目录是实际192相对原190的125件自有源码增量，不是全环境备份、未来grant或新的SOP权威。完整295件包在原Hub固定发布目录保管，包SHA为 `8f404d0b74ba55645c4aa5dae96ea1615a557f078b963c56ec4fd6b00c18bdfa`；没有把不变的wheel、ZIP、CA、live配置、数据库或凭据再搬入Git。

`SOURCE_INDEX.json`和`ADOPTED_MANIFEST.json`固定真实内容。原190基底ZIP及manifest分别为 `d3debc17e6cfbbfb49ce1fa8379137e6fd320e053e795742ef8737b9d7bfae6f`、`81791df5d0329b4c46c9eb70b0e1e965e9e4b9232e4da6ac4cc67c407b96140f`，保管于Hub发布目录的 `worker190-preimage.zip`、`worker190-preimage-manifest.json`。目录由 `SOURCE_INDEX.json`精确索引。取得该合法原件后，在隔离的新目录复建：

```sh
python3 -B rebuild_sources.py --base-zip /absolute/path/worker190-preimage.zip --output /absolute/new/source-tree
```

工具先校验两个manifest、基底ZIP及全部成员，再验证125件增量和最终295件的原摘要；拒绝现有输出、成员路径逃逸、输入叶节点链接、别名输出父目录、重复成员及超界展开。输入祖先及输出父目录须由执行者控制且在运行中保持稳定；这里不提供对抗性目录换位或完整文件对象托管资格。独核已保留输入父目录链接与换位反例，固定SHA仍校验完整内容。只复建源码树，不导入、安装、部署或执行其中组件，不承诺不同zlib下重压缩ZIP字节相同。

Worker192已于2026-10-15 07:17:53 JST由原Host采用：源码 `0ccdf126e57bc970ffedab261ce4efd7e3c85fb1cdf04ba97b0b876828268cad`，实际包采用限定独核 `e2071222…`。Host换父、D初始化、目标Freqtrade引擎与经济结果不在本接受范围，维护caller有独立返修，不用本目录冒签。

原191中间源码资格、Cloud771bbd6c的缓存/v5/FT9和Hilbert Host输入票在 `SOURCE_REVIEW.json`保留来源关系。源码中的不变执行资源不是第二套规则；当前规则仍以[固定Drive SOP](https://drive.google.com/file/d/1Fy42Fv9ZV-ptE9ZeXpSzkrQYRk3Asu-m/view)为权威。
