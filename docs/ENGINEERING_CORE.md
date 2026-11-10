# 工程导航

入口：[AGENTS](../AGENTS.md)；现役唯一规则：[SOP](../SOP.md)；写面与审查：[职责](../ROLES_SCOREBOARD.md)；工位：[PIPELINE](../PIPELINE.md)。

共享算法：[producer](../core/producer)、[runner](../core/runner)；平台入口：[producer](../producer)、[executor](../executor)。Mini执行见[Node入口](../producer/node_runtime_v1.py)及[运行上下文](../producer/runtime_context_v1.py)；实际加载与业务读02和原回执。

采用/恢复依S11/S28、[历史](HISTORY.md)、[重建](REBUILD.md)及原回执；软件退役与物理状态分报。

本机测试复用实际引擎的解释器、依赖可见性与启动选项。Node接班入口的`-I`不能直接套到依赖镜像用户目录的引擎测试。导入失败先核`sys.path`和现役导入结果，不盲装包、换解释器或改夹具。
