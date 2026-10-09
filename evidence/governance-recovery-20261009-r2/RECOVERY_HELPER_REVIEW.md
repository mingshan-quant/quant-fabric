# LIMITED CALLER GO

只读审查 `../preserve_recovered_disposition.py`，SHA256 `c90ad8aaa97dac3a51f914e9e3de3a54d24a0e3982f259e7d57a585735a765ce`。未发现本次附加保全/原comment收取路径的决定性安全或正确性缺陷；可以在已验证的Hub原运行环境以正常Python模式执行。未运行helper，未调用Provider/SDK、未远端写入、未追加fixture。

- 固定证据：14-17、51-75行固定final/协议报告/旧receipt/kanban模块hash；raw与SDK原件摘要通过已固定receipt/report绑定。已核指定Huygens报告实际hash为 `3c99e6fbcb9884f5d3d2e0abb852e1d51bb77b6f24338572ccc9d150e24dde3d`。raw/SDK文件只读验hash，不解析或导出reasoning。
- 保全：28-47行限制原件路径、owner、单链接、大小，并以EXCL/NOFOLLOW/0600/fsync创建或逐字验证；76-97行只附加final副本和recovery receipt，保留原失败收据。不存在覆写原费用ledger、taskclaim/body、签名、Registry或规范化资源的代码。
- 收取：98-123行固定目标t_6d3eba11及final marker，复用原kanban write_txn/add_comment；事务中查重、逐字验证既有body，task前后完整行相等，提交后comment读回。124-137行分别create-only保存首次与replay收取结果；原comment API行为复用此前caller核验，不重复其源码总审。
- 信息边界：comment只包含recovery元数据及hash/path；不包含final正文或SDK reasoning。原条件资源批准及无grant状态明确保留；不等于已修复原费用guard/ledger。

执行条件：`PYTHONOPTIMIZE`未设置且不能使用`-O/-OO`，否则本helper的assert核验会被关闭。固定原件/hash不匹配、既有附加文件冲突、目标task缺失、模块pin不匹配时停下；不能覆盖/清理原件后重试。若文件保全或comment提交后本地退出，可能已经留下附加原件/comment；不据退出码声称未收取，按原marker读回或幂等重放。本helper无Provider调用，因此不存在由本地退出推定Provider已停止的动作。

此GO仅覆盖本hash版本的恢复保全helper，不覆盖未来资源绑定、qualification、签署、研究派工或账务归因。资源忠实映射另见本目录RETURN_TO_MAIN.md。
