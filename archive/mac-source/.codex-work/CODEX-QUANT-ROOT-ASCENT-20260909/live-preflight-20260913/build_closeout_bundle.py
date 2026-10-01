"""Compose exact existing primary evidence plus its separate frozen appendix."""
import hashlib
import json
from context import B, save, stage_files

core = (B / 'cloud-delivery/BUILDER_EVIDENCE.txt').read_bytes()
assert hashlib.sha256(core).hexdigest() == 'a7d52ff67f642b3b209726a619f479bfaa352b59abbb5a5798b78546ac8b9439'
transport = json.loads((B / 'knowledge-final-closeout/local-freeze-transport.json').read_bytes())
manifest = transport['manifest_body']
assert manifest['independent_acceptance'] is False
refs = ['KNOWLEDGE-CLOSEOUT.md', 'knowledge-final-closeout/local-freeze-transport.json',
        'knowledge-adapter/readbacks/final-publication-result.json']
header = ('# Same-Mission Builder Delivery: final entry\n\n'
          'CODEX-QUANT-ROOT-ASCENT-20260909 / SOP-2.12\n'
          'Defect QF-DEFECT-PAIRED-LIVE-PREFLIGHT-20260913\n'
          'Primary engineering: READY_FOR_INDEPENDENT_ACCEPTANCE, not accepted.\n'
          'Knowledge appendix: separately frozen, not a replacement for the primary.\n'
          'Qualified Hermes request/claim/verdict: not proven; registry discovery only.\n'
          'Economic attempts/results added: 0. Original grant unchanged and not presumed reusable.\n'
          'Next natural report September14 06:00/06:05 BJT pending.\n'
          'Hub, Google session readback and Mac readback complete; unattended Hub Google not proven.\n\n'
          'This entry preserves the original package verbatim below and appends later facts.\n'
          'Nothing in the original frozen target or historical failures was rewritten.\n\n')
pieces = [header.encode(), b'## Post-freeze appendix and receipt identities\n\n']
for name in refs:
    raw = (B / name).read_bytes()
    pieces.extend([('\n### ' + name + '\nSHA256: ' + hashlib.sha256(raw).hexdigest() + '\n\n').encode(), raw, b'\n'])
pieces.extend([b'\n## Preserved primary delivery, exact original bytes follow\n\n', core])
raw = b''.join(pieces)
path = B / 'cloud-delivery/COMPLETE_BUILDER_DELIVERY.txt'
with path.open('xb') as out: out.write(raw)
receipt = save('cloud-delivery/complete-build.json',
               {'sha256': hashlib.sha256(raw).hexdigest(), 'bytes': len(raw),
                'primary_frozen_sha256': transport['result']['primary']['sha256'],
                'appendix_frozen_sha256': transport['result']['manifest']['sha256'],
                'formal_acceptance': False})
stage_files([path, receipt, B / 'build_closeout_bundle.py'])
print(receipt.read_text())
