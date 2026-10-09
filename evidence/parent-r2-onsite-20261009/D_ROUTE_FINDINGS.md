# 下一研究的2026.8与D路径依据

结论：**旧FT2026.8/v1技术路线可用，不依赖2026.9/CostR4全采用；现役Worker163尚不能只靠params证明user_data/tmp/artifact全在D或本日2GB增长合格。** 缺口是写路径闭包和原storage消费者实际接入，不是升级版本。

## 现有实际接口

原合格renderer/materializer生成新研究task → 原safe_task_ingestion/规范化与准入 → 原Worker claim/lease → `freqtrade_min_backtest` → `_execute_freqtrade_min_backtest` → `_run_structured_backtest`。不复活旧任务/014维护、不人工冒模型提案或grant。下列仅为原任务的路径差异，不是可直接派发的完整任务：

```json
{
  "task_type": "freqtrade_min_backtest",
  "target_node": "local-01",
  "params_path_delta": {
    "install_path": "C:\\quant-fabric\\freqtrade",
    "venv_path": "C:\\quant-fabric\\freqtrade\\freqtrade\\.venv",
    "user_data_path": "D:\\quant-fabric\\freqtrade\\user_data",
    "data_path": "D:\\quant-fabric\\freqtrade\\user_data\\data"
  }
}
```

保留原合格task全部研究/父研究/数据/策略/metadata/claim/资源字段及cashflow_evidence_v1/2026.8，重绑受影响task/source identity。不能改成v2/2026.9来绕过已有v1，也不能在冻结任务上事后塞参数。实际解释器旧`C:\quant-fabric\freqtrade\freqtrade\.venv\Scripts\python.exe`；有offline metadata契约时仍由已pin的offline launcher执行同一模块，不直接绕过它运行裸CLI。

Worker已有`--userdir/--datadir/--strategy-path/--backtest-directory/--export-filename`路径接口，结果run_dir由D user_data派生。`qf_freqtrade_cost_consumer.requested`对2026.8/cashflow_v1且无native_v3请求走旧分支；`qf_native_execution_contract`实际校验runtime审计版本==合同版本==2026.8。2026.9不是所有研究前置。

## 当前确切差异

1. **Artifact不受data_path控制。** Worker163 `_research_artifact_compact_workspace:1670`固定`self.work_dir/.qf_ra`；`_run_structured_backtest:9370附近`在离线bundle准备后将params/data_path覆盖为artifact data_root。故D data_path参数不能把实际bundle/cache搬D。现有接口没有task-scoped artifact_root参数。本轮没有实际Windows work_dir/readback，实际cache resolved盘符仍待原owner事实，不冒称已D或必C。
2. **Tmp无task D绑定。** `_run_process:3651`接env；backtest的process_environment只并入feature/metadata环境，未设置TEMP/TMP/TMPDIR。真实当前TMP值本轮未观测，不能靠参数或D空闲量宣布已经D。
3. **其他业务写面仍独立。** `_freqtrade_layout:4396`允许user_data/data/venv参数，但logs/reports仍从install_base派生；`_finalize_light_evidence:6618`和native capsule写self.evidence_dir，outbox为Worker全局配置。必须覆盖真实config/strategy/data/exports/log/evidence/outbox/cache/checkpoint/临时峰值，不以user_data一个路径宣称全部合格。保留原控制锁/升级/凭据/恢复位置，不直接改全局work_dir或机器TEMP。
4. **2GB消费者未接。** 固定Worker163源码没有storage_v2/consumer/checkpoint/sampler调用。现有候选仅BUILDER_TESTED_NOT_ADOPTED/native NOT_PERFORMED，pure通过不是实际生效。010只证明该维护的owned Job退出等有限预检，不证明研究D路径、预算、远程登录或研究领取。

## Main交原Cloud的最小源码面

只改`runtime/worker/local_worker_client.py`及必要原storage模块绑定，不另造dispatcher：

