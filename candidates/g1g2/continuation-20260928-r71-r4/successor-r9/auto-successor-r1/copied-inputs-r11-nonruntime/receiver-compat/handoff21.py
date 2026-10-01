"""Versioned reference utilities; old handoff stays immutable and is not called."""
import hashlib
from pathlib import Path
import types

REL = Path('04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1/finite-migration-r10/receiver-compat')
root = Path(__file__)
for _ in (REL / 'handoff21.py').parts:
    root = root.parent
if root / REL / 'handoff21.py' != Path(__file__) or root.resolve() != root:
    raise ValueError('handoff21:physical_versioned_path')
path = root / '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/deploy-versioned-r1/qualification-integration-r1/handoff.py'
if path.resolve() != path or not path.is_file() or path.stat().st_size > 1048576:
    raise ValueError('handoff21:original_utilities_path')
source = path.read_bytes()
if hashlib.sha256(source).hexdigest() != 'e91d33b159c813524a82df299ad5e989d3030d41438c0fc911f1a3e748a246b9':
    raise ValueError('handoff21:original_utilities_pin')
original = types.ModuleType('original_reference_utilities')
original.__file__ = str(path)
exec(compile(source, str(path), 'exec', dont_inherit=True), original.__dict__)
for name in ('require', 'digest', 'read', 'decode', 'encoded', 'save', 'reference',
             'checked_ref', 'datetime', 'timezone', 'BINDINGS'):
    globals()[name] = getattr(original, name)
PINS = dict(intake_helper='668377d0c5d078c0e0c8b32d3e3ef478ceb27540847809851f088086ac72f526', release='79ac029a7f186cbe73f3860d48572133f52dddc6c1c85b96975c815b9c4dddb6',
            signer='b8c2b871aabb7d056b78613704c1a62817ea30af94f7a64035b62e809118318d')
ENGINEERING = {'path': '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1/finite-migration-r10/receiver-compat/receiver-engineering21.json', 'sha256': 'ff8b89592d51f15db5b6f84498d9fc426c300bbea9e2aa7cf0e4ccbca32388ab'}
MIGRATION_MANIFEST_PATH = '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1/finite-migration-r10/review-r10/manifest.json'
MIGRATION_SCOPE = {'path': '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1/finite-migration-r10/review-r10/consumer_migration_scope.json', 'sha256': 'd25cf0536174bd23b6ddbba8bb7b7ef7488c89e63767af31468b991ef9b1c212'}
