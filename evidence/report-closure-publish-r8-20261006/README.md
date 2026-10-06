# 有界日报闭包发布与首次加载迁移 r8

同一 Source24 Cloud 任务、原分支的接口候选；原 r7 业务限定接受复用，不重测11/59项。Shell 真实恢复并执行，未新建环境或任务。已有非金融日报限定采用决定不是本工程缺项的费用/交易前置。

本包只新增发布/加载接口。五个业务模块正文通过 source-index.json 引用原固定 Git，不重新导出；两 launcher 原文仅作 hash-bound 测试输入，永不执行。原 producer 2262B、sender 412B 和大 wrapper 69839B均与现场补件哈希匹配。生成用 cloud-hub-api/venv，投递用 hermes-agent/venv，两者不同；Cloud只有Python3.12，不能冒实际两个venv资格。

## 事务与首次迁移

固定 closure-contract.json 绑定三个现役文件前像、evidence/front两个不存在前像及完整五候选 SHA/bytes。模块集合固定，非泛型 Agent 部署框架。

1. 明确的原现场写者核所有前像及候选。初始冲突不创建代码仓或写现场入口。所有适用发布/恢复调用共享稳定 writer.lock（等待最多10s）；持锁后再次核前像。
2. 准备完整旧三文件与新五文件到真实入口 parent 下 `.qf-report-closure/<spec_id>/generations/{old,new}`。每个字节受 SHA/size 核验、文件/目录 fsync；旧原始文件/失败保留。新代码目录只读，控制元数据有界。
3. 原子安装导入前 bridge 到**唯一原 operating_report.py 入口**，expected-bytes CAS 保留原 mode，操作员UID/GID须匹配原文件。此时 selector=old。旧 snapshot/dimensions 顶层不改，evidence/front 顶层仍不存在；已打开旧原脚本但尚未导入的进程因此仍读完整旧依赖。
4. bridge 首次导入前拿共享 writer.lock（等待最多5s），读取一次 selector，先核并捕获整闭包字节，再按顺序载入全部模块，拒绝异闭包缓存。释放加载锁后才运行原 main，因此不把网络投递/业务锁拖入安装锁；每进程继续使用已选完整版本。
5. 核旧遗留前像、bridge及新整包，expected-bytes CAS切 selector到new，终态 ACTIVE_NEW。旧/新代码均保留。两个未改 launcher（wrapper import及直接CLI）自然经过同一入口，原维护消费者/调度/发送者不改。

该CAS的写者模型是**所有合法发布者共享稳定锁**的本地POSIX/fsync/同目录rename；不宣称Python的hash-check→rename能阻止无视协议的任意管理员写者。协议检测到漂移不授权覆写。旧未桥接入口无需主动拿新锁：首次迁移靠保留其旧依赖路径避免混闭包。

## 中断与恢复

recover按**实际文件/指针**判定而非盲信最后日志phase：入口仍是精确原件则记录 RECOVERED_ORIGINAL_OLD；入口为精确 bridge、旧slot完整且selector是精确old/new时，CAS恢复old并记录 RECOVERED_OLD_CLOSURE。未知入口/指针、漂移旧依赖、未知descriptor停止，不假修。保留阶段原件和事件，不删代码代失败。恢复影响未来加载，不撤销已经捕获完整new的进程，也不“回滚”已经发生业务结果。

无需新审阅的未来signature才能构造此候选；本协议没有签署/资金/研究授权作用。正常/失败/UNKNOWN旧票费用保持原样。它不写report、seal、revision、delivery、控制queue，不补发历史报。

## 限定验证与交付

限定命令 `PYTHONDONTWRITEBYTECODE=1 python -m unittest -v test_publish_load`：12项通过。包括两真实入口形状、迁移前已打开旧脚本的延迟导入、16并发只见整old/new、3+2前像/5候选冲突、双发布者CAS、5次硬中断恢复、未知状态不覆写、缓存/源码漂移拒绝，以及真实固定三旧/五新模块的只导入身份检查。另两项验证writer/load锁超时不会进入业务main。没有执行实际 producer maintenance、生成或发送、SDK/Provider、交易。

首轮3恢复失败来自 bridge repr 对dict顺序不稳定，原输出 tests-initial.txt 保留；规范化JSON后修复，不改生产守卫。实际五模块仅临时复制约420KB源码，未复制大数据/环境。

review/operating_report.bridge.py是由固定contract生成的**精确待审入口字节**，不是已安装脚本。它的SHA和spec_id在source-index.json。运行工具 closure_publish.py需同目录 bridge_template.py；probe_import.py只做producer import ABI和原wrapper静态源核验，绝不调用业务main。

Mac接续详见onsite-handoff.json：原两实际venv下相称隔离接口资格/独审，核加载路径、元数据可见性、owner/group/mode、锁及恢复终态后由原现场责任者集成。不得因候选通过而宣称已采用，也不增加费用票/交易门槛。已有Root非金融决定沿原职责适用，Cloud未作生产写入。

首轮 e3da245/3034735 已在Git保全。收尾自检补了10s/5s锁等待上限，最终采用本bundle的lockbound-r1 contract及新spec_id，不把中间版本当最终采用依据；未安装过任何版本。
