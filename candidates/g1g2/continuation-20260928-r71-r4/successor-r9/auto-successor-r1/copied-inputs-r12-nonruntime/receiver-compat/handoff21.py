"""Versioned reference utilities; old handoff stays immutable and is not called."""
import hashlib
from pathlib import Path
import types

REL = Path('04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1/finite-migration-r12/receiver-compat')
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
PINS = dict(intake_helper='2aa1ba78dfc0e04e172925f6f580a310147a23107661b8afc9345e4b0dfe672a', release='40d0280db56892a3c5201c8fc6e50fa009dc8121f07d44d55c043160ab5d5c4f',
            signer='b8c2b871aabb7d056b78613704c1a62817ea30af94f7a64035b62e809118318d')
ENGINEERING = {'path': '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1/finite-migration-r12/receiver-compat/receiver-engineering21.json', 'sha256': '1839e5325dea5e65650a09ca77a1566a7000e5299baa60202bc31dae863f880d'}
MIGRATION_MANIFEST_PATH = '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1/finite-migration-r12/review-r12/manifest.json'
MIGRATION_SCOPE = {'path': '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1/finite-migration-r12/review-r12/consumer_migration_scope.json', 'sha256': '96ae8ed4bd334ca83cbbcc459462d63cb64f291066c8e050b2f4ef7c72434821'}
