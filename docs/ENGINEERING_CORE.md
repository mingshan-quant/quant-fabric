# 工程导航

入口：[AGENTS](../AGENTS.md)；现役规则：[SOP](../SOP.md)；职责：[ROLES](../ROLES_SCOREBOARD.md)；工位定义：[PIPELINE](../PIPELINE.md)。

- `core/producer/`、`core/runner/`、`core/dashboard/`：当前工厂循环、输入、研究与看板；先按实际加载回证取版，不凭目录或Main最新值推断已采用。
- `producer/`：节点安装合同、公共算法与保留科学实现；`executor/`：Hub收件、执行、风控及对账。跨机边界先读[接口合同](../producer/INTERFACE.md)。
- 平台适配按节点清单核实；现有 `adapters/windows/` 不等于Mini必装层。Mini运行候选限定core、macOS适配和固定ARM64引擎；尚缺的适配须如实列差额，不复用Windows路径。
- Main读认证原账后串行集成；代码审查只读冻结模块；云端只做固定仓库切片，均见AGENTS与ROLES。

人读仅[02](CURRENT_STATE.md)与日报；[01事件目录](https://drive.google.com/drive/folders/1wdRiIE_6JuX11L4tEW72pMBI0QxcN-Cn)保Owner原话和原错，机器原证留受控原位置。发布与恢复读[发布索引](RELEASES/index.json)、[执行手册](../executor/USER_RUN.md)和[历史](HISTORY.md)，未知结果按S11/S12/S29；[1927回证](sop/R53_SOP_AUTHORITY_SWITCH_RECEIPT.json)证明Git规则已切换，不证明新代码或业务已采用。
