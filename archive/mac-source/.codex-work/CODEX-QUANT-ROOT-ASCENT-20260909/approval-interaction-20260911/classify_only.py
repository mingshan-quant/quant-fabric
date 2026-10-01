"""Classify the recorded command string; never execute it or request consent."""
import hashlib,json,os,pathlib,sys
H=pathlib.Path('/opt/quant-fabric/06_services/hermes/hermes-agent').resolve()
sys.path.insert(0,str(H));os.environ['HERMES_HOME']='/opt/quant-fabric/09_configs/hermes'
B=pathlib.Path('/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909')
cap=json.loads((B/'approval-result-20260911/runtime-capture.json').read_text())
calls=json.loads(next(m['tool_calls'] for m in cap['messages'] if m.get('tool_calls')))
command=json.loads(calls[0]['function']['arguments'])['command']
from tools.approval_detection import detect_dangerous_command
from tools.tirith_security import check_command_security
out={'scope':'CLASSIFICATION_ONLY_NO_TERMINAL_EXECUTION','command_sha256':hashlib.sha256(command.encode()).hexdigest(),
     'dangerous_pattern':detect_dangerous_command(command),'tirith':check_command_security(command)}
for n in ['tools/terminal_tool.py','agent/tool_executor.py','tools/thread_context.py']:
    out[n]=hashlib.sha256((H/n).read_bytes()).hexdigest()
print(json.dumps(out,indent=2))
