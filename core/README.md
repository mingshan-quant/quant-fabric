# R51平台无关源码布局候选

共享研究算法、任务状态和看板逻辑放在`core/producer`、`core/runner`、`core/dashboard`；节点路径与启动方式沿[节点配置](../producer/node_runtime_v1.py)。Mini生产发布只装固定清单中的Core、macOS适配和合同，不含Windows启动脚本或旧Worker执行工具。

源码、固定发布、安装、实际加载及业务后效分别取证，现役绑定见[发布索引](../docs/RELEASES/index.json)，续接沿[AGENTS](../AGENTS.md)与根[SOP](../SOP.md)。旧平台家族按实际消费者成组退役；保原研究账、身份、去重与反馈血缘，历史源码从Git固定版本恢复，不从归档启动旧程序。本文不再以迁移初装状态要求保留Windows启动件。

使用原有producer_core_v1.zip、cost_runtime_v1.zip、l0_runtime_component_v1.zip。Core独占loop/runner，成本包拥有application四模块及input_versions/result_delivery，第三包拥有continuing_plan/continuing_l0/pair_context/l0_pair_selector/l0_downstream_selector/l0_run_files及原cost_quote_units_v2依赖。变更的两个selector均随第三包交付，以A0 Git原字节为CAS前像；这些前像不是Windows现场实测。三包同一精确Git commit、每包≤50000B。旧be88工件身份保留，本版禁止回退旧Core冒新source。

其余既有命名组件对A0旧commit保留原格式和实测重建结果，对本布局输出schema 2源码保管包及精确依赖hash，不进入旧Windows组件安装器；Mini初装仍以node_installation_v1.json完整白名单为准。看板与PIPELINE属于Owner要求的轻量本地看板源码，加入Mini初装清单，不改变业务状态语义。

旧布局输出兼容的实证范围是固定A0；其他历史commit未逐一认证。Mini源码初装计划允许每文件≤262144B，但三包/辅助组件的闭包源文件和工件均须≤50000B，任一超限构建拒绝，两上限不互相豁免。最终release使用新建的固定目录，不在旧目录原地切换；残留旧布局目录（包括仅有__pycache__）会使看板双布局检查拒绝，不能混入固定发布树。

看板的research_activity_v1不是第三方包，也不属于core初装清单。其原始源码为根producer/research_activity_v1.py，经现有executor/api_v1.py的固定research_activity_v1.py签名GET独立发布；原看板从inbox/main读取该Main工件，缺失或输入快照无效则保留official_activity不可用状态，不伪造官方分类。正式启动前仍须原交付通道回证这个独立Main工件。

FULL_CAPABILITY_SOURCE_READY不是FIELD_ADOPTED。Main冻结D完整前像后，原单写者在自然无子进程边界校三包签名通道/完整hash、全部新旧CAS与companion/unchanged依赖、数据身份、原任务及资源门；全预检后同一边界替换、回读、再启原实例。新增仅不存在或同字节，未知即拒；不得先启loop后补依赖。install_view无现场授权。

STARTUP_ADOPTION仅历史参考，任务/PID须实核。保214/Host/Guard/native；不增服务/调度/loader。保H36/7200封账及历史身份、费用、预算、OOS、state/jobs/data/keys/outbox/去重；CPU/RAM/并发帽不变，LIVE关闭。

已审三币paired路线仍须数据/任务边界实证；缺币数据沿原分支等待，不冒研究成功、不阻其他合格币，不开Hyperopt/FreqAI。无完整有效成本源时应用仍0。失败只在原安全边界回退相容代码集合，保账与未知退出，不退款、不重跑、不单撤companion或倒退journal reader。
