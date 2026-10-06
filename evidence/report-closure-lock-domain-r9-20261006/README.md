# 日报闭包真实目标锁窄修 r9

同一 Source24 原任务/分支，只返修独核的跨spec排他漏洞。r8 payload5593cc2 / metadata b4da9e4 全保留；不重作者12项/r7业务，不生产采用。

## 反例与最小差异

原r8每个spec目录有writer.lock。两个不同合法spec均调用publish，相同live/旧前像；各自暂停于atomic第二次真实入口前像读取后，A完整ACTIVE_NEW，再放行B，B覆盖A bridge且也返回ACTIVE_NEW。复现没有管理员越协议写，确是锁域错误。

r9将锁固定为实际同一live下 `.qf-report-closure/entry.lock`；不同spec仅保存slot/selector/descriptor，不能另开排他域。publish、recover及导入前reader共用目标锁。失败者拿到目标锁后再读真实前像，已是另一bridge则拒绝，不覆入口/指针。原五模块捕获顺序、旧依赖不改的首次迁移、业务main锁外运行与10s/5s等待限额保持。

inode规则：代码不替换、不删、不截断目标锁，open用O_NOFOLLOW；比较FD/命名regular inode及当前canonical live目录device/inode，持锁后和共享提交前再核。descriptor保存首次创建的target lock/live identity，fresh loader/recover也拒绝后来的regular inode替换；不是仅“当前打开文件等于当前名字”。错误不赋修复权限。

路径规则：要求实际canonical live；symlink和未规范化词法别名在写前拒绝，尾斜杠规范化。锁跟随物理live目录树的固定entry名字，不依赖spec_id或候选SHA；同一物理目录树的相同入口必经同一family lock。不同真实目录入口是不同目标；不泛化到任意路径的分布式锁。

## 限定验证

6项新窄测通过：旧r8真实读后暂停反例；新r9跨spec只一个ACTIVE_NEW；两实际入口形状合成正向；foreign spec恢复不覆当前bridge及所属spec恢复old；live别名规则；锁FD/历史inode变化拒绝。只导入旧test模块的fixture定义，不运行作者12；真实业务源码正文不重复出包。所有操作临时Root与合成tag脚本，无Provider/真实生成/发送/生产。

本包有完整新manager/template及其由closure-contract生成的review bridge字节；五业务源码、原source/launcher/import-probe通过source-index绑定原Git。原r8 per-spec-lock代码已被反例否定，不能作为r9的合法并发publisher；这不是把失败者称管理员，而是版本化替换该已证缺陷接口。任意此前已安装bridge不满足首次迁移旧前像，必须停，不能拿新spec跳过CAS。Mac原在途只隔离资格，继续禁止生产。

限定命令 `PYTHONDONTWRITEBYTECODE=1 python -m unittest -v test_cross_spec`。QF_REPORT_R8指原r8目录；该fixture依赖和原源码身份均在原manifest，不重复运行其suite。Mac按onsite-handoff完成真实两venv相称新接口独验/资格；非金融原决定不变，不新增费用或权限，也不自签。
