"""Versioned, read-only routing of original custody proof through the exact r2 intake."""
from pathlib import Path
import types

NAMESPACE = Path('04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1/expression-r17/successor-intake-r34/grammar-propagation-r4/loader-integration-r1')
ORIGINAL_HELPER = Path('04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1/expression-r17/successor-intake-r34/grammar-propagation-r4/registration-recovery-r10/candidate/recover_registered_custody_r10.py')
ORIGINAL_HELPER_SHA = 'cecb84c4def7f5d0497eba7d6d4413617eee05c69eaa838bdc514d81118598d4'
ADAPTER_SHA = '940ed8993b6eafe293396807413f7b4f418cdd888e301d5114e0b06716e4dab3'


class BoundHelper:
    # Keep the original historical refs used by the frozen R14 proof. Only
    # original_authority's CURRENT loader route is explicitly versioned.
    READ_NAMES = {'CHILD_PIN', 'ENGINEERING_PIN', 'FREEZE', 'LIVE', 'POLICY',
                  'REPORT', 'SIGNATURE', 'SIGNATURE_PIN', 'checked', 'module', 'raw'}

    def __init__(self, original, root, reference):
        self.original, self.root, self.reference = original, root, dict(reference)

    def __getattr__(self, name):
        if name not in self.READ_NAMES:
            raise AttributeError(name)
        return getattr(self.original, name)

    def original_authority(self, root):
        o = self.original
        o.require(root == self.root, 'versioned_root_changed')
        adapter = o.module(root, NAMESPACE / 'qualification_adapter34.py', ADAPTER_SHA)
        engineering = root / o.FREEZE / 'manifest.json'
        o.raw(root, o.FREEZE / 'manifest.json', o.ENGINEERING_PIN)
        runtime = adapter._runtime(root, engineering, loader_binding_ref=self.reference)
        h, p, f, r, pins, context = runtime
        child = root / o.REPORT / 'qualification/manifest.json'
        o.raw(root, o.REPORT / 'qualification/manifest.json', o.CHILD_PIN)
        sig, event = adapter._accepted(h, r, root, child, root / o.SIGNATURE, o.ACCEPTED_EVENT)
        o.require(sig == dict(path=str(o.SIGNATURE), sha256=o.SIGNATURE_PIN), 'exact_H63_signature')
        o.require(h.decode(event)['event_id'] == o.ACCEPTED_EVENT, 'exact_H63_latest_event')
        return adapter, runtime, sig, event


def bind(root, reference):
    # No fabricated receipt and no bootstrap import happens at this boundary.
    import hashlib
    path = root / ORIGINAL_HELPER
    if (root.resolve() != root or path.resolve() != path or not path.is_file()
            or path.stat().st_size > 131072):
        raise ValueError('loader_integration:original_helper_path')
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != ORIGINAL_HELPER_SHA:
        raise ValueError('loader_integration:original_helper_pin')
    if type(reference) is not dict or set(reference) != {'path', 'sha256'}:
        raise ValueError('loader_integration:binding_reference')
    value = types.ModuleType('_versioned_original_custody')
    value.__file__ = str(path)
    exec(compile(raw, str(path), 'exec', dont_inherit=True), value.__dict__)
    return BoundHelper(value, root, reference)
