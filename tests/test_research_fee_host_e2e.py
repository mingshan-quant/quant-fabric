"""Isolated actual Host child and coarse journal; guest transport is a test substitute."""
import base64,io,json,math,os,shutil,site,subprocess,sys,tarfile,tempfile,time,unittest,zipfile
from contextlib import nullcontext
from datetime import datetime,timedelta,timezone
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/'tools'),str(ROOT/'core/producer'),str(ROOT/'tests')]
from producer import pit_history as P,macos_resident_host as H,node_runtime_v1 as N
from test_panel_from_pit import Fixture
import supply_core as S

class TrendFixture(Fixture):
 def __init__(self):
  super().__init__()
  if os.environ.get('QF_TEST_ORIGINAL_QUOTE_TAR'):self.symbols=('BTCUSDT','ETHUSDT','LATEUSDT')
 def archive(self,key):
  parts=key.split('/');period,kind,symbol=parts[3:6];monthly=period=='monthly'
  day=datetime.strptime(Path(key).stem[-(7 if monthly else 10):],'%Y-%m' if monthly else '%Y-%m-%d').replace(tzinfo=timezone.utc)
  stop=(day.replace(day=28)+timedelta(days=4)).replace(day=1) if monthly else day+timedelta(days=1)
  rows=[];at=day;base=datetime(2024,12,28,tzinfo=timezone.utc)
  while at<stop:
   stamp=int(at.timestamp()*1000);hours=(at-base).total_seconds()/3600;direction={'AAAUSDT':1,'BBBUSDT':-1,'BTCUSDT':1,'ETHUSDT':-1,'LATEUSDT':0}[symbol]
   if kind=='fundingRate':
    if at.hour%8==0:rows.append(f'{stamp+1},8,0.0000')
   else:
    price=10*math.exp(direction*.004*hours)
    rows.append(f'{stamp},{price},{price*1.01},{price*.99},{price},7,{stamp+3599999},1000,10,3,400,0')
   at+=timedelta(hours=1)
  head='calc_time,funding_interval_hours,last_funding_rate' if kind=='fundingRate' else 'open_time,open,high,low,close,volume,close_time,quote_volume,count,taker_buy_volume,taker_buy_quote_volume,ignore'
  out=io.BytesIO()
  with zipfile.ZipFile(out,'w',zipfile.ZIP_DEFLATED) as z:
   member=zipfile.ZipInfo(Path(key).name.removesuffix('.zip')+'.csv',date_time=(2025,1,1,0,0,0));z.writestr(member,head+'\n'+'\n'.join(rows)+'\n',zipfile.ZIP_DEFLATED)
  return out.getvalue()

