# Hermes 0.22.0 实际采用

同一 Mission 的限定升级范围，非整批完成。官方提交 `e06df9c2eae6901f4c88f464e0ae6e753c0428b8`、实际 PID1168706/start65034446、PM27c9158dc9ed6c2a、原 HOME/WAL 已读回。19:34:24 UTC（10月15日04:34:24 JST）只解除本事务 owned hold；随后实际 running、QQ 同进程 connected。

`NATIVE_REVIEW.json` 为未参与实现的 Hilbert 实际裁决；`MAIN_NATIVE_REVIEW_CONSUMPTION.json` 记录其消费，不代签。当前库 inode、schema31/FTS3、服务及 DropIn 保持，未复制或回滚数据。正常 stop 1.93秒，原数值日志、失败抽取及纠正链分别保留。

`runtime/` 是固定且经独核的切换支持和 pins；仅原现场 Main 使用既有安装、锁、事务、正常停止和 CAS。旧217 source/PM及物理216 SDK消费者仍保留；不能靠版本名清空或用旧快照覆盖当前写入。

历史 FTS 三触发器与 fresh 小库不同、retired key102939存在。此风险并非217到220的新逻辑变化，但未来写兼容尚未获证；见静态诊断和真实只读取证。初次 oracle hash 断言失败不改为通过。不能凭本接受票删 key、换 trigger、重建、checkpoint或改生产数据。

`INDEX.json` 绑定原件。[Google01原件](https://drive.google.com/file/d/1EI3q8D-GcXnjGXUhWy25gGlmo1geaUoD/view)129849B及16成员已全文读回，外层SHA256 `7621b14b80ab3c6c5284c808bec3ebc4a1bb0050c13c495e4528931bf767861f`；Hub同内容托管另核。Dots消费和摘要镜像另留后置回证。新资源/研究 grant、经济结果、24小时产量及无人接续均不在本次接受范围。
