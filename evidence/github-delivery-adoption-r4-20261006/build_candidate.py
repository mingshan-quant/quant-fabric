"""Small offline journal-order delta from frozen r3; never touches installed state."""
from pathlib import Path
import hashlib
import difflib
import os

HERE = Path(__file__).resolve().parent
R3 = Path(os.environ.get('QF_ADOPTION_R3', '/workspace/github-delivery-adoption-r3-20261006'))
before = (R3/'candidate/installer.py').read_bytes()
assert hashlib.sha256(before).hexdigest() == 'ece10ef2dfc205e5d55a0dbb7998ae53d3f5506702468d94147789b4184fd9d2'
text = before.decode()


def change(old, new):
    global text
    assert text.count(old) == 1, old
    text = text.replace(old, new)


change("in ('PREPARED', 'UNKNOWN'):", "in ('PREPARED', 'ROLLBACK_PREPARED', 'UNKNOWN'):")
change('            for path, raw in reversed(list(new_bytes.items())):',
       "            # Even if COMMITTED rename happened but its durability ACK failed,\n"
       "            # NEVER touch targets until rollback intent has a successful ACK.\n"
       "            journal['rollback_from'] = journal['status']\n"
       "            journal['status'] = 'ROLLBACK_PREPARED'\n"
       "            atomic(journal_path, (json.dumps(journal, sort_keys=True, indent=2)+'\\n').encode())\n"
       '            for path, raw in reversed(list(new_bytes.items())):')
change("        if journal['status'] != 'PREPARED':\n            return {'status': 'NO_PENDING_INSTALL_RECOVERY'}",
       "        status = journal['status']\n"
       "        if status not in ('PREPARED', 'ROLLBACK_PREPARED', 'COMMITTED', 'ROLLED_BACK', 'RECOVERED_ROLLBACK'):\n"
       "            raise ValueError('INSTALL_RECOVERY_STATE_INVALID')\n"
       "        if status == 'ROLLBACK_PREPARED' and journal.get('rollback_from') not in ('PREPARED', 'COMMITTED'):\n"
       "            raise ValueError('ROLLBACK_TRANSITION_INVALID')")
change("            if current not in (row['new_sha256'], row['preimage_sha256']):\n                raise ValueError('RECOVERY_CAS_MISMATCH')",
       "            if current not in (row['new_sha256'], row['preimage_sha256']):\n"
       "                raise ValueError('RECOVERY_CAS_MISMATCH')\n"
       "            if status == 'COMMITTED' and current != row['new_sha256']:\n"
       "                raise ValueError('COMMITTED_TARGET_MISMATCH_HELD')\n"
       "            if status in ('ROLLED_BACK', 'RECOVERED_ROLLBACK') and current != row['preimage_sha256']:\n"
       "                raise ValueError('ROLLED_BACK_TARGET_MISMATCH_HELD')\n"
       "            if path.exists() and stat.S_IMODE(path.stat().st_mode) != (row['preimage_mode'] if row['preimage_mode'] is not None else 0o600):\n"
       "                raise ValueError('RECOVERY_TARGET_MODE_MISMATCH')")
change('        for path, original, mode, metadata in reversed(prepared):',
       "        if status in ('COMMITTED', 'ROLLED_BACK', 'RECOVERED_ROLLBACK'):\n"
       "            # NO_PENDING is a verified complete combination, never blind status trust.\n"
       "            return {'status': 'NO_PENDING_INSTALL_RECOVERY', 'verified_state': status}\n"
       "        journal.setdefault('rollback_from', status)\n"
       "        journal['status'] = 'ROLLBACK_PREPARED'\n"
       "        # Re-ACK the intent before any recovery write, including an earlier unknown ACK.\n"
       "        atomic(journal_path, (json.dumps(journal, sort_keys=True, indent=2)+'\\n').encode())\n"
       '        for path, original, mode, metadata in reversed(prepared):')
compile(text, 'candidate/installer.py', 'exec')
sha = hashlib.sha256(text.encode()).hexdigest()
(HERE/'candidate').mkdir(exist_ok=True)
(HERE/'candidate/installer.py').write_text(text)
wrapper = (R3/'candidate/adopt_r2.py').read_bytes()
assert hashlib.sha256(wrapper).hexdigest() == 'ccbdd124a325ff509330bdfed1a3019d18f590c91bd6468c32bcb8bd6b578638'
updated = wrapper.decode().replace("INSTALLER_SHA = 'ece10ef2dfc205e5d55a0dbb7998ae53d3f5506702468d94147789b4184fd9d2'", "INSTALLER_SHA = '"+sha+"'")
assert updated != wrapper.decode()
(HERE/'candidate/adopt_r2.py').write_text(updated)
(HERE/'installer_delta_from_r3.patch').write_text(''.join(difflib.unified_diff(before.decode().splitlines(True),text.splitlines(True),fromfile='fixed-r3/installer.py',tofile='candidate/installer.py')))
print(len(text.encode()), sha)
