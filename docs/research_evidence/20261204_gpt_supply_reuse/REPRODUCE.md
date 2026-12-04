# 研究供给接续的离线最小判别

项目 aba415319ming/quant-fabric，Git 提交 `a5159ffea4c849c2e398cb6f2b0c155563e81fc3`。在这个提交的检出目录外运行。程序新建临时节点和研究账，结束后清除。未接现场，不使用密钥，不调用交易 SDK 实盘下单。

## 本次运行

已验环境是项目已有的无钥离线解释器，CPython 3.12.16、Freqtrade 2026.10、NumPy 2.3.5、pandas 2.2.3。本席与另一席分别复跑，三种条件的记录数和判定一致。environment.txt 原样收录两处安装目录可见的 169 条发行包版本，其中 cffi 有两条。此文件只供核对环境，不能作 pip 输入。

核对项目检出指向上述提交，并在证据目录执行。将环境变量 QF_REPRO_PYTHON 指向可用的无钥研究解释器，QF_REPRO_CHECKOUT 指向该提交的仓库根目录。命令中的输入路径均可由复跑者指定。

```sh
"$QF_REPRO_PYTHON" repro.py "$QF_REPRO_CHECKOUT" > RESULT.new.json
"$QF_REPRO_PYTHON" -c 'import json; assert json.load(open("RESULT.new.json"))["rows"] == json.load(open("RESULT.json"))["rows"]'
```

在其他机器新建虚拟环境的安装方式尚未独立验证。下例在 Python 3.12 环境使用本实验实际导入的三个顶层组件，由 pip 解析它们的传递依赖。将 QF_REPRO_FT_WHEEL 指向 Freqtrade 2026.10 wheel。本次 wheel 的 SHA-256 为 `466b99929faa63be4067680951ce6f8b7083e3f1091a8fc1b1d3c06c41004c8f`。

```sh
python3.12 -m venv .qf-supply-venv
.qf-supply-venv/bin/python -m pip install "$QF_REPRO_FT_WHEEL" 'numpy==2.3.5' 'pandas==2.2.3'
.qf-supply-venv/bin/python repro.py "$QF_REPRO_CHECKOUT" > RESULT.new.json
```

使用 `capture.py` 包装相同脚本可保存本轮每组的全量原始输入、指针、粗筛记录、开发窗细筛登记与结束状态。第三个参数须是不存在的目录。

```sh
/path/to/python capture.py /path/to/quant-fabric /tmp/qf-supply-raw-new > RESULT.new.json
```

输入由同仓夹具 NativeGeneratedSupply 在三组独立的临时目录中重建。临时目录名、回执与墙钟/CPU/峰值内存依环境变化；复核 RESULT.json 的 rows，不依赖临时路径、时间或逐次重复的文件摘要。原始抓取把那次运行的绝对路径写入每个 `raw/<组>/_simulation_original_root.txt`。对包中的原件运行 `sha256sum -c SHA256SUMS`。

## 实验边界

分别预置无接续边、A→B、A→B→A，均对同一研究窗口和一条规则家族的两个阈值调用生产 refill 十次。真实配置读取、原子换指针、研究账写入、细筛登记查询均实际执行。仓库原有行情夹具为合成值，粗筛评分固定返回拒绝，现场守卫与跨进程调用使用隔离替身。这里没有检验净收益、上线耗时或 Mini 现场是否采用。每组的细筛 READY 从原账全部行按 OFFLINE_EVALUATE_BATCH_V1/READY 读取，同时核对每份 COARSE_FINE_HANDOFF 的 selected/registered 和调度器结束时实际 next_registered_evaluation 返回值。原研究账、请求和回执都在压缩包 raw 中。
