# 原任务第四步接续来源

本文件保存本轮用户指令，不把用户声明自动写为现场验收结果。工程与经济原任务历史不重置。

## 用户完整任务

接续 quant-fabric 第四步；Cloud环境现已正式Published，不重做Cloud环境准备。

已证：
- Cloud工程已完成并远端保存。
- Cloud分支：codex/cloud-engineering-step4。
- 最终回证提交：ebda68d7704f027b9f98c76c3f9fe2fe3f17849f。
- Draft PR #2 已建立，当前不因本任务自动合并。
- Cloud→Hub SSH443实测 Connection refused。
- Cloud→Hub既有HTTPS路径实测代理CONNECT 403。
- Mac→cloud-hub-01 SSH443已验证可用。

目标：沿现行SOP，用最简、可持续方式闭合“Codex Cloud→GitHub→Hub”的工程交付链。不要把Cloud直接SSH Hub当固定要求；优先复用GitHub和Hub现有消费者/治理链。

请自主完成：
1. 经现有Mac SSH443进入cloud-hub-01，核当前GitHub接收、任务消费、验收和部署能力。
2. 让Hub具备对私有quant-fabric仓库按明确branch/commit/manifest取得指定交付的持久能力，认证及实现方式由实际环境择优。
3. 以PR #2 / ebda68d作为第一份真实测试交付：Hub取得并核对同一内容身份，形成暂存/接收回证；下载成功不得冒充生产接受。
4. 沿原Hermes/Registry/知识发布链处理适用接收和回证，并证明工程侧能够读回结果。
5. 将非秘密复建定义、测试和必要接棒保存回quant-fabric；凭据、live数据库不入仓。
6. 保留Mac SSH443为维修后备；普通Cloud工程以后优先走GitHub持久交付，不要求Mac在线。
7. 判断Codex Cloud环境是否还需要任何修改；若GitHub→Hub链已经满足工程接收，就不要继续为Cloud直连SSH增加无必要复杂度。

最后用中文、北京时间集中回：Hub实际采用的GitHub接收方式；ebda68d完整往返证据；第四步是否真正完成；哪些工程已经可脱离Mac；Google/Obsidian覆盖；真实剩余缺口；下一步可供Dots调用的Cloud环境与任务入口。

普通同范围工作直接执行；方法自主择优。

## 本轮接续与本人登记回证

用户：“继续接续完成”。

用户：“GitHub Deploy Key 已添加成功，显示 Read/write。继续完成 Hub↔GitHub 首次真实连接、读写验证、ebda68d 交付接收与回证，并沿原任务继续，不停在测试结果。”

登记由用户本人完成。私钥未进入本文件、Git 或知识库。现场读写、内容身份、独立组件核验、Registry分类和自然周期记录在同目录机器回证，不从上述语句伪造成功。
