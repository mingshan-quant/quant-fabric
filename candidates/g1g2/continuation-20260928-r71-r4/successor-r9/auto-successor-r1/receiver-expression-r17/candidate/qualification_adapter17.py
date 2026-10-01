"""Retain original qualification/signature/registration gates; bind expression scope."""
import hashlib
import importlib
from pathlib import Path
import types

IDENTITY_SHA = '065f91517eb30cae9789442d870fdd196ed5a202ee3a119f0a586bd00930bbb1'
REL = Path('04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1/receiver-expression-r17/candidate')


def runtime(root):
    root = Path(root)
    path = root / REL / 'receiver_identity17.py'
    if path.resolve() != path or not path.is_file() or path.stat().st_size > 1048576:
        raise ValueError('qualification17:physical_identity')
    source = path.read_bytes()
    if hashlib.sha256(source).hexdigest() != IDENTITY_SHA:
        raise ValueError('qualification17:identity_pin')
    i = types.ModuleType('expression_qualification_identity17')
    i.__file__ = str(path)
    exec(compile(source, str(path), 'exec', dont_inherit=True), i.__dict__)
    old = i.retained(root)
    h, _ = old.original(root)
    # Only the retained receiver's explicit release ref can select this version.
    config = h.decode(h.read(root / '09_configs/research_settlement_receiver.json'))
    release = config['release']
    f, pins = i.installed(root, root / release['path'], release['sha256'])
    context = i.authenticate(root, root / release['path'], release['sha256'])
    artifacts = i.artifact_binding(old, h, root,
        h.decode(h.checked_ref(root, context['binding']['migration_manifest'])))
    i.require(config['intake_helper'] == artifacts['prepare_native_intake17.py']
              and config['qualification_adapter'] == artifacts['qualification_adapter17.py']
              and config['engineering_manifest'] == context['binding']['migration_manifest'], 'explicit_receiver_config')
    wrapper = i.load(root, artifacts['prepare_native_intake17.py'], 'expression_intake17')
    p = wrapper.retained_helper(root)
    p.installed(root, root / release['path'], release['sha256'])
    h.PINS = dict(intake_helper=artifacts['prepare_native_intake17.py']['sha256'],
                  release=release['sha256'], signer=i.SIGNER_SHA)
    h.MIGRATION_MANIFEST_PATH = context['binding']['migration_manifest']['path']
    h.MIGRATION_SCOPE = context['binding']['migration_scope']
    h.ENGINEERING = context['binding']['engineering']
    path = root / i.OLD / 'qualification_adapter21.py'
    source = old.raw(path, i.QUALIFICATION_SHA, 1048576)
    a = types.ModuleType('retained_qualification21_expression_binding')
    a.__file__ = __file__
    exec(compile(source, str(path), 'exec', dont_inherit=True), a.__dict__)
    r = importlib.import_module('canonical_delivery_registry')
    a._runtime = lambda requested: (h, p, f, r, pins) if Path(requested) == root else i.require(False, 'runtime_root')
    return a


def prepare(root, out, packed_path, engineering_manifest_path):
    return runtime(root).prepare(root, out, packed_path, engineering_manifest_path)


def register(root, manifest_path, signature_path, event_id):
    return runtime(root).register(root, manifest_path, signature_path, event_id)
