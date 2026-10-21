# ReaderR2、RUN341与Native391源码

本次只前向维护源码：相对已合A3，Root101中7件改变、94件保持原字节。变更为Reader/查询/绑定/预引擎4件、g354a、issuer的g摘要和loaded的INDEX摘要；API、Worker213、策略、行情及成本facts保持。Native391复用当前RUN中相同的10件字节，只更换g，不建立第二调度。完整父/新摘要见[前向清单](../evidence/root101-owned-v2-combined341-source-forward.json)。

新RUN地址`341b36e4f95b64cd95fc8a971c63151d5b9cb221b9a4248526b47f2403b93ae7`，profile`1e8e9b06006927019b6868fc92b2d2fa7f9e0350f9ad185018259cde45b2fea6`，Native地址`391172a7be240478540e0f5d80f404ae77c54f7760228e81de6cc7f2006b7520`。f66a构建器新增为`build_original_threeleaf_subject_R2.h_recovery.Source.py`，旧900构建器原件保持。

有限控制operator831b及R10 daemon hook a055连同原作者清单、Main/非作者评审入库。它们是可核源码，不能据此认定原服务已加载、资源已签发、任务已消费或后继已执行。实际采用仍读[02](https://drive.google.com/file/d/1qsrLm6tpgKmN-vxbxAIKIu2fqib5U1bl/view)和机器原件，不自动运行控制程序。

现行CI精确使用CPython3.11.15，setup-python锁官方v5.6.0提交`a26af69be951a213d495a4c3e4e4022e16d87065`，保contents:read、无生产Secrets和固定checkout。构建/合同检查仅读原字节并编译文本；单独的隔离Source Loader测试仅在重建临时树中加载声明，禁止读秘密、网络/子程序及写文件。Reader回归使用原Kernel的临时SQLite；hook19例只创建本测试拥有的有限本地子进程。它们不执行Hub/Windows业务或提供Root权限证明。

旧A3原件、回证、构建器与测试文件不改。依赖旧canonical源码的A3重建/闭包测试保留为历史，在当前CI中由RUN341重建/资格与负例替代；旧900边界两个用例仍单独运行。旧验收不改签为新版本通过。

从仓库源码重现原算法、INDEX、profile、101源与Native10，输出须位于仓库外且尚不存在：

```sh
python3.11 -I -B -S tools/source_build/owned_v2/rebuild_combined341_RUN101.py --output /absolute/existing-parent/new-source-tree
```

本地两次输出逐字节相同。生成的118文件是离线重建树，不是原Root117项交付tar，也不计研究产量；大包、行情和业务产物不入Git。T_run、旧账、失败任务/未决占用和真钱边界保持。固定SOP2.19继续，SOP2.20冷读0/24，未采用。
