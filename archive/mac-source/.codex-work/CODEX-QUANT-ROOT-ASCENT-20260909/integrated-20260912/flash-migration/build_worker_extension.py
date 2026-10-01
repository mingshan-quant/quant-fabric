"""Generate a hash-gated local candidate; no deployment, task, or provider call."""
import difflib
import hashlib
from pathlib import Path

BASE = Path(__file__).resolve().parent
SOURCE = BASE.parents[1] / 'research/claim-no-result-20260911/worker-v111'
EXPECTED = {
    'local_worker_client.py': 'c74ecba8e0fba02488c4735cb37966f4963519c766d097f71b122bb1a8b13f51',
    'deepseek_harness_canary.py': '90376094ea1fd09127d80dff3f6b2926730ad01a651afe2cf0e0997b1518f175',
}
EDITS = {
    'deepseek_harness_canary.py': [
        ('def main() -> None:',
         'def routing_only_attestation() -> dict:\n'
         '    try:\n'
         '        from dsh_routing_attestation import routing_attestation\n'
         '        return routing_attestation()\n'
         '    except Exception as exc:\n'
         '        return {"schema": "qf_dsh_static_routing_attestation_v1",\n'
         '                "status": "UNKNOWN_FAIL_CLOSED", "reason": type(exc).__name__,\n'
         '                "effective_loaded_model": "UNKNOWN_NOT_BOOTED"}\n\n\n'
         'def main() -> None:'),
        ('choices=("attestation", "headless_canary",',
         'choices=("attestation", "routing_attestation", "headless_canary",'),
        ('attestation() if args.mode == "attestation" else headless_canary()',
         'routing_only_attestation() if args.mode == "routing_attestation" else attestation() if args.mode == "attestation" else headless_canary()'),
    ],
    'local_worker_client.py': [
        ('        probe = self._deepseek_harness_probe("attestation", timeout=45)',
         '        scope = params.get("attestation_scope")\n'
         '        if scope not in (None, "routing_only_v1"):\n'
         '            return self._finalize_light_evidence(task_id, "deepseek_harness_attestation",\n'
         '                {"status_ok": False, "failure_reason": "unsupported_attestation_scope"},\n'
         '                "deepseek_harness_attestation")\n'
         '        mode = "routing_attestation" if scope == "routing_only_v1" else "attestation"\n'
         '        probe = self._deepseek_harness_probe(mode, timeout=45)'),
        ('        ok = probe.get("returncode") == 0 and bool(payload)\n        evidence = {\n            "task_type": "deepseek_harness_attestation",',
         '        ok = probe.get("returncode") == 0 and bool(payload)\n'
         '        if scope == "routing_only_v1":\n'
         '            ok = ok and payload.get("schema") == "qf_dsh_static_routing_attestation_v1" and payload.get("status") == "STATIC_FACTS_OBSERVED_NOT_EFFECTIVE_MODEL_ACCEPTANCE"\n'
         '        evidence = {\n'
         '            "attestation_scope": scope or "legacy_launcher_v1",\n'
         '            "declared_release_tag_basis": "caller_claim_not_installed_version",\n'
         '            "task_type": "deepseek_harness_attestation",'),
    ],
}


def build():
    destination = BASE / 'worker-candidate'
    destination.mkdir(exist_ok=True)
    patch = []
    for name, expected in EXPECTED.items():
        raw = (SOURCE / name).read_bytes()
        assert hashlib.sha256(raw).hexdigest() == expected
        old = raw.decode()
        new = old
        for before, after in EDITS[name]:
            assert new.count(before) == 1, name + ': unexpected source shape'
            new = new.replace(before, after, 1)
        compile(new, name, 'exec')
        (destination / name).write_text(new)
        patch.extend(difflib.unified_diff(old.splitlines(True), new.splitlines(True),
                                         fromfile='a/' + name, tofile='b/' + name))
    (destination / 'dsh_routing_attestation.py').write_bytes((BASE / 'dsh_routing_attestation.py').read_bytes())
    (BASE / 'worker-helper-extension.patch').write_text(''.join(patch))
    return destination


if __name__ == '__main__':
    print(build())
