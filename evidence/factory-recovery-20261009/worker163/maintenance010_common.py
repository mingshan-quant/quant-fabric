"""Fixed010 shared identities. No qualification is issued by this module."""
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import stat
import time

ROOT = Path('/opt/quant-fabric')
BASE = ROOT / '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/factory-governance-sop219-20261009/worker163-candidate'
TASK = 'qf-ft-upgrade-capacity-20261007-windows-private-preflight-010'
CONTRACT = 'qf-windows-private-preflight-20261009-v10'
INPUT = TASK + '.json'
INPUT_SHA = '91881c9b89b2c9b4bba76749a1b12ce2989d3c9f34d9dbd2812434c4edba6628'
PACKAGE_SHA = '23c5b321d6deed904378d80adafb44eee7fbea498fdf0bb32c674436fd163d81'
MANIFEST_SHA = 'ea986d9f0dd62ce99a3b1f405cd176bd90c29ff27709a31aa27fef5afe262f7c'
SOURCE_SHA = 'e411093f824c03cb6947c05cbf26f0c8f85e1451907ac22f13eb78b9d97efba6'
PUBLISHER_SHA = 'fab153c9f710eb38d08ec9d2195dc1259cd691bca6898af63a0ace396a8f67f9'
BUILDER = '01a11dea-f0ee-7b30-b370-23d916676a2e'
SCOPE = ROOT / '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1/expression-r17/successor-intake-r34/grammar-propagation-r4/transport-initial-r12/transport-qualified-r1/review-v2/consumer_migration_scope.json'
OWNER = ROOT / '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/freqtrade-upgrade-capacity-20261007/maintenance-ingestion-v1/consumer_owner_scope.json'
BOOT = ROOT / '10_scripts/research_consumer_bootstrap.py'
CLI = ROOT / '10_scripts/safe_task_ingestion.py'
PYTHON = ROOT / '06_services/cloud-hub-api/venv/bin/python'
PINS = {
 'scope':'f4e029c922dccd9ecda4c3bdf95d4ceef31d98ce07be7c77326fa9611f6b42d3',
 'owner':'0e8511608bc1e65c891c3ae4a9544dfe10223315180dd844ff286e15248aea97',
 'bootstrap':'38d1260c56f1e7b416d01d05d23b4380895f80f9445dd63d5cc93c001bec294b',
 'CLI':'da3a3e243ea74582085cdfa0052455d6a268715cb8f902d348cc0f514a60bb65'}
VERDICT = 'QUALIFIED_EXACT163_SINGLE_READONLY010_INPUT_VIA_ORIGINAL_BOOTSTRAP'
sha = lambda b: hashlib.sha256(b).hexdigest()
def need(ok, reason):
    if not ok: raise ValueError(reason)
def utc(): return datetime.now(timezone.utc).isoformat()
def digest(value):
    need(isinstance(value,str) and re.fullmatch('[0-9a-f]{64}',value), 'full_sha256_required')
    return value
def read(path, limit=2*1024*1024):
    path = Path(path)
    info = path.lstat()
    need(stat.S_ISREG(info.st_mode) and not path.is_symlink() and info.st_nlink==1, 'plain_single_link_required')
    need(info.st_size <= limit, 'input_too_large')
    with path.open('rb') as stream: raw = stream.read(limit+1)
    need(len(raw)<=limit, 'input_grew')
    return raw
def pinned(path, expected):
    raw=read(path)
    need(sha(raw)==digest(expected), 'identity_mismatch:' + Path(path).name)
    return raw
