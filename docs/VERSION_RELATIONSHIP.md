# 版本来源

现役旧Git规则固定在[1927版SOP](https://github.com/aba415319ming/quant-fabric/blob/1927a677f10bf2dfee17d29032de309b8158e5a5/SOP.md)，其旧头是当时切换说明；[1064B原切换回执](sop/R53_SOP_AUTHORITY_SWITCH_RECEIPT.json)、[独立来源绑定](sop/R53_SOP_AUTHORITY_SWITCH_BINDING.json)、[原冷读](sop/R53_SOP_COLD_READ_ORIGINAL.json)及[原指针回读](sop/R53_SOP_POINTER_FULL_READBACK.md)按原字节保留，不补写为本轮证据。

本工作树[SOP](../SOP.md)是新修订候选，未审不称已审，代码GO/CI也不等于本版现役。顺序为本版源审/CI合入→真实固定发布→Git冷读及原[Drive固定ID](https://drive.google.com/file/d/1Fy42Fv9ZV-ptE9ZeXpSzkrQYRk3Asu-m/view)指向该版并全文回读→独立同版回证与consumer核同后生效；缺件保持待发布或待回读，不能借旧1927回证、自填未来commit或只看header字符串激活。历史API只核原历史，不证明当前在线。源码、发布、安装、加载和业务分证，当前动态状态只读[02](https://drive.google.com/file/d/1qsrLm6tpgKmN-vxbxAIKIu2fqib5U1bl/view)。

原SOP2.15—2.19、撤回2.20、历史Worker/Root/native版本只从[HISTORY](HISTORY.md)进入，原文和验收不改为当前；当前Freqtrade、Hermes和实际模型从原加载回证读取，不在这里冻结旧值。
