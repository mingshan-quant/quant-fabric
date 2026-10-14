# 0.22.0 当前全文索引限定恢复

截至2026-10-15 05:47 JST（原UTC2026-10-14 20:47）。本阶段实际完成、独立接受并恢复运营；不是整批Mission或经济资格接受。

- 现役仍为官方0.22.0/e06df9c2、原PM27、原HOME及同一数据库inode64771/2780840。新进程1179115/start65569620，原服务running、QQ同writer connected；API/daemon/SSH443/crond保持原PID。
- 历史三trigger/旧高水位102939并非本次升级新增。一次原子事务把五个base-FTS对象对齐官方布局736d226a...，rebuild及rank-1检查通过，再清旧key。schema31/storage3保留，不写canonical消息，不回放旧数据库/WAL，不改CJK/trigram。
- 实际事务85.909秒、原生退出成功；CPU累计19.445秒。内核读回memory+swap合计1GiB、CPU50000/100000、pids64、整盘253:0双向各16000000B/s。不是swap=0、独立吞吐基准或硬盘配额证明。
- 外层SSH提交返回255保留。随后只读确认同unit实际运行及known-committed终态；没有第二次启动或恢复。瞬态unit消失本身不被当作成功证明。
- [独立原生票](reviews/NATIVE_REVIEW.json)135479b3...接受限定恢复及同220运行。Main实际消费后，经原精确身份入口仅释放本次hold2b80b69d...；没有删除其他保护。
- 当前只读FTS查询实际完成，未导出消息；重启后布局再次读回一致。后续自然经营、经济研究及长期吞吐另验。

[INDEX.json](INDEX.json)固定40份源码/审阅/原生原件，不包含本说明及索引自身。`runtime`是此一次恢复的固定Hub闭包，路径/数据库/源身份及资源保护都受限，不是可任意重跑的通用维护脚本。原R1/R2拒绝与反例沿`source-evidence/REVIEW_COUNTEREXAMPLE_INDEX.json`保留引用；旧记录未改写。

本阶段不产生新经济结果、研究grant、资金授权或费用清账。原Root/财务HELD与UNKNOWN继续；Google01、Hub、Git、Dots消费和Obsidian摘要的后续覆盖分别留证，不能互相代替。

01原件包[1ad5Z5xVTMnddiKoMxUBcbgva5K0z6PqS](https://drive.google.com/file/d/1ad5Z5xVTMnddiKoMxUBcbgva5K0z6PqS/view)共42件、241066B，SHA2566d00e2b8...。20:49:56 UTC全文等字节读回，Hub同内容保存；本Git说明后来补此发布回证，01内原始说明前像保留。详见[Google全文读回](GOOGLE01_FULL_READBACK.json)。
