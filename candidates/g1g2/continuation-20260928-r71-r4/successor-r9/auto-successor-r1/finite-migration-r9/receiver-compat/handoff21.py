"""Versioned reference utilities; old handoff stays immutable and is not called."""
import hashlib
from pathlib import Path
import types

REL = Path('04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1/finite-migration-r9/receiver-compat')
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
PINS = dict(intake_helper='99674572b46c0a61bd66b4c4ac04ec343163a91d27a2202547add50b520c43c2', release='79dd01452fbd326f71666cdb06a567dc896a9958edc2bf4a07ede0287742d44b',
            signer='b8c2b871aabb7d056b78613704c1a62817ea30af94f7a64035b62e809118318d')
ENGINEERING = {'path': '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1/finite-migration-r9/receiver-compat/receiver-engineering21.json', 'sha256': '63bad846c378751fb6656d386983dcb534b3cb8e187f71ee9b05e4a821047484'}
MIGRATION_MANIFEST_PATH = '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1/finite-migration-r9/review-r9/manifest.json'
MIGRATION_SCOPE = {'path': '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1/finite-migration-r9/review-r9/consumer_migration_scope.json', 'sha256': 'c8aa4a2092c0548d05aa0f230fc4511fb4998b1f9e73c58d03c19c9f272afdb0'}
