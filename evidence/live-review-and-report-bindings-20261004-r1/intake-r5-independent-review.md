**限定技术 GO：仅 collector 修复与离线收尾状态。** r4→r5 唯一源码变化是增加 `e.get('reason') == 'exited'`。两个 exit=0 反例均改为 `CAPTURE_FAILED`；r4 旧失败仍保留并复现。

本地 remote-tracking head 为 `4af248576d415321522b819343f5565183548311`，payload 为 `00b191ab5b5c5bfd254c1abf49e81a18cfe1fa57`。Manifest **11/11 件、122242B**，head/payload 逐件字节一致，测试后归档未变。

r5 套件 **9/9**、既有独立测试 **8/8**，合计 **17/17，退出码 0**；未重跑原合同 10 项。授权前置 stub 只用于 existing-claim 收尾隔离，**不代真实资格**。真实资源过期/缺 cost 仍未解，不给部署或新调用 GO。无实际 native/provider/Worker、外发、生产写或签署。

**原始输出**
```text
test_existing_origin_exit_complete_result_start_guards_are_retained (test_collect_outcomes.CollectOutcomes.test_existing_origin_exit_complete_result_start_guards_are_retained) ... ok
test_normal_exited_zero_retains_capture_only_then_collect_only_replay (test_collect_outcomes.CollectOutcomes.test_normal_exited_zero_retains_capture_only_then_collect_only_replay) ... ok
test_old_r4_two_counterexamples_use_actual_collector_but_misclassify (test_collect_outcomes.CollectOutcomes.test_old_r4_two_counterexamples_use_actual_collector_but_misclassify) ... ok
test_other_abnormal_unknown_or_missing_reason_is_never_normal_capture (test_collect_outcomes.CollectOutcomes.test_other_abnormal_unknown_or_missing_reason_is_never_normal_capture) ... ok
test_replay_all_existing_durable_phases_never_reserve_or_native_start (test_collect_outcomes.CollectOutcomes.test_replay_all_existing_durable_phases_never_reserve_or_native_start) ... ok
test_sigterm_interrupted_exit_zero_is_failed_with_real_capture_143 (test_collect_outcomes.CollectOutcomes.test_sigterm_interrupted_exit_zero_is_failed_with_real_capture_143) ... ok
test_source_ast_only_adds_exited_reason_and_preserves_capture_bytes (test_collect_outcomes.CollectOutcomes.test_source_ast_only_adds_exited_reason_and_preserves_capture_bytes) ... ok
test_timeout_exit_zero_is_failed_with_real_capture_124 (test_collect_outcomes.CollectOutcomes.test_timeout_exit_zero_is_failed_with_real_capture_124) ... ok
test_unknown_exit_missing_manifest_and_existing_failure_do_not_retry (test_collect_outcomes.CollectOutcomes.test_unknown_exit_missing_manifest_and_existing_failure_do_not_retry) ... ok
test_acyclic_construction_and_separate_admission (test_independent_review.IndependentReview.test_acyclic_construction_and_separate_admission) ... ok
test_exit_unknown_stays_unknown_even_with_complete_result (test_independent_review.IndependentReview.test_exit_unknown_stays_unknown_even_with_complete_result) ... ok
test_interrupted_zero_exit_counterexample (test_independent_review.IndependentReview.test_interrupted_zero_exit_counterexample) ... ok
test_no_manifest_existing_unknown_never_resubmits (test_independent_review.IndependentReview.test_no_manifest_existing_unknown_never_resubmits) ... ok
test_success_capture_is_not_acceptance (test_independent_review.IndependentReview.test_success_capture_is_not_acceptance) ... ok
test_timeout_zero_exit_counterexample (test_independent_review.IndependentReview.test_timeout_zero_exit_counterexample) ... ok
test_unknown_cannot_enter_result_acceptance (test_independent_review.IndependentReview.test_unknown_cannot_enter_result_acceptance) ... ok
test_unstubbed_native_resource_refuses_temporary_root (test_independent_review.IndependentReview.test_unstubbed_native_resource_refuses_temporary_root) ... ok

----------------------------------------------------------------------
Ran 17 tests in 1.066s

OK
COUNTEREXAMPLE interrupted: native run exit=143; receiver=CAPTURE_FAILED
COUNTEREXAMPLE timeout: native run exit=124; receiver=CAPTURE_FAILED
```

**完整 SHA256**
以下成员名相对 `evidence/engineering-review-intake-r5-20261005`；最后一件为 manifest 借用的 r2 notifier。
```text
51d01bb211c5a3f5d6198a6b26f5fd6df617a54e0fb0f5c971f195b6476396d9  33506 candidate/engineering_review_receiver.py
4b0fb36ba306784b8de8ed3fc1bcb4975bd23c88f5e1435bdb5d09f5d0445945  15871 test_collect_outcomes.py
77ccbe742b3899328e49f3f1a2281d5fbbfa68d4aa7f2d5c1c79a7ed4f19f5ba   1674 tests-first.txt
edc521a45457eb65cd276799ec70603d1d8e1df5af6a9821109b6990d9293230   1733 tests-final.txt
b48f98a7a7b55bfac3a326d15c68735d7071fe9461bb59e2d21b9f0475e28973  21032 counterexample-outcomes.json
3fa52f8293a5bc4ad37206ac8753299da3142979bea291028725bd20ef983268   3514 README.md
6993d6aea2a84e1fecf15ef30b6f45b664025931d13613d813046d0d2dbebc6e   9933 source-index.json
f38a97636721a2c632be969407c2dc554ec472b4ce698de75cabb2fba1e7771a   5171 applicability-conflict.json
343d00c59367b95e1144ccff3fff99582fe04863382d0368765d3f6e5dd1e436  14069 qualification-migration-definition.json
9dac2ec1649fbdc3c949ce35f6ff449dcc6776ce5a71d6e3b97f3ec32eaf00fc   3433 engineering-receipt.json
92e3a497ea2a594a486188115ceaf9a2384a00d9eb4b60049b0dcb60a78dd762  12306 evidence/engineering-review-intake-r2-20261004/candidate/canonical_delivery_notification_dispatch.py

81ffc16b46e50be1845be0dbb665a4995e5622f1bce89259aed7df3eb5459f06  delivery-manifest.json
edce06b1b93fe07dc8c5b5c8f64e83a2b5850154d0d0b07aa772fdcc1c09e3cf  本次17项原始输出
845a93a575ad2aa16b06bef276a35ebf03d29419a6bbdf68fe43d5be05f553b6  未修改的独立8项测试源码
1dd5958643aaec2134495caabf173ade3ee9001c524f60242296764307d1bd35  保留的r4原始18项输出（2失败）
7172269e05a70c23d1ead8fc5458c0a4cc0628a9f837756c8f11100297da2975  原native_run.py
2c11c792979d84c1c0138cb508c16dbd897e1df00bfc754d99e99443ccccdbb3  原bounded_receiver_resource34_r2.py
```


