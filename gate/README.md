# 通用合入门禁

门禁对正式仓 `quant-fabric-labs/quant-fabric` 的 `main` 使用 App 6069474 签发 `qf-ci / gate`。每轮冻结当前受保护 main 和 PR 完整 head。必需检查由 GitHub 绑定实际 App，合入前要求 head 包含最新 main。

- 受保护 main 的 `policy.json` 定义运行套件、测试目录与被动修改范围。相邻测试、引用变动路径的旧测试和本次新增或修改的测试加入评估。测试在缓存 ARM64 镜像的低权进程执行，容器无网络、宿主挂载或凭据，CPU 0.2、内存 192 MiB。用例结果由运行测试的进程报告，父进程检查报告格式并记录资源。若候选能执行代码，报告可信性仍由独立审核核对。
- 基线原样运行。候选第一次运行覆盖受保护 base 的原测试和夹具，逐例比较同一测试。测试有改动时再跑候选测试，新增和变动用例必须通过。已有测试的移除和改动，包括夹具，进入独审；受保护测试退化或缺失直接失败。候选退出、没有实际用例或任何结果证据缺失也失败。
- v1 基线维持原 README 自动范围，供旧版裁判审理自身升级。v2 按受保护路径及其新旧 Python 依赖划定必审；非敏感的普通代码、文档和新增测试不因文件类型一律必审。已有测试或夹具可能削弱、已有文件权限变化仍须复核。新旧内容及权限与 GitHub 完整 PR 文件清单比对。
- 签发只在宿主的 qffabricci UID 396。候选代码只能在容器中执行，拿不到 App 凭据。容器报告是测试结果，签发父级负责用保护计划比较判定。应用状态与原 GitHub 审阅是不同证据。
- 必审项以 GitHub 专属发布主体及每一提交的平台签名确认施工家族，并核对另一家 App 的未编辑回执；共享人员账号或未签提交无法单独证明施工来源，记 UNKNOWN。旧 head、旧 base、同家自审、混合或不完整施工来源和较新的 NO_GO 不放行。普通项不因施工账号而额外要求必审。

## 跨家独立回执

在原 PR 发一条未编辑的结构化评论：Codex/Main 施工由 Claude App 1236702 复核；Claude 施工由 Codex App 1144995 复核。填当前完整 SHA、真实会话标识和实际决定。平台 App 来源和未编辑状态均由裁判读回，不凭文字自称。可另发详细意见。

```text
Fabric Gate Review v1
PR: quant-fabric-labs/quant-fabric#123
Base: <40位当前 main>
Head: <40位当前 head>
Decision: GO
Independent: yes
Session: <真实会话标识>
```

## Mini 运行入口

在首版完整源码和隔离正反例独立审过后，部署受审主线版本。root 安装六个文件到 `/private/var/db/quant-fabric-ci/formal/`，保 root 属主和组/其他用户不可写，`docker-bridge.sh` 可执行。桥只允许 qffabricci 无参调用，沿现有已校验 Docker 客户端、固定缓存镜像及原 GitHub App 私钥路径。

launchd 运行 `/usr/bin/python3 -I -B /private/var/db/quant-fabric-ci/formal/check.py`，用户 `qffabricci`。日常轮询仅就绪 PR，可按 `--pr NUMBER` 验草稿或明确的就绪 PR。程序每轮将受保护 main 六个源文件与安装字节比对，再读取候选；版本不同则拒绝签发，需装载受审新版本。候选不参与裁判的自身升级验收。父进程 stdout 保存逐例和全文证据，GitHub 检查保存摘要、结果哈希、身份和完整提交。

**本机只读单测** `python3 -I -B -m unittest discover -s gate -p test_gate.py`。它核逐例比较、基线路径、跨提交或来源错误的复核、零测试和档案安全边界。当前常规真实测试来自旧仓的日报消费者、历史 Host 和研究快照。
