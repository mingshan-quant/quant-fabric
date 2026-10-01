"""Record actual, scope-specific sync receipts; no authorization or acceptance changes."""
import datetime,hashlib,json
from pathlib import Path
B=Path(__file__).resolve().parent;K=B.parent/'knowledge'
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
now=datetime.datetime.now(datetime.timezone.utc).isoformat()
cloud={'mission':B.parent.name,'at':now,'status':'SESSION_PUBLICATION_AND_RAW_READBACK_VERIFIED',
 'immutable_entry':{'id':'1Ba3fO8o4Yeki3TsXbmhYnyLBTkQMSNZf','sha256':sha(B/'ENTRY.md')},
 'prior_missing_original_backfilled':{'id':'1K9nvXo2BOiJsWzlNoqfG8FAjRfB8WRdH',
    'sha256':'e381da3724de5c28a98ef81c9336f0a9a06abc72c89e8fa3f4378510474913f0',
    'modified_at':'2026-09-11T08:45:43.332Z'},
 'latest_snapshot':{'id':'1XtFlLIr4elEgUe5KXTqlqqZ64qwYvBNg','revision':208,
    'sha256':'cbf3f2a3f882d92e67f3c1d68275cf7bbb7fa54e6b3c39318401d17c87f0977b',
    'modified_at':'2026-09-11T08:45:39.111Z','raw_byte_readback_match':True},
 'prior_503_origin':'Connector file-upload staging concurrency, not proven Google quota or OAuth rejection.',
 'scope':'Successful current connector session; not indefinite future freshness or Hub offline publication.',
 'unattended_hub_google':'Existing configured publisher reports DEFAULT_GOOGLE_TOKEN_PATH_ABSENT',
 'unchanged_gpt_navigation':'00_START_HERE.md read; GPT-owned navigation not overwritten.',
 'canonical':False}
mirror=json.loads((K/'runtime/last-run.json').read_text())
state=json.loads((K/'runtime/pull-state.json').read_text())
entry=Path('/Users/dengmingshan/Desktop/明山的知识库日志obsidian/明山的知识库日志/CODEX-QUANT-ROOT-ASCENT-20260909.md')
assert sha(entry)==state['entry_sha256']
mac={'mission':B.parent.name,'at':now,'status':'EXISTING_MIRROR_RECONCILED_AND_READBACK_MATCH',
 'receipt':mirror,'entry_sha256':sha(entry),'entry':str(entry),
 'consumer':'com.dengmingshan.quant-root-ascent-20260909.knowledge-pull','interval_seconds':900,
 'registered_runs_observed':24,'last_scheduled_exit_code_observed':0,
 'prior_natural_receipt':{'at':'2026-09-11T08:34:13.390097+00:00','revision':206,
    'sha256':'228d8028eb0c24c82d5ff47923edacc0a0dcf8b17c0cfb01990182bd00ee12fc'},
 'current_scope':'Controlled existing-consumer pull, not a claimed natural multi-day disconnect/reconnect test.',
 'new_dispatches':0,'new_model_calls':0,'canonical':False}
for name,obj in [('cloud-final-reference.json',cloud),('mac-reference.json',mac)]:
 with (B/name).open('x') as f:json.dump(obj,f,ensure_ascii=False,indent=2)
print(json.dumps({n:sha(B/n) for n in ['cloud-final-reference.json','mac-reference.json']}))
