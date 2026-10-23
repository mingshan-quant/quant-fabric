# R19发布来源缺口｜固定历史切面

本页保留CP148及`ccf383ae72b81acd4e3eba7f6f269e0ced70914e`的固定Git基线对账；表内“main”均指该历史切面，不能当作当前main树或运行状态。仓库ID1400728485/Private由原连接器实核。

后续已合的Worker207文本来源、353项清单、排除项及确定性CI范围见[Worker207源码候选与原件映射](archive/source-pre-r39-559bb725/WORKER207_SOURCE_CANDIDATE.md)。Source入Git不代完整可重建、签名、加载或研究采用；当前实际机器与CI回证读02及原事件。

| 对象 | 有源字节与身份 | 来源差额 |
|---|---|---|
| main的runtime/api/main.py | 206819B / SHA256 `a97a5d15605b413637b4363f03fa562449ae22505aaa97b8ae810755acadb167` | CP148现场API235954B/`57e4be7f844a98661708aa3bd7411c5ec3e07670adbe376e05c963656275b413`不同；不能从main基线冒已部署来源 |
| main的runtime/worker/local_worker_client.py | 660715B / SHA256 `c3090357025785e0561eb9b7f0ef1ab9fd01dcf41bb096af7ec0a2537edf2dfa` | CP148 Worker206单体`853401004fc56259808d283f1d5ebd9ae21024bdeb5a4afca98e6cf2202674ad`不同 |
| CP148 Worker206制品 | ZIP SHA256 `372ae9f0a6f7a0cf9cb1bae85d15d6610d948fee43917fdfc7357a38ac990f68`；semantic `b4274b2483832c968457d0c487933e4173b179c9079f710060014659462d6ce6` | CP148已记原169发布与自然采用；本Git对账尚未绑定这批312源码到不可变Git commit/tag，记UNKNOWN，不伪造谱系 |

Main实测CP148事实在2026-10-20T08:23:01.005222Z；这里只引用固定切点，不推当前心跳、研究采用或已验重建。实际Source补齐应由原构建者把确切输入/父基线/变更、依赖锁和原构建命令绑定新commit，采用原发布链，不把反向复制现场安装当历史Git来源。

上述ccf历史基线无`.github/workflows`。后续main已包含`entry-contract`和`worker-source-contract`；前者只做标准库文档合同和定向负例，后者范围见Worker207源码说明。checkout锁`11bd71901bbe5b1630ceea73d27597364c9af683`，来源：[官方v4.2.2提交](https://github.com/actions/checkout/commit/11bd71901bbe5b1630ceea73d27597364c9af683)。权限contents:read、无生产Secrets、persist-credentials:false、5分钟超时，不授部署权。宿主Ubuntu镜像并非不可变，日志记录解释器；完全确定的制品构建仍须单独锁运行镜像/依赖与重建对照。

最小晋级链：受保护main审查→不可变tag/固定commit→构建端AST/文件可信清单/依赖锁→确定性离线校验与适用独审→原有权签发/认证签名→Hub核批准来源/兼容/签名→原金丝雀与冒烟→切换→Worker原拉取→加载及业务链回证。每跳身份独立，推送不代采用。服务端保护规则、签名者、实际tag和CI自然触发尚未核生效；不创建名义已绿的保护门，不向Agent注入生产Secret。

原审读切面曾见PR2→3→4、PR7→8及PR9/15叠层；本页没有重新查询这些PR的当前开闭与消费者，不能据此推当前数量。未完成消费者和唯一恢复资产核验前保留原件；目标≤5需先逐层处理并留归档tag/上层引用，不能仅为数量关闭或合并。原Cloud任务是否仍在途由其实际任务回证，不以旧PR状态代证。

A3当前Git候选以PR29的main `fc876cd31479a39eef60b7d5daa562640cc8142b`为父，保留原Worker213/local10冻结资料，补[精确3目标来源层](../evidence/root101-owned-v2-A3-source-forward.json)、仓内重建器及900秒构造器。离线可重建A3的101件/profile/index/loader/manifest；不会重做FT/策略事实或行情，不签完整Worker ZIP重建，也不执行部署。已收TLS/Worker两条历史观察单列；Git合入、CI、Root加载、原grant及真正成本结果继续各凭原件。原main保护/App403、无人Mac持续发布与整体治理余项不由本次Source补丁关闭。
