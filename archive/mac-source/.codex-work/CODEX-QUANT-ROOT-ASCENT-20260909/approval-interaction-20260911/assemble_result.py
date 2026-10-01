"""Publish observed engineering result and explicit gaps, without changing any verdict."""
import datetime,hashlib,json
from pathlib import Path
B=Path(__file__).resolve().parent
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
d=json.loads((B/'native-result-capture.json').read_text())
end=d['launch_end'];sid=d['session']['id']
blocked=next(r for r in d['messages'] if r['id']==92240)
call=next(c for r in d['messages'] if r.get('tool_calls') for c in json.loads(r['tool_calls'])
          if c.get('id')==blocked['tool_call_id'])
command=json.loads(call['function']['arguments'])['command']
now=datetime.datetime.now(datetime.timezone.utc).isoformat()
receipt={'mission':'CODEX-QUANT-ROOT-ASCENT-20260909','at':now,
 'status':'ENGINEERING_REPAIR_DELIVERED_NATIVE_SCRIPT_PERMISSION_REMAINS',
 'source_contract_sha256':sha(B/'received-contract.txt'),
 'frozen_manifest_sha256':'4f4711a3eeb2003d5f124645609e4e039e1e3f219e608e95459f7c3f74d26955',
 'fixed':['scanner GLIBC loader error misclassified as threat','launcher zero exit after native block',
          'probe stdin separated; final DB drain and stopped-attempt replay protection'],
 'policy_changed':False,'approval_answers_injected':False,'old_session_revived':False,
 'builder_tests':{'status_cases':51,'native_pty_cases':4,'desktop_cases':3,
                  'receipt_sha256':sha(B/'builder-test-results.json')},
 'independent_runtime_observation':{'session_id':sid,'successful_tool_results':11,
    'blocked_message_id':blocked['id'],'blocked_tool_call_id':blocked['tool_call_id'],
    'native_response_sha256':hashlib.sha256(blocked['content'].encode()).hexdigest(),
    'native_process_exit_code':end['native_process_exit_code'],'launcher_exit_code':77,
    'scanner_version_and_hash_observed_by_hermes':True,'frozen_mature_hashes_observed_by_hermes':True},
 'qualified_verdict':None,'canonical_acceptance_receipt':None,'registry_scopes':d['registry_scopes'],
 'native_result_capture_sha256':sha(B/'native-result-capture.json'),
 'remaining_permission':{'rule':'script execution via -e/-c flag; native single-query default deny',
    'command':command,'command_sha256':hashlib.sha256(command.encode()).hexdigest(),
    'scope':'Read-only R2 manifest JSON summary, no new economic trial or general shell authorization',
    'pending_prompt_exists':False,'stopped_session_must_not_resume':True,
    'next_condition':'Owner confirms availability for a fresh native request; actual once permission only. No promise that it covers later protected operations.'},
 'economic_delta':{'new_experiments':0,'development_results':0,'independent_economic_evidence':0,
                   'live_profit':0,'scope':'This correction only; not an inference about all historical research.'},
 'input_delivery_gap':'Historical raw keystrokes unavailable; Owner testimony preserved, no attribution of user error.',
 'knowledge_scope':'Hub source, session upload, unattended publisher, and Mac mirror tracked separately.',
 'entry':'approval-interaction-20260911/ENTRY.md','builder_not_acceptor':True}
coord={'mission':receipt['mission'],'at':now,'state':'SAME_OBLIGATION_PERSISTED_NATIVE_PERMISSION_WAIT',
 'source':'approval-interaction-20260911/receipt.json','receiver':'Existing Hub Hermes native acceptance path',
 'actual_received_session':sid,'actual_tool_execution_count':12,
 'qualified_verdict_received':False,'canonical_consumed':False,'automatic_retry':False,
 'old_stopped_sessions_unchanged':True,'no_new_scheduler':True,
 'resume_condition':receipt['remaining_permission']['next_condition'],
 'codex_automatic_wakeup_claim':False,'research':'Settled allocation retained; no new trial or retry.'}
for name,obj in [('receipt.json',receipt),('coordination.json',coord)]:
 with (B/name).open('x') as f:json.dump(obj,f,ensure_ascii=False,indent=2)
