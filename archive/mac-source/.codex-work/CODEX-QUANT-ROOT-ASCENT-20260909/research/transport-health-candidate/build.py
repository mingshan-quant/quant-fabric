"""Print an apply_patch delivery; never write files or touch a live service."""
import ast
from datetime import datetime, timezone
import difflib
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
BASE = HERE.parent / 'task-execution-pin-guard/candidate_main.py'
BASE_SHA = '269d37a5c7ea8e32a9f486b01cdea817ee494e7698c20c867540e1d10abd5b92'


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def compose():
    raw = BASE.read_bytes()
    assert sha(raw) == BASE_SHA, 'preimage_hash_mismatch'
    source = raw.decode()
    helper = (HERE / 'health.py').read_text()
    edits = [
        ('class HeartbeatRequest(BaseModel):\n', helper + '\n\nclass HeartbeatRequest(BaseModel):\n'),
        ('    lease_token: str = Field(default="")\n    worker_generation: str = Field(default="")\n    last_seen: str = Field(default="")\n',
         '    lease_token: str = Field(default="")\n    worker_generation: str = Field(default="")\n    last_seen: str = Field(default="")\n'
         '    hub_http_health: Optional[object] = Field(default=None, exclude=True, repr=False)\n'),
        ('    "worker_generation",\n})\n\n\ndef same_canonical_runtime',
         '    "worker_generation",\n    "worker_reported_http_health",\n})\n\n\ndef same_canonical_runtime'),
        ('            "status",\n        )\n    } | {"authority_reason": reason}',
         '            "status",\n            "worker_reported_http_health",\n        )\n    } | {"authority_reason": reason}'),
        ('    authoritative, authority_reason = heartbeat_identity_authority(record)\n    record["canonical_authoritative"] = authoritative',
         '    record["worker_reported_http_health"] = sanitize_worker_reported_http_health(body.hub_http_health)\n'
         '    authoritative, authority_reason = heartbeat_identity_authority(record)\n    record["canonical_authoritative"] = authoritative'),
    ]
    for before, after in edits:
        assert source.count(before) == 1, 'ambiguous_patch_anchor'
        source = source.replace(before, after, 1)
    ast.parse(source)
    return raw.decode(), source


if __name__ == '__main__':
    before, after = compose()
    patch = ''.join(difflib.unified_diff(before.splitlines(True), after.splitlines(True),
        fromfile='a/main.py', tofile='b/main.py', n=3))
    receipt = {'built_at': datetime.now(timezone.utc).isoformat(), 'status': 'LOCAL_CANDIDATE_ONLY',
        'preimage_path': str(BASE), 'preimage_sha256': BASE_SHA,
        'candidate_sha256': sha(after.encode()), 'patch_sha256': sha(patch.encode()),
        'helper_sha256': sha((HERE / 'health.py').read_bytes()), 'live_calls': 0,
        'production_target_for_Main_only': '/opt/quant-fabric/06_services/cloud-hub-api/main.py'}
    print('*** Begin Patch')
    for name, data in (('candidate_main.py', after), ('main.patch', patch),
                       ('BUILD.json', json.dumps(receipt, indent=2) + '\n')):
        print('*** Add File: ' + str(HERE / name))
        print('\n'.join('+' + line for line in data.splitlines()))
    print('*** End Patch')
