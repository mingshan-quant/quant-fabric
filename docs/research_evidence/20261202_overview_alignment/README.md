# 总图同步便携交付

基线：`f5ea133e315e1f3dcc78576be612edadaaa6599f`。原S24、README、图源和SVG已按Git blob核同。此包共7个文件；[manifest.json](manifest.json)区分已交付文件、仓库来源和尚未生成的SVG。

## 已交付

- [overview_source_only.patch](overview_source_only.patch)：只改图源4个节点标签，已通过`git apply --check`。
- [candidate/docs/overview.md](candidate/docs/overview.md)：候选完整图源，目标仓库路径为`docs/overview.md`。
- [candidate.mmd.txt](candidate.mmd.txt)：从候选Markdown中原样提取的Mermaid文本，扩展名采用仓库允许的`.txt`。
- [mermaid-config.json](mermaid-config.json)：保持`htmlLabels:false`。
- [render_diagnostic_excerpt.txt](render_diagnostic_excerpt.txt)：前次缺工具回执的相关原文摘录；没有重新执行或伪造完整日志。

图源把开发窗双费及资金费后净正、前视/递归通过直接接到签包最小额取数；取数不加码、不计经济资格。留出确认与同包模拟盘保持并行支路，经济晋级及加码另验。所有节点、边和边标签不变，没有把新架构作为首次取数前置，也未改历史日期或来源。

## SVG状态与具体阻点

**SVG尚未生成；source-only补丁不能单独作为总图更新完成的依据。** 原README实际引用`docs/overview.svg`，须与图源同批交付。

前次环境核查已确定：`mmdc`/`@mermaid-js/mermaid-cli`未安装；`/usr/bin/chromium`包装脚本无法找到`/usr/lib/chromium/chromium`并以127退出；Playwright所指三种浏览器二进制也不存在。已安装Mermaid核心的渲染尝试在浏览器启动阶段失败。具体回执见上述摘录；完整stdout/stderr未另存文件。此包不携带或引用旧的尝试脚本，也不要求安装依赖。

## 原施工者重生

在已有可用`mmdc`的原构建环境，将工作目录切到**本交付目录根部**，使用已交付的相对路径：

```sh
mmdc -i candidate.mmd.txt -o candidate/docs/overview.svg -c mermaid-config.json
```

此命令在当前缺工具环境未成功运行，不冒同环境验证。预计新增产物为`candidate/docs/overview.svg`；它不是当前7件交付之一。生成后核四个标签、无`foreignObject`、冻结候选到签包的直达边以及留出/模拟的并行支路，查看实际布局，再将候选Markdown和SVG作为仓库`docs/overview.md`及`docs/overview.svg`同批交Main。保留实际工具版本和构建输出，不另加审批或等待门槛。