class FeeHostActualChild(unittest.TestCase):
 def test_actual_host_child_records_authenticated_fixture_fee(self):
  evidence=os.environ.get('QF_TEST_EVIDENCE_DIR')
  manager=nullcontext(evidence) if evidence else tempfile.TemporaryDirectory()
  with manager as tmp:
   root=Path(tmp).resolve()
   if evidence:root.mkdir(mode=0o700,parents=False,exist_ok=False)
   archive=root/'PIT';trend=os.environ.get('QF_TEST_TREND_FIXTURE')=='1';original_tar=os.environ.get('QF_TEST_ORIGINAL_QUOTE_TAR');src=TrendFixture() if trend else Fixture();symbols=['BTCUSDT','ETHUSDT'] if original_tar else ['AAAUSDT','BBBUSDT']
   P.initialize(archive,'2024-12-29T00:00:00Z','2025-01-04T00:00:00Z',candle_archive='daily')
   P.discover(archive,requests=100,read=src.read);P.collect(archive,files=1000,read=src.read)
   bundle=root/'pit-coarse';bundle.mkdir();shutil.copytree(ROOT/'tools',bundle/'tools');shutil.copytree(ROOT/'core',bundle/'core');shutil.copytree(ROOT/'producer',bundle/'producer')
   (bundle/'config').mkdir();config=(ROOT/'tests/fixtures/auto-tail/research-config.json').read_bytes();(bundle/'config/node_research.json').write_bytes(config)
   spec=dict(start='2025-01-01',end='2025-01-03',partial_quarters=True,pools=[symbols],generators=['grammar:momentum:0'],capital=600,fee_bps=35,min_n=2,draws=199 if trend else 9,confirm_draws=199 if trend else 9,warmup_hours=49,budget_seconds=60,workers=1,alpha_rebalances=[24])
   (bundle/'COARSE.json').write_bytes(H.wire(spec))
   files=H.CoarseBlocks.files|{'tools/alpha_grammar.py'}
   if trend:
    index={};archive_manifest=P.load_manifest(archive)
    for symbol in symbols:
     events=[]
     for task in archive_manifest['tasks'].values():
      if task['kind']=='fundingRate' and task['symbol']==symbol and task['state']=='ACQUIRED':
       for row in P.archive_rows(task):
        at=datetime.fromtimestamp((row[0]-1)/1000,timezone.utc);hours=(at-datetime(2024,12,28,tzinfo=timezone.utc)).total_seconds()/3600
        mark=10*math.exp((1 if symbol in ('AAAUSDT','BTCUSDT') else -1)*.004*hours)
        events.append({'symbol':symbol,'fundingTime':row[0],'fundingRate':row[2],'markPrice':str(mark),'rateType':'Regular'})
     page=root/(symbol+'-funding.json');raw=S.canonical(events);page.write_bytes(raw)
     index[symbol]=[{'path':str(page),'bytes':len(raw),'sha256':S.digest(raw)}]
    (bundle/'FUNDING.json').write_bytes(S.canonical(index));files|={'FUNDING.json','core/producer/development_funnel.py'}
   pins={name:H.sha((bundle/name).read_bytes()) for name in files}
   guest=root/'guest';(guest/'producer').mkdir(parents=True)
   shutil.copytree(ROOT/'producer',guest/'producer',dirs_exist_ok=True)
   for name in N.SOURCE_FILES:
    if name.startswith('core/producer/'):
     out=guest/N.installed_source_name(name);out.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(ROOT/name,out)
   shutil.copyfile(ROOT/'producer/contract_v1.py',guest/'producer/signed_wire_contract_v1.py')
   for name in ('handoff','state/candidate_execution_commission','inbox/execution_commission'):(guest/name).mkdir(parents=True,exist_ok=True)
   (guest/'state/.core-pack.lock').write_bytes(b'')
   now=datetime.now(timezone.utc);stamp=lambda dt:dt.strftime('%Y-%m-%dT%H:%M:%SZ')
   rows=[]
   for symbol in ('AAAUSDT','BBBUSDT'):
    body=S.canonical({'symbol':symbol,'makerCommissionRate':'0.0002','takerCommissionRate':'0.0005'})
    rows.append({'body_base64':base64.b64encode(body).decode(),'bytes':len(body),'sha256':S.digest(body),'endpoint':'/fapi/v1/commissionRate','http_status':200,'received_at':stamp(now-timedelta(seconds=1))})
   scope={'account_scope':['LIVE','binance','fixture'],'reader_source_commit':'a'*40};pairs=['AAA/USDT:USDT','BBB/USDT:USDT']
   quote=S.canonical(dict(schema_version=1,producer_id='synthetic',**scope,valid_until=stamp(now+timedelta(hours=1)),original_sources=rows));pin=S.digest(quote)
   (guest/'state/candidate_execution_commission/CURRENT.json').write_bytes(quote);(guest/'handoff/HANDOFF.json').write_bytes(S.canonical({'producer_id':'synthetic'}));(guest/'inbox/execution_commission'/(pin+'.json')).write_bytes(quote)
   offer=dict(state='AVAILABLE',bytes=len(quote),sha256=pin,body_base64=base64.b64encode(quote).decode());wire=S.canonical(dict(producer_id='synthetic',execution_commission_candidate=offer));wh=S.digest(wire);wirepath='inbox/execution_commission/'+wh+'.http.json';(guest/wirepath).write_bytes(wire)
   proof=dict(http_content_encoding='identity',http_wire_sha256=wh,http_wire_bytes=len(wire),path='/api/research/status',request_sha256='a'*64)
   state=dict(scope_sha256=S.digest(dict(scope=scope,producer_id='synthetic',template=dict(registered_rule_pairs=pairs))),original_ref=dict(bytes=len(quote),sha256=pin),transport_ref=dict(path=wirepath,bytes=len(wire),sha256=wh,proof=proof))
   (guest/'state/native_execution_commission_candidate.json').write_bytes(S.canonical(state))
   actor='synthetic';authorized=pairs
   if original_tar:
    with tarfile.open(original_tar,'r:') as tar:
     for member in tar:
      name=Path(member.name)
      if not member.isfile() or name.is_absolute() or '..' in name.parts:raise ValueError('fixture_public_tar_path')
      destination=guest/name;destination.parent.mkdir(parents=True,exist_ok=True);destination.write_bytes(tar.extractfile(member).read())
    original_policy=json.loads((guest/'FEE_POLICY.json').read_bytes());scope=original_policy['scope'];actor=original_policy['producer'];authorized=original_policy['authorized_pairs'];pairs=[symbol[:-4]+'/USDT:USDT' for symbol in symbols]
   module=guest/'producer/research_fee_snapshot.py';manifest=H.wire({'files':{'producer/research_fee_snapshot.py':{'sha256':H.sha(module.read_bytes())}}});(guest/'NODE_SOURCE_MANIFEST.json').write_bytes(manifest)
   (root/'runtime-state').mkdir();host_state=root/'runtime-state/HOST_STATE.json'
   interpreter=os.environ.get('QF_TEST_HOST_PYTHON')
   if not interpreter:
    venv=root/'python-env';subprocess.run([sys.executable,'-m','venv','--system-site-packages',str(venv)],check=True,capture_output=True)
    packages=next((venv/'lib').glob('python*/site-packages'))
    for item in Path(site.getusersitepackages()).iterdir():
     destination=packages/item.name
     if not destination.exists():destination.symlink_to(item,target_is_directory=item.is_dir())
    interpreter=str(venv/'bin/python')
   probe=subprocess.run([interpreter,'-I','-B','-c','import os,numpy,pandas; print(os.getuid(),numpy.__version__,pandas.__version__)'],capture_output=True,text=True)
   self.assertEqual(probe.returncode,0,probe.stderr);print('ISOLATED_PYTHON_PREFLIGHT',probe.stdout.strip(),flush=True)
   policy={'research_volume':'qf-r-synthetic-test','files':pins,'fee_quote':dict(scope=scope,producer=actor,authorized_pairs=authorized,candidate_fee_stage=True)}
   def call(args,*,input=None,timeout=5):
    script=args[-1].replace('/qf/runtime',str(guest))
    return subprocess.run([sys.executable,'-I','-B','-c',script],input=input,capture_output=True,timeout=timeout)
   def active(call,volume,*,with_writer=False):return ('a'*64,config) if with_writer else config
   def record(started):H.atomic(host_state,{'pit_archive':{'coarse_blocks':started}})
   with patch.object(H,'HERE',root),patch.object(H,'MANIFEST',H.sha(manifest)),patch.object(H,'active_research_config',side_effect=active),patch.object(sys,'executable',interpreter):
    coarse=H.CoarseBlocks(policy,archive,call,lambda:True,60,record)
    coarse.tick({},time.time());self.assertIsNotNone(coarse.child)
    prior=json.loads(host_state.read_bytes())['pit_archive']['coarse_blocks']
    exit_code=coarse.child.wait(timeout=60)
    for name,stream in (('CHILD.stdout',coarse.output),('CHILD.stderr',coarse.errors)):
     stream.seek(0);(root/name).write_bytes(stream.read())
    (root/'CHILD.exit').write_text(str(exit_code)+'\n')
    terminal=coarse.tick(prior,time.time())
    (root/'HOST_TERMINAL.json').write_bytes(H.wire(terminal))
    print('ISOLATED_TERMINAL',json.dumps(terminal,sort_keys=True),flush=True)
    self.assertEqual(prior['research_fee_quote_state'],'QUOTE_BOUND_FOR_LAUNCH')
    self.assertEqual(terminal['status'],'RAN',terminal)
    lines=(archive/'coarse-blocks/blocks.jsonl').read_text().splitlines();self.assertEqual(len(lines),1)
    line=json.loads(lines[0]);self.assertEqual(line['spec']['fee_bps'],5)
    self.assertEqual(line['attempt_start']['fee_binding_sha256'],prior['research_fee_binding_sha256'])
    receipt=json.loads((archive/'coarse-blocks/receipts'/(line['block_id']+'.json')).read_bytes())
    self.assertEqual(receipt['attempt_start']['fee_binding_sha256'],prior['research_fee_binding_sha256'])
    self.assertEqual(receipt['attempt_start']['fee_host_state_sha256'],line['attempt_start']['fee_host_state_sha256'])
    if trend:
     program=str(bundle/'tools/run_research_block.py');state_path=str(archive/'coarse-blocks')
     planned=subprocess.run([interpreter,'-I','-B',program,'--state',state_path,'--fine-development-list'],capture_output=True,text=True)
     (root/'FINE_PLAN.stdout').write_text(planned.stdout);(root/'FINE_PLAN.stderr').write_text(planned.stderr)
     self.assertEqual(planned.returncode,0,planned.stderr)
     candidates=json.loads(planned.stdout)['current'];self.assertTrue(candidates,'original DEVELOPMENT_FINE_ONLY selection was empty')
     item=candidates[0];destination=root/'fine-book'
     command=[interpreter,'-I','-B',program,'--root',str(archive),'--runtime',str(bundle),'--state',state_path,
              '--fine-export',item['question_id'],'--fine-development-receipt',item['receipt_sha256'],
              '--fine-destination',str(destination),'--exact-settlements',str(bundle/'FUNDING.json')]
     exported=subprocess.run(command,capture_output=True,text=True)
     (root/'FINE_EXPORT.stdout').write_text(exported.stdout);(root/'FINE_EXPORT.stderr').write_text(exported.stderr)
     self.assertEqual(exported.returncode,0,exported.stderr)
     self.assertEqual(json.loads(exported.stdout)['fee_evidence_files'],2)
