做了什么：仅离线把测长的逐字符Python热路径替换为原canonical的有界C-json片段计长；原typed_stream/R4及600秒资源规则不改。
结果：7项编码/集成回归通过；7种最大行独立子进程核同/拒绝正确，fast本机峰RSS75,218,944B；无Root/W/大库复制/延期/提帽/采用。
下一步：Main先过Native窗口，独审本候选后才安排新的R5受限测量；真实Linux128MiB/noSwap及完整1.46GB吞吐仍未证，不以离线速度承诺完成时间。

## 真实起点

Root712实际父580.228秒收口、child=-15、CPU144.157秒、128MiB峰值、swap/failcnt0、原五服务完全同、3owned组清。未完成全量长度测量，未typed/restore/升级。旧partial和R4所有冻件保持；本片不能用新算法追认旧测量。

## 唯一候选与精确性

`fast_codec.py`2942B / `6c3786d6373a9fe66675d8c9a91594d08ac283a283fd169c91f6e3d5102db8c0`。

`measured_envelope_fast.py`6852B / `74b508b35daf8315fd0138a9c09cf533e1c54ed8eb05facca5ed6335db286fa1`，从冻结R4测量器最小差额生成；`INTEGRATION.patch`可审。`FAST_LENGTH_CLASS=None`默认不执行，Main仅在私有module实例绑定已pin的FastLength，无新Root caller/服务/调度。

原typed_stream14863B / `1997ff0d36803e4deca74bac2c003d67ef33b450a9bc828b4ec3b8bd422d21f3`完全不改。新算法只改长度计算/对象寿命：

- SQL取行前保原`SQLITE_LIMIT_LENGTH=8MiB`；schema/column/16MiB encoded row/readonly input/完整扫描/所有Root护栏不动。
- TEXT和key按≤16384 codepoint片段送原`canonical`（C-json）计精确长度，不造整row JSON；TEXT wrapper长度从原`scalar('')/canonical`取得。strict UTF-8 C校验片段保持原scalar拒surrogate的语义，ASCII无需再扫Python字符。
- BLOB沿原空BLOB wrapper＋2×len，不对大BLOB先hex；这是原已O(1)逻辑，不宣称变快。NULL/INTEGER/REAL直接原scalar＋canonical，保原IEEE754 hex（含-0/Inf/NaN）。
- 每表预计算column key固定长度；重复行照常逐行计数，不去重。每行算完立即`row=None`，避免下一fetch时保留上一大decoded row。
- 每片**编码前**检查最坏12×len＋2≤196610B；严格检查累计encoded row≤16MiB。可能膨胀成50MiB的控制字符TEXT只分片计数到拒绝，不先分配50MiB再检查。

不直接`canonical({k:scalar(v)...})`完整大row：8MiB BLOB会同时产生16MiB hex/JSON str/bytes，TEXT还可能6倍转义，既浪费又可能先越内存。候选只用有界片段，单次temporary预算明确。

未来Main的已pin loader绑定示意（不改任何R4原件，不在本片执行）：

```python
fast=load_fixed('fast_codec.py')       # Main原保护读法先核完整pin
measure=load_fixed('measured_envelope_fast.py')
measure.FAST_LENGTH_CLASS=fast.FastLength
# 其余固定private连接/8MiB限制/600s父界/128MiB cgroup沿原。
```

## 回归

```text
python3 -B -W error::ResourceWarning test_fast_codec.py
python3 -B benchmark.py
```

7/7 test methods：原schema/scalar/row_chunks字节长度一致，原float/BLOB/NULL/Unicode/control/边界/surrogate与200个固定seed随机row；重复row计数；新旧完整measurement结果同；超SQL行先于取值拒绝；所有C-json片段分配界验证。原codec及R4源码/ONCE件核同，本片未写R4。

对账差额：R4生成型`DIRECT_BINDING_RESULT.json`现2663B/29562c45494de265975d22a4dae4c86d5e901073fa03f7aa9c832de6d7d08d9c，与旧manifest的cea86c98…不同。Main已确认是独立复跑生成的临时路径摘要并在MAIN_REVIEW留证；本片不回滚、不把全部R4生成件冒签同hash。原manifest与日志保留。

benchmark为本目录本机SQLite小fixture，独立子进程读单行/双行最大样本；seed过程在其他进程，不把建大fixture的峰值混成测量RSS。实际Python3.13.3/sqlite3.53.4/Darwin，7种case：

|case|相同结果/拒绝|本机CPU速度比（旧/新）|
|---|---|---:|
|近8MiB ASCII|精确长度同|59.6×|
|近8MiB ASCII＋末尾astral（UCS4）|精确长度同|44.2×|
|连续两条该最大Unicode row|两行均计、峰值未叠加双row|51.8×|
|近8MiB BLOB|精确长度同|1.04×，本来O(1)|
|近16MiB encoded控制字符|精确长度同|27.4×|
|潜在50MiB encoded控制字符|两者拒，fast未全量编码|69.4×（拒绝路径）|
|超8MiB SQL row|DataError，rows_decoded=0|不作提速结论|

仅是局部算法/同机样本，不是完整Root场景速度；输入hash、I/O、SQL扫描和系统压力仍存在。R5不得凭比值直接延长600或承诺Root完成。

## 内存实测与保守推导

fast最高RSS **75,218,944B（约71.7MiB）**，包含双最大Unicode迭代，低于128MiB。本机`ru_maxrss`是进程RSS，**不是Linux cgroup含file cache/noSwap证明**；真实Root仍按原帽监测，触帽/不足继续失败，不提帽。

单大row保守分配规划：实测baseline峰约24.2MB＋SQLite row buffer8MiB＋最多UCS4 decoded row32MiB＋SQLite cache2MiB＋片段临时1MiB＋allocator余量16MiB＝**86,032,384B**。对象/解释器/SQLite具体ABI与file cache不由此公式形式证明，Root实测为准。

片段上界：Unicode slice≤64KiB，strict UTF-8临时≤64KiB，C-json ASCII str≤196610B且其encoded bytes≤196610B；计1MiB临时余量。无full-row encoded复制、无full BLOB hex；旧row在下次fetch前释放是推导前提。原8MiB SQLite限制仍是先行硬门，不先取超大row再谈预算。

R5只准备方法/内存证据与本目录候选；新Root attempt、source pin封存、结果独审/采用均由Main后续决定。没有Root/W/大库/资金或服务动作。实际model/raw/fees缺源UNKNOWN。
