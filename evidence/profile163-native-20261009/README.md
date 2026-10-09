# 首次研究 profile：真实 Windows 失败及原接收

## 23:27 后补有源定位

无需新增Windows任务：官方npm `@deepseek-ai/dsh@0.2.0-rc.2` tarball中的原始package.json与现场7333B/SHA `0a85203e3e907dd2e3bec34324a2494758ca6cdee234b07090a7c8df0b11acac`完全一致，已核tarball SHA1/SHA512。原判断可精确收窄为name通过、bin通过、仅version与旧0.1.5-rc.1不符；0.2.1-alpha.1并不匹配。见[公共源逐字节对照](public-package-match/RETURN_TO_MAIN.md)。这补足了三字段来源，不证明现场entry/依赖完整或SDK/profile兼容，也不授权仅扩版本白名单。下文23:02的UNKNOWN为保留的原始观察。

事实时间：北京时间2026-10-09 23:02:44.968776；原UTC保留在RESULT_IDENTITY.json。
本次是独立于维护010的新零模型诊断，不是研究、安装、版本切换或付费提案。

## 已发生的链

- Task：`qf-material-profile163-readonly-20261009-001`。
- 原Hub入口dry-run通过后只登记一次：canonical6772。
- Worker163/SYSTEM真实领取：canonical6775，claim `9456b9dbbb3248d0b52e7d8fd7be2b80`。
- 原13728B证据已上传6776并逐字节读回，SHA256 `f1bf6e51fa2305a0b37fd0de5a4239c773bafebaac50fbf79ab21f53711e80c7`。
- 终态failed：canonical6777，result `result:2dffed7237b45ea30e0339b4bba0aad02af39b43fb0eae39c1e57d4bc6d87696`。Hub认证为VERIFIED，node、generation、包和源码一致。
- 23:03/23:07两次只读对账均为同一claim和同一result；没有重派或覆盖失败。实际wrapper returncode0不掩盖内部status_ok=false。

## 有源反例，不猜新字段

真实失败阶段为`INSTALLATION_IDENTITY`，错误`INSTALLED_DSH_VERSION_OR_ENTRY_UNREVIEWED`。模型调用0、Agent/模型进程未启动、凭据未读、临时profile未创建、持久配置未改。

原helper的Python条件同时要求name=`@deepseek-ai/dsh`、version=`0.1.5-rc.1`、完整bin对象=`{"dsh":"lib/bin.js"}`；不是只有版本一个条件。当前返回未包含实际三字段，不能认定具体哪项不符。现场同路径package.json从已存历史6748B变为7333B，当前SHA256为`0a85203e3e907dd2e3bec34324a2494758ca6cdee234b07090a7c8df0b11acac`；launcher/delegate身份未变。这证明内容变化，不证明变更者或安装原因。

原Cloud最小下一输入是该7333B公共package原件，或与上述原字节hash绑定的name/version/bin投影。诊断补充不得读取生产秘密、执行未审DSH或放宽校验。兼容修复须核Python与内嵌JS、profile组合和已固定guard/dependency pins，不能仅加版本白名单。Worker164仅补D只读材料接入，三份profile文件与163相同，不会自行解决此失败。

完整首次request与有源guard在原提交`7f3a31bb2473a2470e11ac78729cc15edfb4d998`和`f40d0b215ff7b4bdb94255cd430ae9765f7f3de6`；Hub材料兼容21项实际验证在`d5447912165a63bcb8c09a4824e6bdd55583486b/evidence/material-r1-onsite-20261009`。此次失败没有消耗付费提案或经济槽。

## 责任与未获资格

Main保留现场集成；原Cloud任务`01a0fea2-92db-7268-a6ac-326d6661102f`保留profile兼容/成本独审入口源码写面。其最新R6完整发布身份尚未收到，原分支只读仍为`fcc70ca90cbce804fb760f4cd3500bb2ae57af1a`。Native消息送达UNKNOWN和Dots精确ID的thread-not-found均保留，不称新反例已领取。Git可读不等于已执行返修。

Hermes原条件资源决定和共享100元总帽不变；此工程诊断不签署资源、Registry或经济资格。原两次Provider调用、4.390912元风险保留，实际账单UNKNOWN；本段新增Provider0、经济0。正式Windows Freqtrade仍2026.8，2026.9仅候选，不以164激活代成本正式接受。无真钱动作。

`manifest.json`固定原9件/39961B的诊断运行与结果闭包，不含此后追加README及定位材料。非秘密原件在Mac/Hub，Google和Obsidian须以各自新读回收据为准，不借22:58旧01冒称覆盖23:02结果。
