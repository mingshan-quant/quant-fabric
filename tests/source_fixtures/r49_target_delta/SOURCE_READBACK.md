# 冻结工程原件：另行取件说明

便携入口 `run_regression.py` 只读取本目录原型，**不需要**本页源码。仅在复核实际仓库 guard、仓位政策或后续接线时取这些原件。

仓库：`aba415319ming/quant-fabric`；必须指定提交：

`f95c7c9070a2bc4f42f91b2775f2e844a043fb14`

该提交是本轮代码事实基线。后来读取 main=`f5ea133e315e1f3dcc78576be612edadaaa6599f` 仅用于建议文件存放位置，不用它替代下表内容。

## 取件方式

已有授权 checkout 时，用 `git show <上述完整提交>:<路径>` 导出 UTF-8 原字节，或由现有 GitHub 连接器调用 `fetch_file`，显式给出 repository、path、ref。导出后核 SHA256，不做尾换行修饰。

例如仅复核原 guard 和数量/资金计划，取 `executor/freqtrade_bootstrap.py` 与 `executor/position_policy.py`，保留同名 `executor/` 相对目录，再将其父目录加入单次 Python 进程的模块路径。原 `EntryGuard.validate_order/validate_exit_order` 的已验证行为是：加仓请求被拒；合法部分减仓通过；超过现仓、原订单未决及错误归属被拒。原函数原样复核，不用便携 fixture 替代这些源码结果。

原始独审脚本在 `evidence/independent/` 原样留存，包含当时的绝对目录；其中旧脚本还读取 `source/executor/position_policy.py` 的 `minimum_entry_quantity`。它们是当时执行凭据，不是本包便携运行入口。要重建该精确环境，应另设临时目录并按原脚本输入和下表固定字节映射；不得原位改写历史证据脚本来冒充当时运行。

## 固定字节身份

| 文件与固定链接 | Git blob SHA1 | 文件 SHA256 |
|---|---|---|
| [executor/freqtrade_bootstrap.py](https://github.com/aba415319ming/quant-fabric/blob/f95c7c9070a2bc4f42f91b2775f2e844a043fb14/executor/freqtrade_bootstrap.py) | `ce143703de9df0ea9981c7c51ec6e726c6660dd2` | `8b0e3eedcf52b7e25feecece9308dd68d3b010df4c3bb4b42502d47368536bb6` |
| [executor/position_policy.py](https://github.com/aba415319ming/quant-fabric/blob/f95c7c9070a2bc4f42f91b2775f2e844a043fb14/executor/position_policy.py) | `e1cb2a1870ab6bd61fec84f600f55180ee60b1b5` | `dc4426b72ea3c954c6e878b68e3f40ed0629d4c5e7b536f08b2a530dc3f9a98f` |
| [executor/freqtrade_consumer.py](https://github.com/aba415319ming/quant-fabric/blob/f95c7c9070a2bc4f42f91b2775f2e844a043fb14/executor/freqtrade_consumer.py) | `4e150186c450f3cd392be98e5f11dc6f005e1539` | `0fc804e3fa9cf9d390fcb8dbbd6c4f5d00587a24df5037b44d445a691d742be1` |
| [executor/account_gate_v1.py](https://github.com/aba415319ming/quant-fabric/blob/f95c7c9070a2bc4f42f91b2775f2e844a043fb14/executor/account_gate_v1.py) | `8cbd3b3fb8cae574f66fb3fa3c5ca469eee7fb74` | `0f6401a3f47f0ca78474b05ed6a9ac409d9cf9a68dad38a70128c539265b74d8` |
| [executor/account_native_client.py](https://github.com/aba415319ming/quant-fabric/blob/f95c7c9070a2bc4f42f91b2775f2e844a043fb14/executor/account_native_client.py) | `c1a980b1e9ab15881690b50388a48638ef914bb9` | `37578e9abbefb3dd0180217652ac3bd063a210df074e4f7116da6a23168937b2` |
| [executor/live_orders_v1.py](https://github.com/aba415319ming/quant-fabric/blob/f95c7c9070a2bc4f42f91b2775f2e844a043fb14/executor/live_orders_v1.py) | `893e351784062f42eda7bbd041a5256893d5d290` | `244c6c3d3130dd58bcc9150b3cbce66fbb0a2f6a54832d529ad1e4e59ea307e3` |
| [executor/daily_native_bridge.py](https://github.com/aba415319ming/quant-fabric/blob/f95c7c9070a2bc4f42f91b2775f2e844a043fb14/executor/daily_native_bridge.py) | `ce8c0d2761e39a55dce4a8a5b9ad87500cffcc9a` | `facec428afce25a2156a4e5d81b561979d2985a060906d6bc020b09fce92a16e` |

其他工程规则从该提交 AGENTS/SOP/ROLES/PIPELINE 按实际任务取件；本包没有复制规则副本、账户原账或整仓源码。
