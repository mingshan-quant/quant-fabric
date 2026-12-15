"""Freqtrade supervisor Docker actuator: the fixed Docker binary, the bounded command runner, the single-container
inspect read and the inspect controls checked before a container is resumed.  Docker itself is a stand-in: the
command runner is replaced, so no container, image, network, account, order or credential is touched."""
import copy
from pathlib import Path
import subprocess
from types import SimpleNamespace
from unittest import mock
import unittest

from executor import freqtrade_consumer as consumer_mod
from executor import freqtrade_supervisor as sup
from producer.contract_v1 import ContractError, sha256

ENV = {'PATH': '/usr/bin:/bin', 'HOME': '/nonexistent', 'LANG': 'C.UTF-8'}
VENV = '/opt/quant-fabric/06_services/freqtrade/venv'
BASE = Path('/SYNTHETIC-NO-ACCESS')
CONTROLS = '^container_controls_mismatch$'
MOUNTS = '^container_mounts_mismatch$'


def limits():
    return consumer_mod.Limits(image='debian@sha256:' + '2' * 64, memory_bytes=600_000_000, cpu_millis=700, pids=64,
                               state_bytes=64_000_000, local_preflight_sha256='3' * 64, python_entry=VENV + '/bin/python',
                               readonly_runtime_mounts=((VENV, VENV), ('/opt/qf-lib', '/lib-ro')))


def result(code=0, out=b'', err=b''):
    return subprocess.CompletedProcess(args=[], returncode=code, stdout=out, stderr=err)


class Runner:
    def __init__(self, *answers):
        self.answers, self.calls = list(answers), []

    def __call__(self, argv, **kwargs):
        self.calls.append((argv, kwargs))
        return self.answers.pop(0)


class Binary(unittest.TestCase):
    def test_only_the_fixed_docker_binary_is_accepted(self):
        supervisor = sup.DockerSupervisor(SimpleNamespace(directory=BASE), limits())
        self.assertEqual(supervisor.docker, '/usr/bin/docker')
        self.assertEqual(sup.DockerSupervisor(None, None, docker='/usr/bin/docker').docker, '/usr/bin/docker')
        for docker in ('/usr/local/bin/docker', 'docker', '/usr/bin/docker ', '/usr/bin/../bin/docker', Path('/usr/bin/docker')):
            with self.subTest(docker=docker):
                with self.assertRaisesRegex(ContractError, '^fixed_docker_binary$'):
                    sup.DockerSupervisor(None, None, docker=docker)


class Command(unittest.TestCase):
    def setUp(self):
        self.supervisor = sup.DockerSupervisor(SimpleNamespace(directory=BASE), limits())

    def call(self, *answers, args=('ps',)):
        runner = Runner(*answers)
        with mock.patch.object(sup.subprocess, 'run', runner):
            value = self.supervisor._docker(list(args))
        return value, runner.calls

    def test_the_command_runs_once_with_a_fixed_bounded_environment(self):
        answer = result(3, b'out', b'err')
        value, calls = self.call(answer, args=('inspect', '--type', 'container', 'qf-one'))
        self.assertIs(value, answer)
        self.assertEqual(calls, [(['/usr/bin/docker', 'inspect', '--type', 'container', 'qf-one'],
                                  {'check': False, 'capture_output': True, 'timeout': 30, 'env': ENV})])

    def test_a_failed_command_is_returned_not_raised(self):
        value, _ = self.call(result(125, b'', b'Error: daemon'))
        self.assertEqual(value.returncode, 125)

    def test_output_is_bounded_at_one_million_and_errors_at_fifty_thousand_bytes(self):
        for out, err in ((b'x' * 1_000_000, b''), (b'', b'e' * 50_000), (b'x' * 1_000_000, b'e' * 50_000)):
            with self.subTest(out=len(out), err=len(err)):
                self.assertEqual(len(self.call(result(0, out, err))[0].stdout), len(out))
        for out, err in ((b'x' * 1_000_001, b''), (b'', b'e' * 50_001), (b'x' * 1_000_001, b'e' * 50_001)):
            with self.subTest(out=len(out), err=len(err)):
                with self.assertRaisesRegex(ContractError, '^docker_response_limit$'):
                    self.call(result(0, out, err))

    def test_a_failed_command_is_bounded_too(self):
        with self.assertRaisesRegex(ContractError, '^docker_response_limit$'):
            self.call(result(1, b'', b'e' * 50_001))


