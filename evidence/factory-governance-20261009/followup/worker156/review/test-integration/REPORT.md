# Worker156 测试集成回证

范围：只修改repo `tests/test_windows_private_maintenance.py`；runtime未改、未发布、未派任务、未访问网络或启动PowerShell/模型。审阅器以Python audit阻断socket与真实子进程。此后本审阅者是该测试夹具的实现者，不为自己的测试变更签独立正式接受。

## 前后身份与结果

- 旧test SHA256：`e5b5b140abf91da4ced8749a21654f9339f344391f9214dc885ba8bf1d3f8f7d`。原文件副本、23项11fail/1error完整输出保存在本目录before工件。
- 新test SHA256：`ee786c2cb765c8728ea90e6416cf9878c7ea04c0dffa45dd83587eee75bf6f77`。
- 单套件25/25通过；与现有system custody 14项合跑39/39通过、零skip。runtime全部Python文件前后pin一致。`git diff --check`通过。
- 首次修夹具后2fail来自漏计运行器在Job结束、解析stdout前的第三次held identity检查；补明确三阶段检查及末次漂移反例，失败输出保留after-attempt1。
- 首次合跑1fail来自Mac临时目录/var→/private/var父路径别名，先触发reparse拒绝而非预期hardlink拒绝。只在review运行器中固定真实临时根路径；原system custody测试源码不改，combined-attempt1原输出保留。

## 语义迁移

1. 包级fixture新增system_executable模块的加载位置绑定，保留source/manifest/pointer/claim漂移及SYSTEM token拒绝测试，未mock掉authenticate。
2. runner保持固定系统PowerShell路径，通过PowerShellCustody边界注入显式模拟held对象与lstat；不再用任意temp exe假装真实系统路径合格。签名/ACL/WinSxS策略由原14项隔离测试覆盖，本文件不重复实现其策略。
3. 原“任何系统exe links>1皆拒绝”的旧预期不符合新固定系统custody设计，改测签名拒绝不启动Job；普通private/public-key hardlink仍以真实临时硬链接证明正文不读。不是放松private guard。
4. 缺文件在native custody阶段失败；原postread夹具已无对应_read调用，替换为held identity首次漂移拒绝，并新增Job后身份漂移拒绝有效stdout。
5. 保留Job归属、无shell/无profile、固定script、timeout、未知tree、pipe cleanup、firstcause、输出上限、秘密字段和WTS原生字段测试。BadClose只在第一次close抛错，避免析构重复噪声；首次cleanup失败仍必须拒绝。

## 边界及交接

以上是测试语义集成自测，不是Windows native资格、runtime正式独验或Hermes/Registry签署。真实private003仍因offline_signature_rejected未获资格，不能由39项通过改写。Main取得本地唯一测试文件及限定patch后办理适用入仓/复核；原Cloud继续runtime诊断返修，未向其外发消息。

native003独立消费结论见兄弟目录native003/REPORT.md；该结论在本次测试夹具实现之前完成。旧review、owner及package资格不修改。Google/GitHub没有本审阅者上传记录，交Main沿原链处理。
