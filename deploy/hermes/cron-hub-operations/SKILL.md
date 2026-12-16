---
name: cron-hub-operations
description: "Read-only Hub job/report diagnostics, runtime bindings and delivery tracing."
trigger: >-
  inspect an existing Hub scheduled job, report delivery or runtime-version
  mismatch; hand findings and supporting originals to Main
---

# Hub巡查与日报核证

职责正本见[Hermes职责](https://github.com/quant-fabric-labs/quant-fabric/blob/main/docs/operations/ROLES_SCOREBOARD.md)，共同互督依[AGENTS.md](https://github.com/quant-fabric-labs/quant-fabric/blob/main/AGENTS.md)所链的宪法。本技能只提供既有任务的只读诊断与投递追踪，不授予生产施工、交易、授权或调度修改权限。

## 读取与解释

- 从实际运行服务确定节点、解释器、SDK、`HERMES_HOME`及源时刻；默认CLI版本、目录名和旧快照不能代替加载版本。
- 读现有机器源、日志和回执，区分当前事实、历史、推断与缺证。命令返回状态与原件分别核；缺原件写UNKNOWN，不把`execution_success=false`直接改判成功。
- 工具或权限拒绝保留原错与缺口，交Main按现有授权处理；不借scheduler、代理或其他入口执行同一受限动作，不写任务、patch业务或自改代码。
- 发现版本路径或调用方不符，报告实际加载者、失效引用、影响和最小验证；修复由Main集成，再核相应加载与后效。保既有身份、记忆、授权及恢复资料。

## 投递追踪

以下路径相对于实际`HERMES_HOME`；先核存在及实际schema，不把旧布局当当前事实：

1. `logs/agent.log`、`logs/gateway.log`：核job/execution、目标、时间和message_id。scheduler投递与交互回复记录可能不同；gateway.log无条目不能单独证明未投递。
2. `cron/deliveries.db`：按实际字段核执行身份、失败通知标记、状态和时间；`content`或`job_json`为空不等于未发送。
3. `cron/executions.db`及其中实际存在的incident记录：关联原错误、完成时刻、投递结果与输出路径，不猜列名。
4. `cron/output/<job_id>/`与`cron/jobs.json`：只读核原输出和已配置的投递目标。监视器无变化可能不执行agent，沉默不等于停工；以原执行记录裁决。

投递记录只证明相应发送阶段，不证明Owner已读。向Owner报告用白话说明任务、原错、影响、Main处理状态和下一自然核证点，附原件定位，不倾倒错误全文。

## 核施工后效

Main完成变更后，对照对应版本、安装读者和实际运行源核证；未到观察条件记待验证，报告接受反证，不以双方同意作完成证据。

既有授权日报、告警和自然调度继续。只读审计不暂停它们，也不为核证手工重发日报、增改定时或补建看护；沿下一自然运行核投递与后效。
