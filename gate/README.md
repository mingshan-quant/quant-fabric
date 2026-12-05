**已停用：以下为迁移期历史说明，不再作为合入条件。**

# 通用合入门禁

门禁对正式仓 `quant-fabric-labs/quant-fabric` 的 `main` 使用 App 6069474 签发 `qf-ci / gate`。每轮冻结当前受保护 main 和 PR 完整 head。必需检查由 GitHub 绑定实际 App，合入前要求 head 包含最新 main。

- 受保护 main 的 `policy.json` 定义运行套件、测试目录与被动修改范围。相邻测试、引用变动路径的旧测试和本次新增或修改的测试加入评估。测试在缓存 ARM64 镜像的低权进程执行，容器无网络、宿主挂载或凭据，CPU 0.2、内存 192 MiB。用例结果由运行测试的进程报告，父进程检查报告格式并记录资源。若候选能执行代码，报告可信性仍由独立审核核对。
- 基线原样运行。候选第一次运行覆盖受保护 base 的原测试和夹具，逐例比较同一测试。测试有改动时再跑候选测试，新增和变动用例必须通过。已有测试的移除和改动，包括夹具，进入独审；受保护测试退化或缺失直接失败。候选退出、没有实际用例或任何结果证据缺失也失败。
- 自动通道只适用于已存在的、无可执行位的普通 Markdown README 内容修改，保护路径优先。其他所有变动均须独立复核，包括新增或移除文件、所有代码及扩展、测试、配置、构建和加载环境、Claude 或其他代理的审核入口、执行和治理规则。新旧内容和文件权限由隔离快照比较，变更路径须与 GitHub 完整 PR 清单一致。静态依赖用于说明必审原因。
- 签发只在宿主的 qffabricci UID 396。候选代码只能在容器中执行，拿不到 App 凭据。容器报告是测试结果，签发父级负责用保护计划比较判定。应用状态与原 GitHub 审阅是不同证据。
- 必审施工须为 qf-main，本席与 Claude 的 GitHub 人员身份可能同源，故检验 PR 作者、各提交平台签名、Claude 实际 App 和未编辑回执。旧 head、旧 base、错误来源、自审、未签施工提交和较新的 NO_GO 不放行。

## Claude 独立回执

在原 PR 发一条未编辑的结构化评论，平台必须记录 Claude App 1236702。填当前完整 SHA、真实会话和实际决定。可另发详细意见。

```text
Fabric Gate Review v1
PR: quant-fabric-labs/quant-fabric#123
Base: <40位当前 main>
Head: <40位当前 head>
Decision: GO
Independent: yes
Session: https://claude.ai/code/session_<真实ID>
```

## Mini 运行入口

在首版完整源码和隔离正反例独立审过后，部署受审主线版本。root 安装六个文件到 `/private/var/db/quant-fabric-ci/formal/`，保 root 属主和组/其他用户不可写，`docker-bridge.sh` 可执行。桥只允许 qffabricci 无参调用，沿现有已校验 Docker 客户端、固定缓存镜像及原 GitHub App 私钥路径。

launchd 运行 `/usr/bin/python3 -I -B /private/var/db/quant-fabric-ci/formal/check.py`，用户 `qffabricci`。日常轮询仅就绪 PR，可按 `--pr NUMBER` 验草稿或明确的就绪 PR。程序每轮将受保护 main 六个源文件与安装字节比对，再读取候选；版本不同则拒绝签发，需装载受审新版本。候选不参与裁判的自身升级验收。父进程 stdout 保存逐例和全文证据，GitHub 检查保存摘要、结果哈希、身份和完整提交。

**本机只读单测** `python3 -I -B -m unittest discover -s gate -p test_gate.py`。它核逐例比较、基线路径、跨提交或来源错误的复核、零测试和档案安全边界。当前常规真实测试来自旧仓的日报消费者、历史 Host 和研究快照。