class Inspect(unittest.TestCase):
    def setUp(self):
        self.supervisor = sup.DockerSupervisor(SimpleNamespace(directory=BASE), limits())

    def inspect(self, answer, name='qf-one'):
        runner = Runner(answer)
        with mock.patch.object(sup.subprocess, 'run', runner):
            value = self.supervisor._inspect(name)
        self.assertEqual([call[0] for call in runner.calls], [['/usr/bin/docker', 'inspect', '--type', 'container', name]])
        return value

    def test_a_single_row_is_returned(self):
        self.assertEqual(self.inspect(result(0, b'[{"Id": "SYNTHETIC", "State": {"Running": false}}]', b'warning'),
                                      name='qf-two'),
                         {'Id': 'SYNTHETIC', 'State': {'Running': False}})

    def test_a_missing_container_is_none_only_when_docker_says_no_such(self):
        self.assertIsNone(self.inspect(result(1, b'[]', b'Error: No such container: qf-one')))
        self.assertIsNone(self.inspect(result(1, b'', b'Error response: No such object')))
        for answer in (result(1, b'', b'permission denied'), result(1, b'No such container', b''),
                       result(1, b'', b'no such container'), result(2, b'[{"Id": "x"}]', b'')):
            with self.subTest(answer=answer):
                with self.assertRaisesRegex(ContractError, '^docker_inspect_failed$'):
                    self.inspect(answer)

    def test_a_successful_read_with_no_such_text_is_still_parsed(self):
        self.assertEqual(self.inspect(result(0, b'[{"Id": "x"}]', b'No such')), {'Id': 'x'})

    def test_anything_but_one_row_is_refused(self):
        for raw in (b'[]', b'[{"Id": "a"}, {"Id": "b"}]', b'{"Id": "a"}', b'"x"', b'null'):
            with self.subTest(raw=raw):
                with self.assertRaisesRegex(ContractError, '^docker_inspect_shape$'):
                    self.inspect(result(0, raw))

    def test_an_oversized_inspect_is_refused_before_parsing(self):
        with self.assertRaisesRegex(ContractError, '^docker_response_limit$'):
            self.inspect(result(0, b' ' * 1_000_001))


