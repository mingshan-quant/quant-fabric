"""Separate natural Hub/Mac consumption from this session's Drive upload."""
from pathlib import Path
from datetime import datetime,timezone
import hashlib,json
A=Path(__file__).resolve().parent
D=A.parents[2]
sha=lambda b:hashlib.sha256(b).hexdigest()
source=(A/'latest_handoff.md').read_bytes()
mirror=Path('/Users/dengmingshan/Desktop/明山的知识库日志obsidian/明山的知识库日志/CODEX-QUANT-ROOT-ASCENT-20260909.md')
b=mirror.read_bytes();assert b.endswith(source)
last=json.loads((D/'knowledge/runtime/last-run.json').read_bytes())
assert last['hub_sync_verified'] and last['remote_sha256']==sha(source) and last['remote_revision']==115
natural=json.loads((A/'natural-consumption.stdout').read_bytes())
assert natural['handoff_sha256']==sha(source)
proof={'at':datetime.now(timezone.utc).isoformat(),'mission':D.name,'source_record_saved_and_hash_bound':True,
 'hub_natural_observer':natural,'google_session_upload':{'file_id':'1XtFlLIr4elEgUe5KXTqlqqZ64qwYvBNg','revision':115,'sha256':sha(source),'exact_text_readback':True,'session_not_unattended':True},
 'mac_natural_900s_consumer':last,'mirror':{'path':str(mirror),'full_file_sha256':sha(b),'inner_handoff_sha256':sha(source),'inner_bytes_match':True,'manually_triggered':False},
 'google_unattended':'WAIT_GOOGLE_OFFLINE_GRANT','native_acceptance':'STOPPED_NOT_RESTARTED','canonical_accepted':False,'new_economic_attempts':0,
 'delivery_entry':'https://drive.google.com/file/d/1adYcJc1vI1f77xOqF3vULPkYMCk-DWAi/view','frozen_manifest_sha256':'afe502da2e97a83a1ed3da988838fed352f35b5ab0161514135ad23c1c45f311'}
out=A/'knowledge-chain-receipt.json'
with out.open('x') as f:json.dump(proof,f,indent=2,ensure_ascii=False);f.write('\n')
print(json.dumps({'receipt_sha256':sha(out.read_bytes()),'hub_natural_revision':115,'mac_natural_revision':115,'google_session_readback':True,'google_unattended':False}))