text=f'''# 验收交互链修复交付

同一任务：CODEX-QUANT-ROOT-ASCENT-20260909。截止 {now}。

## 实际解决
旧 Tirith 因 Hub GLIBC 2.32 不满足其 2.33/2.34 需求而无法启动，退出1被误判为命令威胁。
已以官方稳定 Tirith 0.4.1 兼容二进制原位修复，审批规则、配置和 Hermes 源码未改。
旧启动器在阻断后仍退出0；后继已分开记录原生退出与应用结果，并在子进程退出后补读最后的工具记录。
准备探测不再占用键盘输入；旧入口保留审计，桌面唯一入口指向后继，不自动弹窗或复活会话。

51项状态测试、4项真实原生PTY隔离测试、3项Mac包装器隔离测试通过。
允许、拒绝、超时、EOF、错误会话、重复、缺回执、退出0并非验收均覆盖。
恶意字符串只送扫描器，不执行攻击命令。恢复测试在隔离目录恢复旧字节，诚实复现旧加载失败；
再恢复新版并验证允许/拦截行为。不能把坏旧版本叫健康rollback基线。

## 真实 Hermes 进度与裁决
新原生会话 `{sid}` 真实完成11条工具检查，核对了安装版、扫描器hash和五个旧冻结清单。
第12条 `python3 -c` 触发原生“脚本执行需要许可”；无人模式按原配置拒绝，应用正确退出77。
没有重试、改写命令或换工具绕过。原会话 `20260911_142423_3d852b` 保持停止。
**尚无合格独立裁决、签名或本轮canonical消费回执。R2/R3等原状态未改成已接受。**
不把进程结束、11次检查或Builder测试伪装成正式验收。

Owner曾报告允许的事实保留；历史键盘原件缺失，不能据此认定本人操作错误。
下一真实边界是受保护只读Python清单检查的本人原生许可。精确命令和hash见 `receipt.json`。
目前没有活跃审批提示；不要求重复双击旧入口，不自动重新启动。本人能响应时，才可安排新请求，
许可只适用于其实际范围，不代表全部未来脚本获准。

## 经济与持续消费
本次新增实验、开发结果、独立经济Evidence及实盘收益均为0；已结算研究没有重跑。
唯一待办仍留原Mission与现有知识索引，不新增任务、scheduler或30分钟循环。
Hub原件保存不等于Google上传；会话上传不等于Hub长期无人授权；Mac镜像另有回执。
本轮发布结果见 `cloud-reference.json` / `mac-reference.json`，不以“已归档”替代四段证明。

## 唯一证据目录
Hub：`/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/approval-interaction-20260911/`

- `received-contract.txt`、`source-receipt.json`：本轮完整指令与接收身份。
- `fresh-p0.json`、`scanner-repair-receipt.json`：现场、根因与实际部署。
- `builder-test-results.json`、`desktop-test-results.json`：原始测试及隔离恢复。
- `supporting_manifest_r1.json`：冻结后继，SHA256 `4f4711a3eeb2003d5f124645609e4e039e1e3f219e608e95459f7c3f74d26955`。
- `native-result-capture.json`：本轮Hermes原始会话与registry读回，SHA256 `{sha(B/'native-result-capture.json')}`。
- `receipt.json`、`coordination.json`：真实结果、具体许可缺口与原义务接收状态。
- `INDEPENDENT_PACKAGE.md`、`REVIEW_REQUEST_R1.md`：原标准与适用独立复验入口。
- `preimage/tirith`、`desktop-install-preimage.json`：原身份及恢复映射。

所有历史冻结和失败记录保留。正式Acceptance只由合法独立Acceptor和原canonical消费者形成。
官方依赖来源：[Tirith v0.4.1](https://github.com/sheeki03/tirith/releases/tag/v0.4.1)。
现有Google最新接棒：[latest_handoff.md](https://drive.google.com/file/d/1XtFlLIr4elEgUe5KXTqlqqZ64qwYvBNg/view)。
'''
with (B/'ENTRY.md').open('x') as f:f.write(text)
print(json.dumps({n:sha(B/n) for n in ['receipt.json','coordination.json','ENTRY.md']},ensure_ascii=False))
