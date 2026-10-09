# DIO Strategy Artifact Name R1

`AUTHOR_NARROW_FIX_TESTS_PASS_PENDING_NONAUTHOR_REVIEW`。仅修 `qf_research_d_io.py` 的工件字段校验，交 Poincare 独审；没有执行准入、发布许可或Hermes签署。

## Overlay

- 基线：`../storage-managed-sampling-candidate/MANIFEST.json` SHA `348d1e2ffc9a212eac5145ff6969e66547331c9f635929301f594c0a878b6a2c`。
- 原DIO SHA `03be966124d65736b7903ca0f2596eb36577890cc3dcdca947d6839aa54288f3`；新DIO SHA `f5492297358894fa7c795003af124e734c7160e3821325fe3055618dbb22b50d`。
- 仅增加 `_validate_strategy_artifact` 并在 `_validate_task` 调用。其余方法AST相同；未改Cloud、Worker、owner、consumer、policy、2GB、风险、采样或输出治理。可与另一个单文件R2采样overlay合并，二者无同文件竞争；不代表已独审或已合包。

## 用原字段严格接线

现有materializer源 `research-parent-context-candidate/sources/research_development_materializer.py`:394、420-434 已产生以下字段，不新增凭据/schema：

1. `strategy_class` / `strategy` 必须一致，使用原Worker `_safe_identifier` 验证不会被改名；可选 `class_name` 不得冲突。`strategy_file_name` 必须精确为此class加 `.py`、非Windows设备名，并通过原 `_safe_strategy_filename` 不改变字节。绝对路径、相对目录、ADS、尾点/空格、Unicode逃逸均不接受。
2. 只接受原materializer的UTF8 `strategy_file_content`，末尾已带换行；内容SHA必须等于 `strategy_file_sha256` 和 `strategy_artifact_sha256`。原Worker会在部署时补换行，这里拒绝需要补写/归一化的内容，而非改写它。base64两个替代字段及fallback `sha256` 不接收，不能借优先级覆盖工件。
3. `candidate_id == strategy_artifact_id == research_input_artifact.artifact_id`；bundle/manifest/identity及两个contract均为有效原SHA。复用原Worker `_research_artifact_identity_from_params` 和canonical编码，完整8字段与 `research_input_artifact.research_identity`、其SHA一致。仍需原Worker后续读取原manifest并验证其固定hash；本helper不获取或伪造manifest。

**不是只删拒绝key。** 原materializer的canonical内容本来就是inline传送；禁止的是未绑定/不一致/替代payload，不能连同唯一合法载荷一概删除。任意其他路径/URL/runtime覆盖仍走原拒绝。

**自洽不是信任。** 即使攻击者一起改内容及所有声明SHA，通过本pure一致性检查也不代表接收成功。`LocalStorageOwner.guard`:99-130 原有canonical claim/body检查仍拒绝与原active task不一致的请求；live owner也保留同类校验。此修订只能作为原claim、artifact manifest、预算及native消费者之间的预校验，不能单独用它接收任意本地task。不能把测试parent重派为新研究。

## 实跑与限制

`python3 -I -B test_artifact_name.py`：14/14 PASS。包含原误拒复现、真实parent完整参数通过新校验、既有materializer fixture工件字段通过、路径/设备名/内容/base64/身份负例、原部署方法在专属临时目录写出精确同字节，以及同时伪造payload+SHA仍被原claim guard拒绝。没有导入/执行策略、回测、Worker进程或网络。

旧materializer fixture另带4个显式runtime/data路径，完整task仍按旧规则拒绝；这里只验证其工件字段，不删除这些字段后声称它已经可派发。原live execution仍报 `FT_CHILD_ALLOCATED_OUTPUT_BOUND_UNPROVEN`，原dispatch与budget/false-coherence/pending风险未改。Windows未运行。

收据 `TEST_OUTPUT.txt` / `TEST_RESULT.json` create-only。复验而不覆盖收据：

```sh
python3 -I -B -c 'import runpy,unittest; from unittest.mock import patch; m=runpy.run_path("test_artifact_name.py",run_name="review_replay"); a=patch.object(m["socket"],"socket",side_effect=AssertionError("network forbidden")); b=patch.object(m["subprocess"],"Popen",side_effect=AssertionError("child process forbidden")); a.start(); b.start(); r=unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(m["ArtifactNameTests"])); b.stop(); a.stop(); m["verify_base"](); raise SystemExit(not r.wasSuccessful())'
```

Main下一步仅将本冻结、单文件差分及原输入索引交Poincare；不提前发布或解除其他HOLD。0Hub/Provider/网络/生产写；只有本目录fixture文件I/O与报告。