def encode(value): return (json.dumps(value,ensure_ascii=False,indent=2)+'\n').encode()
def exclusive(path, raw):
    fd=os.open(str(path),os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    with os.fdopen(fd,'wb') as stream:
        stream.write(raw); stream.flush(); os.fsync(stream.fileno())
    fd=os.open(str(Path(path).parent),os.O_RDONLY)
    try: os.fsync(fd)
    finally: os.close(fd)
def database():
    db=sqlite3.connect('file:'+str(ROOT/'14_ledgers/v8_canonical_core.sqlite3')+'?mode=ro',uri=True,timeout=3)
    db.row_factory=sqlite3.Row
    db.execute('PRAGMA query_only=ON')
    end=time.monotonic()+5
    db.set_progress_handler(lambda:int(time.monotonic()>end),10000)
    db.execute('BEGIN')
    return db
def ceiling(db):
    return db.execute('SELECT COALESCE(MAX(commit_seq),0) FROM commits').fetchone()[0]
def payload_valid(d):
    expected={'task_id':TASK,'task_type':'worker_system_observability','target_node':'local-01',
       'priority':30,'require_worker_version':'1.1.23.163',
       'params':{'maintenance_contract':CONTRACT,'read_only':True,'no_model_call':True,
           'research_only':True,'trading_forbidden':True,'live_forbidden':True,'deploy_forbidden':True}}
    need(d==expected,'fixed010_payload_required')
def validate_review(review, package_review, package_review_sha):
    need(review.get('verdict')==VERDICT,'010_technical_qualification_required')
    who=review.get('reviewer_thread_id')
    need(isinstance(who,str) and who and who!=BUILDER,'independent_reviewer_required')
    need(review.get('pins')==PINS,'bootstrap_owner_scope_cli_pins_required')
    need(review.get('entry')==str(CLI) and review.get('root')==str(ROOT),'original_entry_required')
    need(review.get('approved_input_sha256')=={INPUT:INPUT_SHA},'single010_fullhash_required')
    for key, expected in {'worker_package_sha256':PACKAGE_SHA,'worker_manifest_sha256':MANIFEST_SHA,
                         'worker_source_sha256':SOURCE_SHA,'package_review_sha256':package_review_sha}.items():
        need(review.get(key)==expected,'review_binding:'+key)
    need(review.get('blocking_findings')==[],'unresolved_blocking_findings')
    for key in ('Hermes_signature','Registry_signature','resource_grant','research_or_trading_authorized'):
        need(review.get(key) is False,'technical_only:'+key)
    need(package_review.get('verdict')=='QUALIFIED_FIXED_WORKER_MAINTENANCE_CANDIDATE','package_qualification_required')
    for key,value in {'package_sha256':PACKAGE_SHA,'manifest_sha256':MANIFEST_SHA,
                      'source_hash':SOURCE_SHA,'publisher_sha256':PUBLISHER_SHA,
                      'native_qualification_only':True,'formal_research_activation_authorized':False,
                      'source_scope_qualified':True,'blocking_findings':[]}.items():
        need(package_review.get(key)==value,'package_review_binding:'+key)
def fresh(worker, expected_generation=None, now=None):
    now=now or datetime.now(timezone.utc)
    stamp=worker.get('timestamp') or worker.get('last_seen')
    dt=datetime.fromisoformat(str(stamp).replace('Z','+00:00'))
    need(dt.tzinfo is not None and 0<=(now-dt).total_seconds()<120,'worker_not_fresh')
    need(worker.get('worker_version')=='1.1.23.163','worker_not163')
    need(worker.get('package_hash')==PACKAGE_SHA and worker.get('runtime_source_hash')==SOURCE_SHA,'worker_identity_mismatch')
    need(worker.get('startup_owner')=='task_scheduler_worker_host','startup_owner_mismatch')
    need(not worker.get('current_task') and not worker.get('current_claim_id'),'worker_not_idle')
    generation=worker.get('runtime_instance_id') or worker.get('worker_generation')
    need(isinstance(generation,str) and generation,'generation_missing')
    if worker.get('runtime_instance_id') and worker.get('worker_generation'):
        need(worker['runtime_instance_id']==worker['worker_generation'],'generation_conflict')
    need(expected_generation is None or generation==expected_generation,'generation_changed_since_dryrun')
    return {'generation':generation,'timestamp':stamp,'package_hash':PACKAGE_SHA,'source_hash':SOURCE_SHA,'version':'1.1.23.163'}
