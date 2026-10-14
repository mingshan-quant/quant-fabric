# 原生零模型 issuer 两阶段装配

本闭包将已接受的 intake request 准备器接到现役 READY 的原 11 字段 ABI，再将真正 enrollment receipt 接到原有限 epoch-once 的 13 字段 ABI。没有新 signer、调度器或任意命令桥。Main 独占生产发布与现场运行；本包不会修改 Worker187、shared180、API 或现役 RUN。

## 可运行入口

以单独短进程运行 Python 3.11+；本机验证为 CPython 3.12.14，未冒实际 Hub 3.11.15 成功。所有 spec 引用均为 root 相对物理路径与 SHA256 两字段对象，spec 自身也须精确 hash；HOME 为 root 内真实绝对目录。

```
python -B runtime/build_native_issuer_assembly.py --root /opt/quant-fabric \
  --phase enroll --spec-path <已冻结的八字段spec相对路径> --spec-sha256 <原字节SHA256>
python -B runtime/build_native_issuer_assembly.py --root /opt/quant-fabric \
  --phase advance --spec-path <已冻结的十字段spec相对路径> --spec-sha256 <原字节SHA256>
```

成功输出 `native_issuer_assembly_result_v2`，包含 config、精确 config_utf8/bytes/sha256、下一原入口与 activation 边界。stdout 是候选数据；入口只读，不写配置、不建 READY、不登记 Registry、不签 grant、不派任务。失败 exit2，stage 与有限 predicate 保留，禁止自动重试；原文字、路径、argv、token 不导出。`CONTRACT.json` 固定全部字段、枚举及安装映射，不需猜字段。

enroll spec：home、python、bootstrap、source_scope、owner_scope、request、owner_source、wait_seconds。wait 是真正整数 1..120。request 来自已接受 R1 准备器且原始字节一致；Owner 是原 14122B /4acbb…；source_scope 使用本包 SOURCE_SCOPE.json 原字节，十件 control 精确装至其内容寻址 issuer-source-211417…/runtime。owner_scope 只绑定该目录 hermes_deterministic_intake.py，import_modules 为空。READY 脚本原 07bb… 与 current HOME 脚本一致时复用，不用本包生成假 current Root 或 signer。

advance spec：home、python、bootstrap、profile、owner_scope、issuer_entry、manifest、delegation、epoch、wait_seconds。epoch 为 1..32，wait 为 1..3600。delegation 必须是 enrollment 后真正当前指针的同一 ref；本装配检查 ref 与完整 manifest/RUN/plan/owner 语义，原 native issuer 在调用时继续 HMAC、Registry、Root、运行身份和资源检查。profile 和 issuer_entry 是真正已冻结 RUN control 图，不能用十件 intake 控制源替代。没有 future grant 输入。

## Main 原维护链的分阶段采用

1. 沿现役 source publication 只安装隔离十件 control、source_scope/owner_scope 和原 request。ROOT、signer、Registry 与旧费用均保留。每个目标存在且相同身份则复用；异物/UNKNOWN 则保留拒绝。精确配置输出按原保护公布至 `09_configs/deterministic_issuer_ready.json`。
2. 原 Hermes 创建 paused once/no-agent 的原 `HOME/scripts/zero_model_intake_ready.py` 任务，先核 READY 的真实 parent/pid/start/exe/cgroup 等身份，再由原 activation 绑定 current Root、request、python、source pins。Main 在此使用原治理链；本装配器不调用 execve 或 signer。已有 READY 或不明结束保留占用，不覆盖或同任务重跑。
3. 实际 enrollment 产出真正 issuer pointer/receipt 后，准备 advance spec/config，按原HOME脚本 `finite_epoch_native_once.py` 的 paused once/no-agent 原入口采用。E-300..E 只 prepare 一次；E..expiry register 同一 signed grant。prepare/register attempt 先占用、失败不回收、不换 grant。中断沿原同签名/同 intent/Registry CAS 恢复；不明 attempt 保留 UNKNOWN，不盲 replay。
4. 原 register、observer admission、claim 和 typed Worker 消费仍分别检查真正资源。配置/READY/source review 不能当此链已完成。

## 当前供给原件的实际作用

Main commit60f100… 的 policy/material/migration 已按原 bytes、SHA、Git blob 接收。policy expires_at=2026-10-07T13:49:29Z，绑定历史 Worker132/SOP2.14.8；material 已暴露；migration 的 new_allocation/refill/refund/promotion=false。它们是旧前驱与历史语义，不能授权 Worker187 或重开旧票。

原 research_deterministic_grant.advance_epoch lines502..518 已支持此 legacy policy 到期后取新委托 epoch1。它仍要求真正新 delegation、plan/catalog、原 Registry preimage 与 fresh runtime_resources，再经原签名发行/登记；BUDGET_COMPLETE 或旧 enabled 标记不代替这些条件。本包不更改原分支，也不添加模型收费许可。Asia/Shanghai06业务日共享100CNY保留原账；程序零模型不推导总费用0。

## 实现与验证边界

三件 native 原文件与十件 control 原文件不改字节。原 build 对 interpreter 的128MiB一次 discarded Expr 用 call-local 原 READY streaming verifier 精确替换；其他原字段和完整数据读取不改，避免在普通1MiB读窗内缓冲整个解释器。普通读窗仍512件/64MiB、每件1MiB、单链稳定物理身份；原解释器单独有界。source/Code 检查及有限拒绝都保留。

原独核8eb…审查13作者/13独立/3流式案例。之后仅新增冻结失败枚举与投影，必须以 FINAL_DIAGNOSTIC_DELTA_REVIEW.json 对应新源身份采用，旧报告不冒最终hash接受。新故障投影11作者例覆盖源谓词、JSON/类型/缺件/权限/OS未知及秘密字符串拒导；未执行 native、Provider 或 Windows。

仍未完成的工程不伪装成 Main 未来填数字：typed Job/health/continuation 私有源切片独核中；FT9成本与旧FT8 IO无合法交集需要真正迁移消费者；完整CP/day资源/父效果生产接线在原第二writer继续。本包可独立准备/采用 enrollment 源阶段，不要求未来D成功receipt；原实际 grant 与研究执行仍要有效资源。跨有限 plan 耗尽后的新catalog/delegation持续供给亦需后继实现，不以本32epoch最大值冒无人持续闭环。
