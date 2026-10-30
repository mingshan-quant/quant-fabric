# 工程导航

入口：[AGENTS](../AGENTS.md)；规则：[SOP](../SOP.md)；职责：[ROLES](../ROLES_SCOREBOARD.md)；工位定义：[PIPELINE](../PIPELINE.md)。

- `core/producer/`、`core/runner/`、`core/dashboard/`：当前工厂循环、输入、研究与看板；先按实际加载回证取版，不凭目录或Main最新值推断已采用。
- `producer/`：节点安装合同、公共算法与保留科学实现；`executor/`：Hub收件、执行、风控及对账。跨机边界先读[接口合同](../producer/INTERFACE.md)。
- 当前树有 `adapters/windows/`，没有 `adapters/macos/`；macOS适配仍在旧Mini候选，未并入此树，实际采用UNKNOWN，不复用Windows路径。core入口为[父循环](../core/producer/loop.py)、[研究入口](../core/runner/research_item.py)；平台层按节点清单隔离。
- Main读认证原账后串行集成；代码审查只读冻结模块；云端只做固定仓库切片，均见AGENTS与ROLES。

人读仅[02](CURRENT_STATE.md)与日报；[01事件目录](https://drive.google.com/drive/folders/1wdRiIE_6JuX11L4tEW72pMBI0QxcN-Cn)保Owner原话和原错，机器原证留受控原位置。发布与恢复读[发布索引](RELEASES/index.json)、[执行手册](../executor/USER_RUN.md)和[历史](HISTORY.md)，未知结果按S11/S12/S29；[1927回证](sop/R53_SOP_AUTHORITY_SWITCH_RECEIPT.json)只证明10/29历史规则切换；本次新header/入口待新固定发布与真实回读回证，不证明已激活或业务采用。
