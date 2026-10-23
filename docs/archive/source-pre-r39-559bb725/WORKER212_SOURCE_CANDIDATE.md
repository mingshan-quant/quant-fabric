# Worker212与Root封闭源码

本批将实际构建的212文本输入映射到既有`runtime/worker`，将原Root101、独立API入口和原生签发10项映射到既有`runtime/hub`及`runtime/api`。10项签发输入与101项内的相同字节复用，不建立第二副本或第二调度。构建端实际Root facts绑定原三币候选、冻结行情身份及FT2026.9来源；运行仍核摘要、实际加载、Job/资源和动态约束。

Worker清单378项，358项源码/构建facts入Git，原20项受保护外部输入保持排除。Root101源码另附API、策略facts、profile/index及签发publication/owners共6项支持文件，均有完整字节/hash映射。完整映射见[212来源](../evidence/worker212-source-provenance.json)；[原Root101清单](../evidence/worker212-root101-build.original.json)及[原签发10项清单](../evidence/worker212-native10-build.original.json)保留原字节。

Worker版本`1.1.23.212`；Source `5992b2caf40c5298e1ad2f020529d4bc1ebbd70771c45f28bc39b47e94c8dd04`；ZIP `3293528B/9d8bbff7645ad10d7af551913e6c833c535a5acfce7ac3e7f32c80fd6eb1d584`；制品manifest `111957B/535a404f716c672072af17a64ccd237b8eda98d219daf482f5dc0afcd3295cd8`；semantic `4e0518ccf2cb82cf9fd018c255c64fa81b780e0117932b91922e407c0dd02747`。ZIP不入Git。

Root运行来源目录`run-source-7aee65544cedf168d5e0af4ea3cbbaa59204fd85907b4face2838197906f3e50`，原生签发目录`issuer-source-21df80d55fe61d91394761ae9a83678d72d3d2e71622d220c2f6c02b4b374b0d`。Git路径是源码维护布局；来源manifest中的部署路径保持原文，不能直接当Git相对路径执行。支持的profile/index及publication/owners均为Source输入，不签发生产授权。

CI只做全字节映射、Python文本编译和定向合同负例，不导入Worker/Hub业务模块，不触发计算、注册、服务重启或付费调用。此PR不证明受保护tag可重建、签名、Windows加载、首成本消费或后继执行；实际运营以[02](https://drive.google.com/file/d/1qsrLm6tpgKmN-vxbxAIKIu2fqib5U1bl/view)和机器原件为准。原失败任务/claim/lease/outbox、未决占用和费用UNKNOWN保留；真钱关闭。SOP2.19保持，2.20候选未采用。
