# 14:00 自然回合后的纸面观测与独立开发提名

[事前冻结](https://github.com/aba415319ming/quant-fabric/issues/233#issuecomment-7402167069)。基线 `941d2e73d90a7b74db9049cf398d3f5c67be027a`，本次线上结论以 [Main 原账 2394](https://github.com/aba415319ming/quant-fabric/issues/949#issuecomment-7402134902) 为止。13:58 新 READY 未见原回执；成因及当前现场候选库存待实际消费者确认。

## 复跑

在该版本仓根，使用脚本所在目录作为 PROOF 变量。输入片段、版本绑定、失败条件和完整预期结果随脚本保存。日志时间为合成 UTC。
```sh
python -B "$PROOF/paper_window.py" "$PWD"
python -B "$PROOF/dispatch.py" "$PWD"
PYTHONPATH=.:tests python -B -m unittest -v   test_development_sample_packaging.DevelopmentSample.test_forward_work_uses_original_signer_and_reuses_identical_archive   test_development_sample_packaging.DevelopmentSample.test_parallel_development_waits_for_its_own_paper_while_registered_path_continues   test_development_sample_packaging.DevelopmentSample.test_nonpositive_and_changed_inputs_do_not_sign
PYTHONPATH=.:tests python -B -m unittest -v   test_native_paper_host.HostPaper.test_original_log_is_requested_only_for_the_missing_generated_observation   test_native_paper_host.HostPaper.test_requested_observation_preserves_the_selected_custody_view   test_native_paper_host.HostPaper.test_current_log_read_is_bound_to_the_original_paper_and_stable_docker_identity
```

## 判别

- 四币成本探针的原风险与覆盖函数接受来源和时钟正确的零交易空账，经济资格仍为 NOT_GRANTED。缺具体业务回执，尚不能对该探针全部签包门给现场 GO。
- 同一日志在下个闭合分钟可能已经过旧。内层覆盖函数也对已截止的采样窗返回相同缺项，换成新鲜日志仍失败。常规新包入口会先分出启动时已过期；进入检查时跨界与现场是否过期均须实核。登记摘要、实际缺项数组、日志最后原始时间、准备时间和采样窗截止必须来自同一次取样。需纸面真实观测的部分保持原过期和验真条件。
- 同一原常驻 native_cycle 在收件已对清、上传未暂停时，纸面准备成功或缺该项都会调用独立开发提名读者；缺旧包回执、人工暂停时不调用。四臂调用数 1/1/0/0。临时目录确无提名，前两臂原读者均返回 NO_DEVELOPMENT_NOMINATIONS。上游返回和网络 I/O 用替身；不认定现场有提名或已发包。另三项仓库打包测试用隔离 TEST 凭据，验正开发包入既有队列、已登记要自己纸面控制的包等待、非正/变更输入拒绝。
- Main/Mini 原位先核两样：本次 native_transport 中 forward_prepare.missing 与 development_nominations.results/state。前者若刚好是单一 current_paper_observation_missing，取已加载 Host/容器与同登记的 return-log 原头及真实末钟，与当前登记窗/准备钟对上。文件缺或未覆盖且窗开，原 Host 按现有节流采；窗关按原授权终止。后者若有独立合格提名，核逐项结果、实际签名归档及 Hub 读回。已明确要求的候选专属纸面绑定继续验。未出提名回原供给项。此处的现场输入由 Main 持有，无需新建采集器或等待一段固定纸面收益。
- 现场13→14点决策 24→23秒，均零新委托。隔离结果不填全户净收益、回撤、真实成交、候选到实盘时长或验证四数，需各自覆盖的原账。下一验点15:00 JST Hub，15:39 原供给项。

## 原源码

[同一轮的两个读者](https://github.com/aba415319ming/quant-fabric/blob/941d2e73/core/producer/refresh_hub_status.py#L1482) · [成本探针风险与观测](https://github.com/aba415319ming/quant-fabric/blob/941d2e73/core/producer/generated_return_package.py#L262) · [TEST与经济资格](https://github.com/aba415319ming/quant-fabric/blob/941d2e73/core/producer/generated_return_package.py#L618) · [上游采样窗处理](https://github.com/aba415319ming/quant-fabric/blob/941d2e73/core/producer/forward_paper_prepare.py#L301) · [独立纸面源实际写者](https://github.com/aba415319ming/quant-fabric/blob/941d2e73/producer/native_paper_host.py#L563)。