- 原claim/lease后的research入口，**任何task目录/artifact/strategy/数据写入前**接任务级storage reserve/checkpoint。实际first-write在`_prepare_research_input_artifact`之前，不能等engine启动才核。原results-first ACK后结算同task/claim/input，失败/未知保留占用。
- `_research_artifact_compact_workspace`/`_prepare_research_input_artifact`改用原owner已绑定的真实D业务cache根，保留完整identity dedup、hash、no-link/no-reparse/路径240 UTF16单位和原cache验证；不接受task任意缩小根或C fallback。
- `_freqtrade_layout`、research子进程环境/必要precheck调用、`_run_structured_backtest`及research证据出口共用同一task I/O绑定：D user_data/data/strategy/export/log/evidence与D TEMP/TMP/TMPDIR，必要时研究child禁止生成C runtime pycache。实际落点和首次写入顺序需回证；不要为此迁移/安装FT或整体改Worker控制目录。

现有模板/Hubparams没有全局白名单排斥这四个旧路径键，但新增artifact/tmp/storage键目前**未实现**，不能把拟议hook写成现役能力。纯路径变化及Worker source变化须沿原renderer/准入更新对应身份，不破坏旧原件。

## 本日2GB最低证据

窗口Asia/Shanghai `2026-10-09 06:00`至`2026-10-10 06:00`，2000000000B是持久净增长帽，不是可用空间或写满目标。本轮无06:00项目allocated基线、真实当前全受控持久根allocated、完整pending/task增长/临时峰值/回收保留与all-writer coherence证据；D free不能代替日headroom。

不必机械等下一天：候选consumer提供首个未覆盖窗口的保守依据`当前全原受控持久根allocated A + pending增长 + task最坏持久增长 <= 2GB`（B06>=0只是数学下界，不测造零基线），加物理峰值/恢复reserve/同盘去重检查。若总量上界不足则需原有真实边界/有源不变性推导；不缩小scope排除venv等大根来凑数，不全盘扫描。没有证据仅backpressure受影响增长任务，已合法无关/非增长工作不因此停；完整全天合规仍未证。

## 已有事实身份

- 19:41:50 BJT只读Hub：Worker163/e411093f…、package23c5b321…、generationbea6c70…、PID9972，task/claim空；这只证明采样接收面。源原件CURRENT_HUB_READ.json。
- 现役Worker本地完整源码SHA `e411093f824c03cb6947c05cbf26f0c8f85e1451907ac22f13eb78b9d97efba6` 与最新heartbeat一致。
- live `safe_task_ingestion.py` SHA `da3a3e243ea74582085cdfa0052455d6a268715cb8f902d348cc0f514a60bb65` 与本地副本一致；normalize_task:353–477保留params dict且做原准入，不调用它来冒只读派发。
- doctor原件SHA `33fcc96748390cbd814971266881c886068084422b5d1b0369cce315f47089df`，16:14:50 BJT实际FT2026.8/Python3.11.15，C旧runtime/user_data；当时D total366389227520/free330474934272B。这是旧样本，不冒当前D业务根存在或本日净增长。
- live D policy SHA `ac12b02b1ab76811a2dd16fb7733d36a121ffd435232401c07dbe788bf07844c`，D业务根含freqtrade user_data和workers/local-01 temp/cache/evidence。原policy mixed-path规则与旧C runtime例外须Main有源区分只读runtime和D业务写域，不能由Builder默默取消防护。
- v1 execution contract SHA `765ea4a24297f2337ecc8178439c94ebc8369621c785eeaefa1264f73dfee673`；materializer SHA `037686db3f351f63272e09f0ef0701d3a64745041a94463f32e5379c25e1d14f`；cost selector SHA `1f0d19d841fcc7f22732d1ddd5623a69824f288099f7403c91deb3a43d99da4d`。
- 原storage_v2 SHA `93e621fad27c8bda942201d839c621f31bb72548acabb5c07561ffbce1965c80`；候选consumer39280771…/sampler26dc093a…/checkpointfe76649d…，身份见原MANIFEST.json，不改其实现或宣称接受。

本窄任务无远端写、Worker/010/安装/模型/全盘扫描或源码改动。只读3个Hub文件，未对Windows新派volume/doctor任务。当前最小下一动作由Main交原Cloud补上述D路径/预算hook并在原owner链验证；不用等待FT2026.9。
