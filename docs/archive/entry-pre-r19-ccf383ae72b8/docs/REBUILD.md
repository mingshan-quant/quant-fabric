# 隔离重建与核验

先离线核源码，再按需要重建依赖，不启动原系统。只在独立 clone 与克隆外 `.work` 操作，不在 Mac 项目根或 Hub 生产路径执行；本次文档任务未执行下列命令，Main 将执行原生 clone 和隔离测试。

## 1. 先核来源与输入

Source of Truth 是 `evidence/source-manifest.json` 的 `entries` / `aliases` / `exclusions` / `vendor_installations`，不是目录名。核原路径到仓库路径、SHA256、大小、时点和部署/候选/历史身份；支持文件对照 `evidence/support-artifacts.json`，规则/状态对照 `docs/SOP-2.15.md` 与 `docs/STATUS_20261002_0324_BJT.md`。

原件未删除；两份凭据审查文件见 `evidence/publication-quarantine.json`，内容不发布，外部原件保留。缺文件、身份不清或 hash 不符时停止相应步骤，不从活库/秘密配置补齐，也不将隔离文件混入恢复树。

在独立 clone 根准备实际 venv。`ROOT` 是 clone，`WORK` 是其父目录下的独立 `.work`，不属于发布源码；使用新的工作位置，勿覆盖既有环境。离线标准库层支持 Python 3.11—3.13，生产 API 快照层使用 3.11.15；缺少适用解释器时在授权的隔离环境安装，不替换系统解释器。

```sh
ROOT="$PWD"
WORK="$(dirname "$ROOT")/.work"
python3 --version
python3 -I -m venv "$WORK/stdlib-venv"
PY="$WORK/stdlib-venv/bin/python"
"$PY" -I -B "$ROOT/tools/baseline_guard.py" verify "$ROOT"
"$PY" -I -B "$ROOT/tools/baseline_guard.py" scan "$ROOT"
"$PY" -I -B "$ROOT/tests/test_baseline_guard.py" -v
```

校验器与该显式测试只用标准库；测试使用合成临时 fixture，不导入业务脚本。`verify ROOT` 核源码完整性，`scan ROOT` 扫收录边界；保留各命令输出/退出码，失败不得称合格。扫描通过不是绝对无秘密保证，也不是生产接受。

## 2. 恢复来源布局与静态编译

按 manifest 选择实际原始目录前缀 `ORIGINAL`；`NEW` 必须是尚不存在的 `.work` 子目录。工具会按 `entries` / `aliases` 校验 hash、恢复已收录去重别名并返回 `deployed=false`。不会删除或覆盖仓库外原件，不承诺恢复已隔离文件或未收录 vendor delta。

```sh
# 示例前缀须与 manifest 的 source 字段核对。
ORIGINAL="/opt/quant-fabric/10_scripts"
NEW="$WORK/hub-source-restored"
"$PY" -I -B "$ROOT/tools/materialize_sources.py" --repo "$ROOT" --source-prefix "$ORIGINAL" --out "$NEW"
"$PY" -I -m compileall -q "$ROOT/runtime" "$ROOT/candidates" "$ROOT/archive"
```

`compileall` 不执行业务模块，生成的 `__pycache__` 不纳入基线。静态编译与布局恢复都不是部署，不追加运行入口、QQ 探针、模型请求、交易配置或全仓库测试。

静态编译通过只证明当前解释器可编译，不证明依赖完整、配置有效、兼容生产或候选已接受。记录解释器版本、命令、退出码与失败文件，不把历史测试数字当本次测试结果。

## 3. 依赖与定向单元测试

- 已捕获 `deploy/requirements-api-snapshot.txt`、`deploy/requirements-hermes-snapshot.txt`、`deploy/systemd/` 定义及 Hermes `third_party/hermes/pyproject.toml` / `uv.lock`。API 与 Hermes 快照不同，不能合并当一个环境，也不能把 systemd 定义复制/启用视为重建步骤。
- API 全环境重建是可选层，不是标准库验证的前置依赖。先核 Python 3.11、OS/架构、wheel/系统库及网络/存储预算；必要网络安装在已授权独立环境执行，并记录不兼容项，不能无记录改 pins 或覆盖现役环境。
- Hermes 后续按固定上游及锁文件在另一个兼容环境重建；Freqtrade `2026.8` 固定 `9f10e357a93c1dcf10c2a2b367659214d89c073e`，已有 `third_party/freqtrade/project.patch`。获取上游/安装依赖不等于接受补丁或启动交易；安装 hook 也须核对副作用。
- 主任务逐一检查测试模块、传递导入、初始化及 fixture，确认不触网、不发 QQ、不调用模型、不下单、不访问活 DB 或生产路径后，才选定安全单元模块执行。
- 禁止无边界的 `unittest discover`、裸 `pytest` 或“所有 Python 测试”批量运行；已审查的 `tests/test_baseline_guard.py` 可按精确目录和模式运行。不能因文件名含 `test` 就判定安全。

平台兼容性与安装范围确认后，可选 API 完整快照重建示例（不是本次执行或自动部署）：

```sh
python3.11 -I -m venv "$WORK/api-venv"
"$WORK/api-venv/bin/python" -m pip install -r "$ROOT/deploy/requirements-api-snapshot.txt"
"$WORK/api-venv/bin/python" -m pip check
```

## 4. 交付而非部署

Main 沿既有密钥与精确主机密钥验证进行原生 Git SSH443 clone，记录真实 commit、manifest hash 与隔离测试。源码分支 `main` / `codex/material-v2-r13-candidate`，计划 tag `source-baseline-20261002-bjt`；最终 pins 以 Main receipt 为准，不预称已发布。

Mac 根 `master` 无提交、Hub 根无 Git，不伪造 Owner 历史。历史第三方 Git commit 按 manifest 保留真实引用与外部原件；部分旧安装不完整/无 Git，其外部 delta 需另审，不能声称全部 vendor 补丁保全。当前 Hermes 固定 `f97608f178d1ffeca59860195ab7da295f7c8e5f` / `0.21.5`，不动现役 staged 路径。

源码导出、标准库校验、编译、依赖捕获、选定测试和 clone 证明逐项报告。没有适用签署、Registry 消费、部署/恢复和真实行为证据，不得写“生产已接受”。本阶段不自动部署、实盘、模型调用或启动服务。
