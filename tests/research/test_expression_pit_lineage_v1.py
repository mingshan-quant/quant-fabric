import copy,gzip,hashlib,io,json,tempfile,unittest,zipfile
from pathlib import Path
from unittest.mock import patch
from qf.research.expression import pit_lineage_v1 as L
from tests.test_expression_inputs_v1 import ExpressionInputs, encode, sha

class PitLineage(unittest.TestCase):
 def setUp(self):
  self.base=ExpressionInputs('test_positive_and_restart');self.base.setUp()
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name).resolve()
  packet=json.loads(self.base.packet);packet.update(data_start_ms=0,data_end_ms=7200000);self.base.packet=encode(packet);self.base.pit['packet_sha256']=sha(self.base.packet)
  self.pit=gzip.compress(encode(self.base.pit),mtime=0);tasks={}
  for n,symbol in enumerate(self.base.pool):
   pair=symbol[:-4]+'/USDT:USDT';rows=self.base.rows[pair];csv='open_time,open,high,low,close,volume,close_time,quote_volume,count\n'+''.join(','.join(map(str,r[:6]+[0]+r[6:]))+'\n' for r in rows)
   buf=io.BytesIO()
   with zipfile.ZipFile(buf,'w') as z:z.writestr('k.csv',csv)
   raw=buf.getvalue();path=self.root/('a'+str(n)+'.zip');path.write_bytes(raw)
   tasks[str(n)]={'symbol':symbol,'kind':'klines','start_ms':0,'end_ms':7200000,'state':'ACQUIRED','originals':{'archive':{'path':str(path),'bytes':len(raw),'sha256':sha(raw)}}}
  self.manifest=self.root/'manifest.json';self.manifest.write_bytes(encode({'tasks':tasks}));self.manifest_sha=sha(self.manifest.read_bytes())
 def call(self):
  return L.validate(self.manifest,self.base.packet,self.base.futures,self.pit,self.base.source,manifest_sha256=self.manifest_sha,packet_sha256=sha(self.base.packet),pit_sha256=sha(self.pit),strategy_sha256=sha(self.base.source))
 def test_build_from_archive_without_sibling_projection(self):
  self.pit=L.project_activity(self.manifest,self.base.packet)
  self.assertEqual(json.loads(gzip.decompress(self.pit)),self.base.pit)
  self.assertEqual(self.pit,L.project_activity(self.manifest,self.base.packet))
  self.assertEqual(self.call()['checked_rows'],60)
 def test_project_missing_archive_or_gap(self):
  state=json.loads(self.manifest.read_bytes())
  state['tasks']['0']['end_ms']=3600000
  self.manifest.write_bytes(encode(state))
  with self.assertRaisesRegex(ValueError,'archive_gap'):L.project_activity(self.manifest,self.base.packet)
  del state['tasks']['0']
  self.manifest.write_bytes(encode(state))
  with self.assertRaisesRegex(ValueError,'archive_missing'):L.project_activity(self.manifest,self.base.packet)
 def test_positive_repeated_original(self):
  a=self.call();self.assertEqual(a,self.call());self.assertEqual(a['checked_rows'],60);self.assertEqual(a['quote_decimal_rounding_rows'],0);self.assertEqual(a['manifest_input_fingerprint'],'UNVERIFIED');self.assertEqual(a['economic_qualification'],'NOT_GRANTED')
 def test_decimal_rounding_is_exposed_and_overlap_conflict_rejected(self):
  state=json.loads(self.manifest.read_bytes());task=state['tasks']['0'];path=Path(task['originals']['archive']['path'])
  with zipfile.ZipFile(path) as z:body=z.read('k.csv').decode()
  modified=body.replace(',20,2\n',',20.000000000000000001,2\n',1)
  self.assertNotEqual(body,modified)
  buf=io.BytesIO()
  with zipfile.ZipFile(buf,'w') as z:z.writestr('k.csv',modified)
  path.write_bytes(buf.getvalue());task['originals']['archive'].update(bytes=len(buf.getvalue()),sha256=sha(buf.getvalue()))
  self.manifest.write_bytes(encode(state));self.manifest_sha=sha(self.manifest.read_bytes())
  result=self.call();self.assertEqual(result['quote_decimal_rounding_rows'],1);self.assertEqual(result['archive_row_binding'],'VERIFIED_FLOAT64_PROJECTION')
  second=copy.deepcopy(task);p2=self.root/'duplicate.zip';buf2=io.BytesIO()
  with zipfile.ZipFile(buf2,'w') as z:z.writestr('k.csv',body)
  p2.write_bytes(buf2.getvalue());second['originals']['archive']={'path':str(p2),'bytes':len(buf2.getvalue()),'sha256':sha(buf2.getvalue())};state['tasks']['duplicate']=second
  self.manifest.write_bytes(encode(state));self.manifest_sha=sha(self.manifest.read_bytes())
  with self.assertRaisesRegex(ValueError,'expression_pit_archive_conflict'):self.call()
 def test_archive_tamper(self):
  p=next(self.root.glob('*.zip'));p.write_bytes(p.read_bytes()+b'x')
  with self.assertRaisesRegex(ValueError,'pit_pin_changed'):self.call()
 def test_export_extra_tamper(self):
  p=copy.deepcopy(self.base.pit);next(iter(p['pairs'].values()))[0][6]+=1;self.pit=gzip.compress(encode(p),mtime=0)
  with self.assertRaisesRegex(ValueError,'expression_pit_export_mismatch'):self.call()
 def test_export_missing_row(self):
  p=copy.deepcopy(self.base.pit);next(iter(p['pairs'].values())).pop();self.pit=gzip.compress(encode(p),mtime=0)
  with self.assertRaisesRegex(ValueError,'expression_input_rows'):self.call()
 def test_manifest_tamper_before_and_during(self):
  original=L._read_manifest;calls=[0]
  def changed(path):
   calls[0]+=1;raw=original(path);return raw if calls[0]==1 else raw+b' '
  with patch.object(L,'_read_manifest',side_effect=changed):
   with self.assertRaisesRegex(ValueError,'manifest_changed_during_read'):self.call()
  self.manifest.write_bytes(self.manifest.read_bytes()+b' ')
  with self.assertRaisesRegex(ValueError,'manifest_changed'):self.call()
 def test_variant_source_identity(self):
  original=b'original';suffix=b'\nvariant';variant=original+suffix
  self.assertEqual(L.bind_variant(original,variant,original_sha256=sha(original),suffix_sha256=sha(suffix),variant_sha256=sha(variant))['semantic_equivalence'],'UNVERIFIED')
  for candidate in (b'x'+variant,original+b'\nchanged'):
   with self.assertRaises(ValueError):L.bind_variant(original,candidate,original_sha256=sha(original),suffix_sha256=sha(suffix),variant_sha256=sha(variant))
if __name__=='__main__':unittest.main()
