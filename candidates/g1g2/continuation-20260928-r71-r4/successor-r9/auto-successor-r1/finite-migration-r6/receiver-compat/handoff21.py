"""Versioned reference utilities; old handoff stays immutable and is not called."""
import hashlib
from pathlib import Path
import types

REL = Path('04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1/finite-migration-r6/receiver-compat')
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
PINS = dict(intake_helper='7a62309d7732491885acaee308150e2be3155d0c2c7f93e7dcafefe3d784d311', release='f64351e1a8641c16b00dd8131960ec381c61e18fc61a60202de43b146cfde049',
            signer='b8c2b871aabb7d056b78613704c1a62817ea30af94f7a64035b62e809118318d')
ENGINEERING = {'path': '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1/finite-migration-r6/receiver-compat/receiver-engineering21.json', 'sha256': '81f950b7dafd9cc37cc8ab081b55da65ee487429310a69325d4d5200e2d8a0ff'}
MIGRATION_MANIFEST_PATH = '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1/finite-migration-r6/review-r6/manifest.json'
MIGRATION_SCOPE = {'path': '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1/finite-migration-r6/review-r6/consumer_migration_scope.json', 'sha256': '184518062fbe85ee4865933298378e9d8d78b8d918d0bb57cef5577e206aec56'}
