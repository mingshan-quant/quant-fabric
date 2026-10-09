# Worker160 候选恢复边界

本文件仅为候选恢复定义，不执行发布、降级、claim、重派或生产状态恢复。

## 受保护基线

原件位于同级 `../worker159-candidate/`，本次未修改。

| 对象 | SHA256 |
| --- | --- |
| 159 ZIP | `56ad629ffdfa1211df4c2cdef5e17e8de13a08032eed9b811b824e2180f89d80` |
| 159 manifest | `0e1447f16fb8ae748f81dda29b0aee8db6228ea8f4f5571967b8cd4f193f6d74` |
| 159 client | `8b2fca9d1f7abdd269c748ebde48bd7ef16c5ecdd3b473015e2b87d66715c932` |
| 159 publisher | `874f4c7bfcc8ba75387b46f081018674740121af71b554b4ba96b3ee4bf6c5f7` |

Main 11:40进度原件报告159已自然运行、006已失败；这是本次复用的现场来源，不是Builder新增SSH采样。006的失败、费用与结果必须保留。快照003和私有维护003至006均不得由本候选重派。

## 后续有权发布者的恢复条件

1. Ampere完成包及唯一007适用独核后，Main才能处理现场发布。当前没有生成真实review或publication凭据。
2. 发布前必须重新核实际canonical ZIP/manifest、159源码、空闲和generation；其他版本或在途漂移必须停止，不强改CAS。
3. 复用原package锁与control-cycle锁；publisher原事务保存159 ZIP和manifest前像、PREPARED/NAMED_STAGED/COMMITTED阶段。不得把仅下载或pending activation当原生通过。
4. publisher中途失败仅沿同一事务与精确hash对账恢复；本次隔离模拟覆盖ZIP已替换而manifest仍旧的中断及重入，不代表现场已发生恢复。
5. 160加载后若出现回归，Main先固定运行任务/租约及新结果，按原维护路径恢复159运行代码与配套manifest。禁止以旧账本/整盘前像覆盖新写入，禁止借回滚再执行006或消费第二次007。
6. 即使回到159，本次~路径问题仍可能存在；不得通过宽放信任、ACL、Microsoft发布者或member验证使其通过。保留失败证据并退回原Cloud。

本次没有创建新的生产回滚程序，没有退役159，没有接触Hermes恢复窗口。
