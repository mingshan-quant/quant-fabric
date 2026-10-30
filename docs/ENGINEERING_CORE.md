# 工程导航

入口：[AGENTS](../AGENTS.md)；规则：[SOP](../SOP.md)；职责：[ROLES](../ROLES_SCOREBOARD.md)；工位定义：[PIPELINE](../PIPELINE.md)。

- `core/producer/`、`core/runner/`、`core/dashboard/`：当前工厂循环、输入、研究与看板；先按实际加载回证取版，不凭目录或Main最新值推断已采用。
- `producer/`：节点安装合同、公共算法与保留科学实现；`executor/`：Hub收件、执行、风控及对账。跨机边界先读[接口合同](../producer/INTERFACE.md)。
- 当前树有 `adapters/windows/`，没有 `adapters/macos/`；macOS适配仍在旧Mini候选，未并入此树，实际采用UNKNOWN，不复用Windows路径。core入口为[父循环](../core/producer/loop.py)、[研究入口](../core/runner/research_item.py)；平台层按节点清单隔离。
- Main/只读审查/云切片的路径和权限按AGENTS与ROLES分流。

运行事实见[02](CURRENT_STATE.md)；[01事件目录](https://drive.google.com/drive/folders/1wdRiIE_6JuX11L4tEW72pMBI0QxcN-Cn)保原话与原错，机器原证留受控原位置。发布与恢复见[发布索引](RELEASES/index.json)、[执行手册](../executor/USER_RUN.md)和[历史](HISTORY.md)，未知结果按S11/S12/S29。规则权威与本轮待发布状态见[版本回证](VERSION_RELATIONSHIP.md)，不证业务采用。
