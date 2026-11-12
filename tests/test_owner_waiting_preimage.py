"""R187's initial waiting receipt is captured; unknown/concurrent writes defer."""
import base64
import hashlib
import json
from pathlib import Path
import runpy
import types
import unittest

ROOT = Path(__file__).resolve().parents[1]


class WaitingPreimage(unittest.TestCase):
    def setUp(self):
        module = runpy.run_path(str(ROOT / 'deploy/owner_r187/OWNER_R187_R166_SPLIT_DRAFT.py'))
        self.g = module['read_preimages'].__globals__
        self.old = Path('/fixture/old'); self.new = Path('/fixture/new')
        for key in ('CONFIG', 'DEPLOY', 'SWITCH', 'DROP', 'WRAPPER', 'SELECTION'):
            self.g[key] = Path('/fixture') / key
        self.selection = self.g['SELECTION']; self.config = self.g['CONFIG']
        paths = {self.g[k] for k in ('CONFIG', 'DEPLOY', 'SWITCH', 'DROP', 'WRAPPER', 'SELECTION')}
        paths |= {self.old / n for n in ('input/binding.json', 'control/native_current_start_attempt.json',
                  'control/native_rotation_clock.json', 'input/config.json', 'input/manifest.json')}
        self.files = {p: str(p).encode() for p in paths if p != self.selection}
        self.meta = {'old_package_sha256': 'a' * 64, 'preimages': {
            str(p): hashlib.sha256(self.files[p]).hexdigest() if p in self.files else None for p in paths}}
        self.g['read'] = lambda p: self.files[p]
        self.g['os'] = types.SimpleNamespace(path=types.SimpleNamespace(lexists=lambda p: p in self.files))

    def put(self, **fields):
        self.files[self.selection] = json.dumps(dict(old='a' * 64, phase='WAIT_PACKAGE', **fields)).encode()

    def capture(self, *, initial=True, new=None):
        return self.g['read_preimages'](self.meta, self.old, new, before_post=initial)

    def test_initial_absent_or_known_wait_is_captured(self):
        self.assertIsNone(self.capture()[self.selection])
        for extra in ({}, {'before': base64.b64encode(self.files[self.config]).decode(),
                          'stop_intent_recovered_to_same_run': True}):
            self.put(**extra); previous = self.capture()
            self.assertEqual(previous[self.selection], self.files[self.selection])
            self.g['preimages_equal']({'previous': previous})
        self.files[self.selection] = json.dumps({'old': 'a' * 64, 'phase': 'CANDIDATE_REJECTED'}).encode()
        self.assertEqual(self.capture()[self.selection], self.files[self.selection])

    def test_unknown_or_different_recovery_is_rejected(self):
        bad = [{'old': 'a' * 64, 'phase': phase} for phase in
               ('STOP_INTENT', 'SELECTION_COMMIT_INTENT', 'SELECTED', 'UNKNOWN')]
        bad += [{'old': 'b' * 64, 'phase': 'WAIT_PACKAGE'}]
        for flag in ('stop_intent_recovered_to_same_run', 'SQL_rollback_resumed_same_run'):
            bad.append({'old': 'a' * 64, 'phase': 'WAIT_PACKAGE', flag: True})
        bad.append({'old': 'a' * 64, 'phase': 'WAIT_PACKAGE',
                    'before': base64.b64encode(b'other config').decode()})
        for value in bad:
            with self.subTest(value=value):
                self.files[self.selection] = json.dumps(value).encode()
                with self.assertRaises(RuntimeError): self.capture()

    def test_concurrent_change_is_rejected_by_original_CAS(self):
        for changed in (self.selection, self.config):
            self.setUp(); self.put(); previous = self.capture(); self.files[changed] += b'changed'
            with self.assertRaisesRegex(RuntimeError, 'PREIMAGE_CHANGED_INSPECT'):
                self.g['preimages_equal']({'previous': previous})

    def test_postprepare_remains_exact_even_if_initial_flag_passed(self):
        self.put()
        with self.assertRaisesRegex(RuntimeError, 'EXPECTED_ABSENCE_CHANGED'): self.capture(initial=False)
        for name in ('input/binding.json', 'control/owner_live_switch.json'):
            path = self.new / name; self.files[path] = str(path).encode()
            self.meta['preimages'][str(path)] = hashlib.sha256(self.files[path]).hexdigest()
        with self.assertRaisesRegex(RuntimeError, 'EXPECTED_ABSENCE_CHANGED'): self.capture(new=self.new)
        self.meta['preimages'][str(self.selection)] = hashlib.sha256(self.files[self.selection]).hexdigest()
        self.assertEqual(self.capture(initial=False, new=self.new)[self.selection], self.files[self.selection])
        self.files[self.selection] += b'changed'
        with self.assertRaisesRegex(RuntimeError, 'PREIMAGE_CHANGED_INSPECT'): self.capture(initial=False, new=self.new)


if __name__ == '__main__': unittest.main()
