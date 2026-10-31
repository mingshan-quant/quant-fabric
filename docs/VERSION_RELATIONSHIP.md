# 版本来源

现役旧Git规则固定在[1927版SOP](https://github.com/aba415319ming/quant-fabric/blob/1927a677f10bf2dfee17d29032de309b8158e5a5/SOP.md)，根SOP仍是这16368B原文；旧头仅描述当时切换阶段，现规则以固定Git原文为准。[1064B原回执](sop/R53_SOP_AUTHORITY_SWITCH_RECEIPT.json)、[独立绑定](sop/R53_SOP_AUTHORITY_SWITCH_BINDING.json)、[原冷读](sop/R53_SOP_COLD_READ_ORIGINAL.json)和[原指针回读](sop/R53_SOP_POINTER_FULL_READBACK.md)保持原件，不补写为本轮证明。

本版只修入口导航和只读历史核证consumer，仍是入口修订候选；API2原已审文件按原字节复用，其“未接入”注记属旧交付时点，当前唯一接线是validate_current_entry.historical_authority，注记同步留同片政策后继；历史核证仅有OFFLINE_HISTORICAL依据，不证明本版在线或已完成Step0。SOP≤10000B、整条≤150字与新ROLES政策尚待同片后继，不将纸稿冒现役。后继政策须源审/CI合入→真实固定发布→Git冷读及原[Drive固定ID](https://drive.google.com/file/d/1Fy42Fv9ZV-ptE9ZeXpSzkrQYRk3Asu-m/view)指该版并全文回读→独立同版回证核同后生效；不能借旧1927回证、header、代码GO或自填未来commit激活新字节。

源码、发布、安装、加载和业务分证，动态当前只读[02](https://drive.google.com/file/d/1qsrLm6tpgKmN-vxbxAIKIu2fqib5U1bl/view)。旧SOP2.15—2.19、撤回2.20及历史Worker/Root/native只从[HISTORY](HISTORY.md)进入，旧原文和验收不改为当前。
