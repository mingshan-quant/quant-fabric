"""Native supervisor _net_worker_artifacts without root: scope, release pins, read limits, the prepared binding
and the optional CPU binding of a reviewed live net-worker generation."""
import json
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from executor import freqtrade_native_supervisor as N
from producer.contract_v1 import ContractError

OVERLAY = tuple(N.LIVE_NET_WORKER_OVERLAY_FILES)
BOOT = 'executor/freqtrade_bootstrap.py'
PACKAGE = 'b' * 64


class NetWorker(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.release = self.root / 'release'
        (self.release / 'executor').mkdir(parents=True)
        self.files = {name: (name + ' reviewed\n').encode() for name in (*OVERLAY, BOOT)}
        for name, raw in self.files.items():
            self.write(self.release / name, raw)
        self.pins = {name: N.sha256(raw) for name, raw in self.files.items()}
        self.manifest({'files': self.pins})
        self.base = self.root / 'consumer' / PACKAGE
        (self.base / 'control').mkdir(parents=True)
        (self.base / 'input').mkdir()
        self.record = dict(run_id='live-' + 'a' * 32, package_sha256=PACKAGE, mode='LIVE', freqtrade_version_required='2026.11',
                           account_execution_role='ORIGINAL_STRATEGY',
                           daily_support_sha256={**{name: '9' * 64 for name in OVERLAY}, 'other.py': '8' * 64})
        self.binding = N._json(self.record)
        self.write(self.base / 'input/binding.json', self.binding)
        self.s = SimpleNamespace(maintenance=None, net_worker=None, consumer=SimpleNamespace(directory=self.root / 'consumer'),
                                 limits=SimpleNamespace(release_root=str(self.release), cpu_millis=1500))
        self.s._net_worker_directory = lambda record: N.NativeSupervisor._net_worker_directory(self.s, record)
        self.reads, self.physical = [], []
        p = patch.object(N, '_read', side_effect=self.fake_read)
        p.start()
        self.addCleanup(p.stop)
        p = patch.object(N, '_physical', side_effect=self.fake_physical)
        p.start()
        self.addCleanup(p.stop)
        self.generation = dict(schema='native_live_net_worker_v1', run_id=self.record['run_id'], package_sha256=PACKAGE,
                               binding_sha256=N.sha256(self.binding), bootstrap_sha256=self.pins[BOOT],
                               support_sha256={name: self.pins[name] for name in OVERLAY})

    def write(self, path, raw, mode=0o644):
        Path(path).write_bytes(raw)
        os.chmod(path, mode)

    def manifest(self, value):
        self.write(self.release / 'SOURCE_MANIFEST.json', json.dumps(value).encode())

    def fake_read(self, path, maximum=50000, **kwargs):
        raw = Path(path).read_bytes()
        self.reads.append((Path(path), maximum))
        if len(raw) > maximum:
            raise ContractError('native_read_changed_or_large')
        return raw

    def fake_physical(self, path, **kwargs):
        self.physical.append((Path(path), kwargs))
        return Path(path)

    def install(self, generation=None, raw=None):
        raw = N._json(self.generation if generation is None else generation) if raw is None else raw
        self.s.net_worker = N.sha256(raw)
        directory = self.base / 'control' / ('live-net-worker-' + self.s.net_worker)
        directory.mkdir(exist_ok=True)
        self.write(directory / 'runtime.json', raw)
        return directory / 'runtime.json'

    def artifacts(self, record=None, **kwargs):
        return N.NativeSupervisor._net_worker_artifacts(self.s, record or self.record, **kwargs)

    def refused(self, reason, record=None, **kwargs):
        with self.assertRaises(ContractError) as caught:
            self.artifacts(record, **kwargs)
        self.assertEqual(str(caught.exception), reason)


class Accepted(NetWorker):
    def test_the_reviewed_generation_returns_its_identity_and_the_release_bootstrap(self):
        identity = self.install()
        self.assertEqual(self.artifacts(), (identity, self.release / BOOT))
        self.assertEqual(self.physical, [(identity.parent, dict(directory=True))])
        limits = dict(self.reads)
        self.assertEqual(limits[identity], 4000)
        self.assertEqual(limits[self.release / BOOT], N.NATIVE_BOOTSTRAP_BYTES)
        for name in OVERLAY:
            self.assertEqual(limits[self.release / name], 200_000 if name == 'executor/account_native_ordinary.py' else 100_000)
        self.assertEqual(limits[self.release / 'SOURCE_MANIFEST.json'], 50000)
        self.assertEqual(limits[self.base / 'input/binding.json'], 50000)

    def test_read_limits_are_enforced_per_file(self):
        identity = self.install()
        for name in OVERLAY:
            limit = 200_000 if name == 'executor/account_native_ordinary.py' else 100_000
            with self.subTest(name=name):
                self.write(self.release / name, b'x' * limit)
                self.pins[name] = N.sha256(b'x' * limit)
                self.manifest({'files': self.pins})
                self.generation['support_sha256'][name] = self.pins[name]
                identity = self.install()
                self.assertEqual(self.artifacts()[0], identity)
                self.write(self.release / name, b'x' * (limit + 1))
                self.refused('native_read_changed_or_large')
                self.write(self.release / name, b'x' * limit)
        self.write(identity, identity.read_bytes() + b' ' * (4001 - len(identity.read_bytes())))
        self.refused('native_read_changed_or_large')

    def test_pins_may_be_plain_or_sized_and_files_wins_over_file_sha256(self):
        self.install()
        sized = {name: {'sha256': pin, 'bytes': len(self.files[name])} for name, pin in self.pins.items()}
        self.manifest({'files': sized})
        self.assertIsNotNone(self.artifacts())
        self.manifest({'file_sha256': self.pins})
        self.assertIsNotNone(self.artifacts())
        self.manifest({'files': self.pins, 'file_sha256': {}})
        self.assertIsNotNone(self.artifacts())

    def test_the_cpu_bound_generation_carries_the_limit(self):
        identity = self.install(dict(self.generation, schema='native_live_net_worker_v2', cpu_millis=1500))
        self.assertEqual(self.artifacts(require_cpu_binding=True), (identity, self.release / BOOT))
        self.assertEqual(self.artifacts(), (identity, self.release / BOOT))


    def test_the_prepared_run_may_list_exactly_the_support_files(self):
        record = dict(self.record, daily_support_sha256={name: '9' * 64 for name in OVERLAY})
        self.binding = N._json(record)
        self.write(self.base / 'input/binding.json', self.binding)
        identity = self.install(dict(self.generation, binding_sha256=N.sha256(self.binding)))
        self.assertEqual(self.artifacts(record), (identity, self.release / BOOT))


class Scope(NetWorker):
    def test_only_an_original_live_run_without_maintenance_and_a_full_hash(self):
        self.install()
        good = self.s.net_worker
        for change in (dict(mode='DRYRUN'), dict(freqtrade_version_required='2026.10'),
                       dict(account_execution_role='SHADOW')):
            with self.subTest(change=change):
                self.refused('native_live_net_worker_scope', dict(self.record, **change))
        for key in ('mode', 'freqtrade_version_required', 'account_execution_role'):
            with self.subTest(missing=key):
                self.refused('native_live_net_worker_scope', {k: v for k, v in self.record.items() if k != key})
        self.s.maintenance = 'd' * 64
        self.refused('native_live_net_worker_scope')
        self.s.maintenance = None
        for value in (None, good.upper(), good[:63], good + '0', 1):
            with self.subTest(net_worker=value):
                self.s.net_worker = value
                self.refused('native_live_net_worker_scope')
        self.assertEqual(self.reads, [])


class ReleasePin(NetWorker):
    def test_each_artifact_must_match_its_release_pin(self):
        self.install()
        for name in (*OVERLAY, BOOT):
            with self.subTest(name=name):
                self.manifest({'files': dict(self.pins, **{name: '0' * 64})})
                self.refused('native_live_net_worker_release_pin')
                self.manifest({'files': dict(self.pins, **{name: {'sha256': self.pins[name], 'bytes': len(self.files[name]) + 1}})})
                self.refused('native_live_net_worker_release_pin')
                self.manifest({'files': {k: v for k, v in self.pins.items() if k != name}})
                self.refused('native_live_net_worker_release_pin')
        for manifest in ({'files': list(self.pins)}, {}, {'files': self.pins and None}, {'file_sha256': self.pins, 'files': {}}):
            with self.subTest(manifest=manifest):
                self.manifest(manifest)
                self.refused('native_live_net_worker_release_pin')

    def test_every_artifact_and_the_identity_must_be_world_readable(self):
        identity = self.install()
        for path in [self.release / name for name in (*OVERLAY, BOOT)] + [identity]:
            with self.subTest(path=path.name):
                os.chmod(path, 0o640)
                self.refused('native_live_net_worker_release_pin')
                os.chmod(path, 0o644)
        self.assertIsNotNone(self.artifacts())

    def test_the_identity_bytes_must_hash_to_the_selected_generation(self):
        identity = self.install()
        self.write(identity, identity.read_bytes() + b'\n')
        self.refused('native_live_net_worker_release_pin')


class PreparedBinding(NetWorker):
    def test_every_generation_field_is_bound(self):
        for change in (dict(schema='native_live_net_worker_v3'), dict(run_id='live-' + '9' * 32), dict(package_sha256='9' * 64),
                       dict(binding_sha256='9' * 64), dict(bootstrap_sha256='9' * 64), dict(extra=1),
                       dict(support_sha256=dict(self.generation['support_sha256'], **{BOOT: self.pins[BOOT]})),
                       dict(support_sha256={k: v for k, v in self.generation['support_sha256'].items() if k != OVERLAY[0]}),
                       dict(support_sha256=dict(self.generation['support_sha256'], **{OVERLAY[0]: '9' * 64})),
                       dict(cpu_millis=1500)):
            with self.subTest(change=change):
                self.install(dict(self.generation, **change))
                self.refused('native_live_net_worker_prepared_binding')
        self.install(raw=b'[]')
        self.refused('native_live_net_worker_prepared_binding')

    def test_the_binding_file_must_be_the_original_bytes(self):
        self.install()
        self.write(self.base / 'input/binding.json', self.binding + b'\n')
        self.refused('native_live_net_worker_prepared_binding')

    def test_the_prepared_run_must_list_every_support_file(self):
        self.install()
        support = dict(self.record['daily_support_sha256'])
        del support[OVERLAY[-1]]
        self.refused('native_live_net_worker_prepared_binding', dict(self.record, daily_support_sha256=support))
        self.refused('native_live_net_worker_prepared_binding',
                     {k: v for k, v in self.record.items() if k != 'daily_support_sha256'})


class CpuBinding(NetWorker):
    def test_require_cpu_binding_refuses_the_first_schema(self):
        self.install()
        self.refused('native_live_net_worker_cpu_binding', require_cpu_binding=True)
        self.install(dict(self.generation, cpu_millis=1500))
        self.refused('native_live_net_worker_cpu_binding', require_cpu_binding=True)

    def test_the_cpu_limit_must_be_an_int_equal_to_the_supervisor_limit(self):
        v2 = dict(self.generation, schema='native_live_net_worker_v2')
        for value in ('1500', 1500.0, True, None):
            with self.subTest(cpu_millis=value):
                self.install(dict(v2, cpu_millis=value))
                self.refused('native_live_net_worker_cpu_binding')
        self.install(v2)
        self.refused('native_live_net_worker_cpu_binding')
        self.install(dict(v2, cpu_millis=1000))
        self.refused('native_live_net_worker_prepared_binding', require_cpu_binding=True)


if __name__ == '__main__':
    unittest.main()
