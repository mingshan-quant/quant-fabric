"""Make a readable private archive index; canonical control stays on the Hub."""
from pathlib import Path
import hashlib,json
HERE=Path(__file__).resolve().parent
receipt=json.loads((HERE/'FROZEN/freeze_receipt.json').read_bytes())
assert receipt['manifest_sha256']=='ecb148b53eca9f655beaa9d4ad54618cd8f84ad046fe7943d40975cc994aaf24'
body=(HERE/'FROZEN/README.md').read_text()
assert hashlib.sha256(body.encode()).hexdigest()=='41925780d598831422a0e179bf920416ccf7f963a58144e10df4d0ecc2c8696b'
header='''# R3 Builder Delivery Archive Entry

Original Mission: CODEX-QUANT-ROOT-ASCENT-20260909
Status: deployed Builder operating corrections; whole Mission and formal independent acceptance remain incomplete.
This private Drive copy is a readable archive/index, not another canonical or task queue.

Hub manifest: /opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/r3/operating_delivery_manifest.json
Manifest SHA256: ecb148b53eca9f655beaa9d4ad54618cd8f84ad046fe7943d40975cc994aaf24
Delivery identity: 4afded678f8adebcd1586e79d679118cb3f2e5f1795a4656eb5c1ba02c05be0f
Frozen file count: 171
Frozen README SHA256: 41925780d598831422a0e179bf920416ccf7f963a58144e10df4d0ecc2c8696b

[Full immutable manifest mirror](https://drive.google.com/file/d/1nitsOZnZWvUeVS9bEQsGFXv_uXUFSm8B/view)
[Current machine handoff](https://drive.google.com/file/d/1XtFlLIr4elEgUe5KXTqlqqZ64qwYvBNg/view)
[Owner R3 continuation](https://drive.google.com/file/d/1znaBodrf3t3f5Ac7u5Mvbg4wWcKXhDMG/view)

The detailed body below is byte-identical to the frozen README. Subsequent registry/natural-run observations stay append-only on the Hub; their existence must be checked fresh, not inferred from this frozen archive. This upload used the current session connector; unattended Hub Drive authorization remains missing.

---

'''
out=HERE/'R3_DRIVE_ENTRY.md'
if out.exists():raise RuntimeError('ENTRY_ALREADY_EXISTS')
out.write_text(header+body)
print(json.dumps({'path':str(out),'sha256':hashlib.sha256(out.read_bytes()).hexdigest(),'bytes':out.stat().st_size}))
