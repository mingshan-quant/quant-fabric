"""Versioned reference utilities; old handoff stays immutable and is not called."""
import hashlib
from pathlib import Path
import types

REL = Path('04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1/finite-migration-r5/receiver-compat')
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
PINS = dict(intake_helper='be131ad1b4d101bd748166eb05bdf349f4163467b1da7082bc9d52828f1ee1f1', release='c3f3ef21aedaa0fedbb8ba7c796647bbabb6cb8cd1408c84c7055cf4ab9013b3',
            signer='b8c2b871aabb7d056b78613704c1a62817ea30af94f7a64035b62e809118318d')
ENGINEERING = {'path': '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1/finite-migration-r5/receiver-compat/receiver-engineering21.json', 'sha256': '2e31dab8ed37965687bd34b72023f4f07595d4bd1721d7116d0456016f1877e5'}
MIGRATION_MANIFEST_PATH = '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1/finite-migration-r5/review-r5/manifest.json'
MIGRATION_SCOPE = {'path': '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1/finite-migration-r5/review-r5/consumer_migration_scope.json', 'sha256': '8f6d6f081c140254443bac6db033f9517290417f4f01759f5ae50b3c31436353'}
