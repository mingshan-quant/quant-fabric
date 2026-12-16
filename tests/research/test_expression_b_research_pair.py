"""Synthetic B context: no configuration registration, writer, or orders."""
import copy,hashlib,json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import continuing_plan as C
from qf.research import runtime_context_v1 as R
from producer import research_funding_clock as F

class FixedBPair(unittest.TestCase):
 def setUp(self):
  self.pairs=[f'X{i:02d}/USDT:USDT' for i in range(30)];pool=[f'X{i:02d}USDT' for i in range(30)]
  digest=hashlib.sha256(b'a').hexdigest();names={p.replace('/','_').replace(':','_')+'-1h-'+k+'.json':digest for p in self.pairs for k in ('futures','mark','funding_rate')}
  temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup);self.directory=Path(temp.name);(self.directory/'futures').mkdir()
  for name in names:(self.directory/'futures'/name).write_bytes(b'a')
  self.packet={'pool':pool,'path_members':{name:{'sha256':h} for name,h in names.items()}}
  self.index={symbol:[{'sha256':digest,'bytes':1,'path':'historical'}] for symbol in pool}
  self.indexraw=json.dumps(self.index,sort_keys=True).encode();indexsha=hashlib.sha256(self.indexraw).hexdigest()
  self.packet['exact_funding_index_sha256']=indexsha
  self.raw=json.dumps(self.packet).encode()
  self.context={'research_configuration':{'pairs':self.pairs,'research_expression_b':True,'funding_time_contract':'EXACT_MS_V1','funding_archive_index_sha256':indexsha},'expression_originals':{'profile':{},'packet':self.raw,'pit':b'pit','source':b'source','config':b'config','funding_index':self.indexraw},
   'config':{'datadir':str(self.directory),'dry_run':True,'dry_run_wallet':600.,'available_capital':600.,'stake_amount':40.,'max_open_trades':12,'fee':.0035,'exchange':{'pair_whitelist':self.pairs}},'data_sha256':names,'manifest':{'identity':{'funding_time_contract':'EXACT_MS_V1','funding_archive_index_sha256':indexsha,'files':{k:{'sha256':v} for k,v in names.items()}}}}
  a=patch.object(R,'_expression_isolated_binding',return_value={'profile_id':'1'*64});a.start();self.addCleanup(a.stop)
  self.funding={'method':F.CONTRACT,'pairs':{p:{'pages':[{'sha256':digest,'bytes':1}]} for p in self.pairs}}
  b=patch.object(F,'make_binding',return_value=self.funding);b.start();self.addCleanup(b.stop)
 def test_one_anchor_keeps_all_data_and_original_budget(self):
  result=C.research_pair(self.context,self.pairs[0]);self.assertEqual(len(result['data_sha256']),90)
  self.assertEqual(result['config']['exchange']['pair_whitelist'],self.pairs)
  self.assertEqual([result['config'][k] for k in ('dry_run_wallet','available_capital','stake_amount','max_open_trades')],[600.,600.,40.,12])
  self.assertEqual(result['expression_research_binding']['profile_id'],'1'*64)
 def test_wrong_budget_pool_funding_or_source_rejected(self):
  for change in ('budget','pool','missing','price','funding','anchor'):
   c=copy.deepcopy(self.context)
   if change=='budget':c['config']['stake_amount']=20
   elif change=='pool':c['research_configuration']['pairs']=c['research_configuration']['pairs'][:-1]
   elif change=='missing':c['data_sha256'].pop(next(iter(c['data_sha256'])))
   elif change=='price':c['data_sha256'][next(iter(c['data_sha256']))]='b'*64
   elif change=='funding':c['research_configuration'].pop('funding_time_contract')
   with self.subTest(change=change),self.assertRaises(ValueError):C.research_pair(c,self.pairs[1] if change=='anchor' else self.pairs[0])
 def test_funding_declaration_and_actual_bytes_must_match_manifest(self):
  name=next(x for x in self.context['data_sha256'] if x.endswith('funding_rate.json'))
  altered=copy.deepcopy(self.context);altered['data_sha256'][name]='b'*64
  with self.assertRaises(ValueError):C.research_pair(altered,self.pairs[0])
  path=self.directory/'futures'/name;path.write_bytes(b'changed')
  with self.assertRaises(ValueError):C.research_pair(self.context,self.pairs[0])
 def test_funding_source_page_and_index_must_match_packet(self):
  self.funding['pairs'][self.pairs[0]]['pages'][0]['sha256']='f'*64
  with self.assertRaises(ValueError):C.research_pair(self.context,self.pairs[0])
  self.funding['pairs'][self.pairs[0]]['pages'][0]['sha256']=self.index[next(iter(self.index))][0]['sha256']
  self.context['expression_originals']['funding_index']+=b' '
  with self.assertRaises(ValueError):C.research_pair(self.context,self.pairs[0])
