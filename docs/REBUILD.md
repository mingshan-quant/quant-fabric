# 当前入口核验与历史基线恢复

当前人读事实只在[02](https://drive.google.com/file/d/1qsrLm6tpgKmN-vxbxAIKIu2fqib5U1bl/view)；规则沿[固定SOP原ID](https://drive.google.com/file/d/1Fy42Fv9ZV-ptE9ZeXpSzkrQYRk3Asu-m/view)。本页区分本分支入口候选与Oct02历史导入，不以历史源码副本推断当前生产版本。

## 当前分支的确定性入口检查

在本分支的独立clone内执行以下标准库检查。它们只核入口、字节身份、归档及合成负例，不导入业务模块、不访问Hub/Windows、模型或交易，不是生产接受、真实冷读或SOP采用。

```sh
python3 --version
python3 -I -B tools/validate_current_entry.py
python3 -I -B tests/test_entry_contract.py -v
```

记录实际commit、解释器、完整输出和每条退出码；有失败就保留失败。只运行已审查的精确命令，不执行全仓库测试发现、批量导入或部署。文档变更后同步`docs/ENTRY_SOURCE_INDEX.json`与`docs/DOCS_ENTRY_VALIDATION.json`，不得只刷新摘要而省略对应审阅。

## 历史manifest保全与恢复门

`evidence/source-manifest.json`记录Oct02原始导入的`entries`、`aliases`、`exclusions`和`vendor_installations`；它保留当时的来源、大小、摘要和部署/候选/历史身份。当前入口已演进，旧SOP/状态已原字节归档，因此旧manifest**不适用于本分支全部活文档路径**。不得更新旧摘要使当前文档冒充旧原件，不把其失败清零或称本分支基线全绿。

截至本候选审阅，满足该历史manifest全部条目的固定Git commit及完整复验回证仍为**UNKNOWN**。本分支不运行旧`baseline_guard verify`、`offline_rebuild`或`materialize_sources`恢复recipe；这些命令需要相符的历史固定commit及独立工作位置，不能照当前工作树执行。核出该commit后，先独立验证完整原字节/别名和收录范围，再审查恢复与显式测试的输入、依赖及副作用；另存实际命令、退出码、输出和恢复产物身份，未验前不签可恢复或可部署。

旧操作说明保存在[Oct02 REBUILD原字节](archive/entry-pre-r19-ccf383ae72b8/docs/REBUILD.md)。其中示例路径、版本、分支、计划tag和“当前”措辞只属旧切面，不是可直接执行的当前recipe。对应原件与迁移路径见[归档来源清单](archive/entry-pre-r19-ccf383ae72b8/ARCHIVE_SOURCE_PINS.json)。两份隔离文件仍按`evidence/publication-quarantine.json`保留外部原件，不从活配置或秘密补齐，也不混入恢复树。

## 新制品与实际采用

当前206/Hub确切运行Source到Git/tag的缺口见[发布来源对账](RELEASE_PROVENANCE_GAP_R19.md)。新构建须绑定受保护main不可变tag/commit、依赖锁、可信清单及适用独审，沿原授权发布和消费者完成金丝雀、冒烟、实际加载与研究链回证。推送、静态编译、依赖安装或历史恢复均不代生产接受；生产秘密不进Agent。本页不启服务、模型调用或真钱。


## A3有限Root源码重建

当前A3层以[原local10资料](../evidence/root101-owned-v2-local10-source-forward.json)为父，输入只来自仓内canonical101、API f065、固定数据事实及原197依赖算法。输出目录须不存在，父目录必须是真实物理路径，且输出必须位于仓库外；脚本不部署或导入服务/Worker/签发入口。

```sh
python3 -I -B -S tools/source_build/owned_v2/rebuild_A3_RUN101.py --root . --output /absolute/physical/parent/new-A3-output
python3 -I -B -S tests/test_owned_v2_A3_rebuild.py -v
python3 -I -B -S tests/test_owned_v2_A3_contract.py -v
python3 -I -B -S tests/test_owned_v2_api_compile_once.py
python3 -I -B -S tests/test_owned_v2_A3_closure.py
```

实际离线对照锁定105个输出文件：101件源码、原策略事实、index、profile与构建清单，精确RUN451bb/profile745ac/index17db/manifest0586；构建端不产生新策略/FT事实、完整Worker包或运行采用证明。API测试使用固定源码的真实CodeType和原loader/selector，SDK Header以明确fixture覆盖。900秒构造器只有原下界1800→900，类型、上界与总预算门由独立纯负例核对，命令不生成实际Scope。
