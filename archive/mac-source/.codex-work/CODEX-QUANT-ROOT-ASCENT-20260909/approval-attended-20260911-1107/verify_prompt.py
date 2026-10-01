"""Same-incident read-only evidence and inert installed-TUI behavior probes."""
import hashlib
import json
from pathlib import Path
import subprocess

B = Path(__file__).resolve().parent
SSH = ['ssh', '-F', '/dev/null', '-i', str(Path.home()/'.ssh/aliyun_cloud_hub_01'),
       '-o', 'BatchMode=yes', '-o', 'IdentitiesOnly=yes', '-o', 'IdentityAgent=none',
       '-o', 'StrictHostKeyChecking=yes', '-o', 'LogLevel=ERROR', 'root@47.239.19.85']
REMOTE = r'''
import asyncio, datetime, hashlib, json, os, queue, sqlite3, sys, tempfile
from pathlib import Path
R=Path('/opt/quant-fabric'); H=R/'06_services/hermes/hermes-agent'
B=R/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/approval-attended-20260911-1107'
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
db=sqlite3.connect('file:'+str(R/'09_configs/hermes/state.db')+'?mode=ro',uri=True)
db.row_factory=sqlite3.Row
sid='20260911_190947_477fda'
messages=[dict(x) for x in db.execute('SELECT * FROM messages WHERE session_id=? ORDER BY id',(sid,))]
session=dict(db.execute('SELECT * FROM sessions WHERE id=?',(sid,)).fetchone())
request=(B/'REVIEW_REQUEST_R1.md').read_text()
assert messages[0]['content']==request
call=json.loads(messages[1]['tool_calls'])[0]
command=json.loads(call['function']['arguments'])['command']
assert hashlib.sha256(command.encode()).hexdigest()=='da3f8be01d0b17e87f89ade10a0c8685fa101d994accd2c6b26aef12542f8bf3'
files=['cli.py','hermes_cli/cli_modal_mixin.py','hermes_cli/cli_tui_mixin.py','tools/approval.py']
sources={f:{'sha256':sha(H/f),'text':(H/f).read_text()} for f in files}
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'session':session,
     'request_sha256':sha(B/'REVIEW_REQUEST_R1.md'),'call_id':call['id'],
     'command_sha256':hashlib.sha256(command.encode()).hexdigest(),
     'messages':messages,'launch_end':json.loads((B/'launch_end.json').read_text()),
     'hermes_return_files':[str(x) for x in (B/'hermes-return').rglob('*') if x.is_file()],
     'sources':sources,'production_mutation':False,'model_calls':0,'protected_execution':0}
with tempfile.TemporaryDirectory(prefix='qf-inert-prompt-') as home:
 os.environ['HERMES_HOME']=home
 sys.path.insert(0,str(H))
 import cli
 import hermes_cli.cli_tui_mixin as tui
 from prompt_toolkit import Application
 from prompt_toolkit.buffer import Buffer
 from prompt_toolkit.input import create_pipe_input
 from prompt_toolkit.key_binding import KeyBindings
 from prompt_toolkit.layout import Layout
 from prompt_toolkit.layout.containers import HSplit, Window
 from prompt_toolkit.layout.controls import BufferControl
 from prompt_toolkit.output import DummyOutput
 from prompt_toolkit.data_structures import Size
 class Output(DummyOutput):
  def get_size(self): return Size(rows=rows,columns=cols)
 async def probe(keys,expected):
  c=cli.HermesCLI.__new__(cli.HermesCLI)
  for name in ['approval','sudo','secret','slash_confirm','model_picker','clarify','command_palette']:
   setattr(c,'_'+name+'_state',None)
  c._clarify_freetext=False
  q=queue.Queue()
  c._approval_state={'command':command,'description':'INERT DISPLAY TEST - NO TOOL EXECUTION',
    'choices':c._approval_choices(command,allow_permanent=False,allow_session=False),
    'selected':0,'response_queue':q}
  kb=KeyBindings(); c._tui_bind_overlay_navigation(kb)
  @kb.add('enter')
  def enter(event): c._tui_enter_overlay(event)
  rendered=[]
  with create_pipe_input() as inp:
   app=Application(layout=Layout(HSplit([
       c._tui_overlay_widget(c._get_approval_display_fragments,'_approval_state'),
       Window(height=1),Window(BufferControl(Buffer()),height=3)])),
       input=inp,output=Output(),key_bindings=kb,full_screen=True)
   c._app=app; c._invalidate=app.invalidate
   def render(sender):
    screen=sender.renderer._last_screen
    if screen is not None and not rendered:
     rendered.append('\n'.join(''.join(screen.data_buffer[y][x].char for x in range(cols)) for y in range(rows)))
   app.after_render+=render
   async def send():
    await asyncio.sleep(.05)
    if keys: inp.send_text(keys)
    await asyncio.sleep(.08)
    app.exit()
   await app.run_async(pre_run=lambda:app.create_background_task(send()))
  choice=q.get_nowait() if not q.empty() else None
  text=rendered[0] if rendered else ''
  return {'rows':rows,'columns':cols,'keys':repr(keys),'expected':expected,
   'actual':choice,'choice_match':choice==expected,
   'allow_visible':'Allow once' in text,'deny_visible':'Deny' in text,
   'screen':text,'scope':'installed overlay renderer and native key bindings; not historical Mac screen'}
 results=[]
 for cols,rows in [(80,24),(120,40),(80,12)]:
  os.environ['COLUMNS']=str(cols);os.environ['LINES']=str(rows)
  for keys,expected in [('1','once'),('\x1b[B\r','deny'),('31','once'),('',None)]:
   results.append(asyncio.run(probe(keys,expected)))
 out['inert_tests']=results
 out['all_input_tests_pass']=all(x['choice_match'] for x in results)
 out['all_render_tests_pass']=all(x['allow_visible'] and x['deny_visible'] for x in results)
 out['historical_prompt_visibility']='UNKNOWN_NO_SCREEN_CAPTURE'
 out['historical_key_delivery']='UNKNOWN_NO_INPUT_EVENT_RECORD'
print(json.dumps(out,ensure_ascii=False))
'''

if __name__ == '__main__':
    proc = subprocess.run(SSH+['/opt/quant-fabric/06_services/hermes/hermes-agent/venv/bin/python -B -'],
                          input=REMOTE, text=True, capture_output=True, timeout=90)
    if proc.returncode:
        raise RuntimeError(proc.stderr[-5000:])
    result = json.loads(proc.stdout)
    target = B/'prompt-verification.json'
    with target.open('x') as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    print(json.dumps({'path':str(target),'sha256':hashlib.sha256(target.read_bytes()).hexdigest(),
          'inputs':result['all_input_tests_pass'],'render':result['all_render_tests_pass'],
          'tests':[{k:v for k,v in x.items() if k!='screen'} for x in result['inert_tests']]},ensure_ascii=False))
