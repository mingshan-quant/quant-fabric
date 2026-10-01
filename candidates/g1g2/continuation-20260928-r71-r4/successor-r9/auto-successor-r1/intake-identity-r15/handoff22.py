"""Reuse accepted source21 utilities; bind the independently reviewed intake22."""
import hashlib
from pathlib import Path
import types

ROOT=Path('/opt/quant-fabric')
BASE=Path('04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1')
REL=BASE/'intake-identity-r15'
if Path(__file__)!=ROOT/REL/'handoff22.py':raise ValueError('handoff22:physical_path')
path=ROOT/BASE/'finite-migration-r13/receiver-compat/handoff21.py'
raw=path.read_bytes()
if path.resolve()!=path or hashlib.sha256(raw).hexdigest()!='edc16fac745b3b4d27d8c458eeda7e7dab53f6ec87b6c6d6b631715a698a9428':
    raise ValueError('handoff22:original_pin')
original=types.ModuleType('qualified_handoff21');original.__file__=str(path)
exec(compile(raw,str(path),'exec',dont_inherit=True),original.__dict__)
for name in ('require','digest','read','decode','encoded','save','reference','checked_ref',
    'datetime','timezone','BINDINGS','ENGINEERING','MIGRATION_MANIFEST_PATH','MIGRATION_SCOPE'):
    globals()[name]=getattr(original,name)
PINS=dict(original.PINS,intake_helper='3562bab82685d8389af94d10f6cf11a0d0ca70e61331a0f4077aa942c400aac9')
INTAKE_REPAIR_MANIFEST_PATH=str(REL/'review-r15/manifest.json')