class Controls(unittest.TestCase):
    def setUp(self):
        self.limits = limits()
        self.supervisor = sup.DockerSupervisor(SimpleNamespace(directory=BASE), self.limits)
        self.record = {'package_sha256': '1' * 64, 'run_id': 'one'}
        self.plan = {'plan_sha256': '4' * 64}
        run = BASE / ('1' * 64)
        self.row = {
            'Id': 'SYNTHETIC_CONTAINER', 'State': {'Running': True},
            'Config': {'Image': self.limits.image, 'User': '65532:65532', 'Entrypoint': [self.limits.python_entry],
                       'Cmd': ['-B', '/input/qf_runtime_bootstrap.py'],
                       'Labels': {'qf.package': '1' * 64, 'qf.run': 'one'}, 'Env': ['PATH=/usr/bin:/bin', 'HOME=/state/home']},
            'HostConfig': {'Privileged': False, 'ReadonlyRootfs': True, 'CapDrop': ['ALL'], 'CapAdd': [],
                           'SecurityOpt': ['no-new-privileges:true'], 'NetworkMode': consumer_mod.NETWORK, 'PidMode': '',
                           'Memory': 600_000_000, 'MemorySwap': 600_000_000, 'PidsLimit': 64, 'NanoCpus': 700_000_000},
            'Mounts': [{'Type': 'bind', 'Source': str(run / 'input'), 'Destination': '/input', 'RW': False},
                       {'Type': 'bind', 'Source': str(run / 'state'), 'Destination': '/state', 'RW': True},
                       {'Type': 'bind', 'Source': str(run / 'control'), 'Destination': '/control', 'RW': False},
                       {'Type': 'bind', 'Source': VENV, 'Destination': VENV, 'RW': False},
                       {'Type': 'bind', 'Source': '/opt/qf-lib', 'Destination': '/lib-ro', 'RW': False}]}

    def verify(self, row):
        return self.supervisor._verify_container(row, self.record, self.plan)

    def changed(self, section, key, value):
        row = copy.deepcopy(self.row)
        if value is DELETE:
            del row[section][key]
        else:
            row[section][key] = value
        return row

    def refused(self, row, reason):
        with self.assertRaisesRegex(ContractError, reason):
            self.verify(row)

    def test_the_expected_controls_return_the_bound_summary(self):
        before = copy.deepcopy(self.row)
        value = self.verify(self.row)
        self.assertEqual(value, {'container_id': 'SYNTHETIC_CONTAINER', 'running': True,
                                 'inspect_sha256': sha256(consumer_mod._json(before)),
                                 'os_isolation': 'DOCKER_INSPECT_CONTROLS_VERIFIED',
                                 'network_and_quota': 'REQUIRE_INDEPENDENT_PREFLIGHT', 'package_sha256': '1' * 64,
                                 'run_id': 'one', 'plan_sha256': '4' * 64})
        self.assertEqual(self.row, before)

    def test_running_is_reported_as_a_boolean(self):
        for running, expected in ((False, False), (0, False), (1, True), ('yes', True)):
            with self.subTest(running=running):
                row = copy.deepcopy(self.row)
                row['State']['Running'] = running
                self.assertIs(self.verify(row)['running'], expected)

    def test_the_inspect_digest_covers_the_whole_row(self):
        row = copy.deepcopy(self.row)
        row['Name'] = '/qf-one'
        self.assertNotEqual(self.verify(row)['inspect_sha256'], self.verify(self.row)['inspect_sha256'])

    def test_each_configuration_control(self):
        for key, value in (('Image', 'debian@sha256:' + '9' * 64), ('Image', 'debian:latest'), ('User', '0:0'),
                           ('User', '65532'), ('User', DELETE), ('Entrypoint', ['/bin/sh']),
                           ('Entrypoint', self.limits.python_entry), ('Entrypoint', DELETE),
                           ('Cmd', ['-B', '/input/other.py']), ('Cmd', ['/input/qf_runtime_bootstrap.py']), ('Cmd', DELETE)):
            with self.subTest(key=key, value=value):
                self.refused(self.changed('Config', key, value), CONTROLS)

    def test_both_labels_must_name_the_record(self):
        for labels in ({'qf.package': '9' * 64, 'qf.run': 'one'}, {'qf.package': '1' * 64, 'qf.run': 'two'},
                       {'qf.run': 'one'}, {'qf.package': '1' * 64}, {}):
            with self.subTest(labels=labels):
                self.refused(self.changed('Config', 'Labels', labels), CONTROLS)
        self.refused(self.changed('Config', 'Labels', DELETE), CONTROLS)
        extra = self.changed('Config', 'Labels', {'qf.package': '1' * 64, 'qf.run': 'one', 'other': 'x'})
        self.assertEqual(self.verify(extra)['run_id'], 'one')

    def test_each_host_control(self):
        cases = (('Privileged', True), ('Privileged', 1), ('ReadonlyRootfs', False), ('ReadonlyRootfs', DELETE),
                 ('CapDrop', ['NET_RAW']), ('CapDrop', []), ('CapDrop', DELETE), ('CapAdd', ['NET_ADMIN']),
                 ('Devices', [{'PathOnHost': '/dev/fuse'}]), ('DeviceRequests', [{'Driver': 'gpu'}]),
                 ('SecurityOpt', ['seccomp=unconfined']), ('SecurityOpt', ['no-new-privileges:false']),
                 ('SecurityOpt', ['no-new-privileges']), ('SecurityOpt', []), ('SecurityOpt', DELETE),
                 ('NetworkMode', 'host'), ('NetworkMode', 'bridge'), ('NetworkMode', DELETE), ('PidMode', 'host'),
                 ('PidMode', DELETE), ('Memory', 600_000_001), ('Memory', 0), ('MemorySwap', 1_200_000_000),
                 ('MemorySwap', -1), ('PidsLimit', 65), ('PidsLimit', DELETE), ('NanoCpus', 700_000_001),
                 ('NanoCpus', 700), ('NanoCpus', DELETE))
        for key, value in cases:
            with self.subTest(key=key, value=value):
                self.refused(self.changed('HostConfig', key, value), CONTROLS)

    def test_absent_or_empty_extras_and_wider_drops_are_accepted(self):
        for key, value in (('CapAdd', None), ('CapAdd', DELETE), ('Devices', []), ('Devices', None),
                           ('DeviceRequests', None), ('Privileged', DELETE), ('CapDrop', ['NET_RAW', 'ALL']),
                           ('SecurityOpt', ['seccomp=default', 'no-new-privileges:true'])):
            with self.subTest(key=key, value=value):
                self.assertTrue(self.verify(self.changed('HostConfig', key, value))['running'])

    def test_controls_are_checked_before_mounts(self):
        row = self.changed('HostConfig', 'Privileged', True)
        row['Mounts'] = []
        self.refused(row, CONTROLS)

    def test_the_three_package_mounts_and_the_runtime_mounts_are_exact(self):
        def mounts(change):
            row = copy.deepcopy(self.row)
            change(row['Mounts'])
            return row
        run = str(BASE / ('1' * 64))
        cases = {
            'input writable': lambda m: m[0].update(RW=True),
            'state read only': lambda m: m[1].update(RW=False),
            'control writable': lambda m: m[2].update(RW=True),
            'runtime writable': lambda m: m[3].update(RW=True),
            'input elsewhere': lambda m: m[0].update(Source=run + '/state'),
            'state of another package': lambda m: m[1].update(Source=str(BASE / ('9' * 64) / 'state')),
            'control missing': lambda m: m.pop(2),
            'runtime missing': lambda m: m.pop(4),
            'runtime source swapped': lambda m: m[4].update(Source='/opt/other'),
            'extra bind': lambda m: m.append({'Type': 'bind', 'Source': '/srv', 'Destination': '/srv', 'RW': False}),
            'extra volume': lambda m: m.append({'Type': 'volume', 'Source': 'v', 'Destination': '/data', 'RW': True}),
            'tmpfs elsewhere': lambda m: m.append({'Type': 'tmpfs', 'Source': '', 'Destination': '/state2', 'RW': True}),
            'input as volume': lambda m: m[0].update(Type='volume'),
        }
        for name, change in cases.items():
            with self.subTest(name):
                self.refused(mounts(change), MOUNTS)

    def test_rw_is_compared_as_a_boolean_and_tmp_may_be_tmpfs(self):
        row = copy.deepcopy(self.row)
        row['Mounts'][0]['RW'] = 0
        row['Mounts'][1]['RW'] = 1
        row['Mounts'].append({'Type': 'tmpfs', 'Source': '', 'Destination': '/tmp', 'RW': True})
        self.assertTrue(self.verify(row)['running'])

    def test_only_the_listed_environment_names_are_allowed(self):
        allowed = ['PATH=/x', 'HOME=/h', 'LANG=C', 'LC_ALL=C', 'LC_CTYPE=C', 'TZ=UTC', 'PYTHON_VERSION=3',
                   'PYTHONUNBUFFERED=1', 'PYTHONDONTWRITEBYTECODE=1', 'GPG_KEY=k', 'PYTHON_PIP_VERSION=1',
                   'PYTHON_SETUPTOOLS_VERSION=1', 'PYTHON_GET_PIP_URL=u', 'PYTHON_GET_PIP_SHA256=s', 'PATH']
        for env in (allowed, [], DELETE):
            with self.subTest(env=env if env is DELETE else len(env)):
                self.assertTrue(self.verify(self.changed('Config', 'Env', env))['running'])
        for extra in ('SECRET_TOKEN=FAKE_ONLY', 'FAKE_ONLY', 'path=/x', 'PYTHONPATH=/x', 'LD_PRELOAD=/x', '=x'):
            with self.subTest(extra=extra):
                self.refused(self.changed('Config', 'Env', ['PATH=/usr/bin', extra]), MOUNTS)
        self.refused(self.changed('Config', 'Env', allowed + ['SECRET_TOKEN=FAKE_ONLY']), MOUNTS)


DELETE = object()


if __name__ == '__main__':
    unittest.main()
