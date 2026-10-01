"""Execute only extracted read-only custody block, not consumer main/registrar."""
import ast
import io
import json
from pathlib import Path
import types
import unittest

import review_tests as base

OUT = Path(__file__).resolve().parent
SOURCE = OUT.parent / 'consume_verdict.py'


def custody_block():
    tree = ast.parse(SOURCE.read_bytes(), filename=str(SOURCE))
    main = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'main')
    start = next(i for i, n in enumerate(main.body) if isinstance(n, ast.Assign)
                 and any(isinstance(t, ast.Name) and t.id == 'state' for t in n.targets))
    end = next(i for i, n in enumerate(main.body) if isinstance(n, ast.Assign)
               and isinstance(n.value, ast.Call) and isinstance(n.value.func, ast.Attribute)
               and n.value.func.attr == '_accepted')
    block = main.body[start:end]
    assert not any(isinstance(n, ast.Name) and n.id in {'adapter', 'subprocess', 'load'}
                   for statement in block for n in ast.walk(statement))
    fn = ast.FunctionDef(name='read_only_custody',
        args=ast.arguments(posonlyargs=[], args=[ast.arg(arg=k) for k in
             ('ROOT', 'HERE', 'PIN', 'h', 'guard', 'runner', 'relay')],
             kwonlyargs=[], kw_defaults=[], defaults=[]),
        body=block + [ast.Return(value=ast.Name(id='proof', ctx=ast.Load()))], decorator_list=[])
    unit = ast.fix_missing_locations(ast.Module(body=[fn], type_ignores=[]))
    env = {'require': base.module('guard').require}
    exec(compile(unit, str(SOURCE) + ':read_only_custody', 'exec'), env)
    return env['read_only_custody']


class RecheckTests(unittest.TestCase):
    def setUp(self):
        fixture = base.ScopedTests()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        self.root, self.here, self.g, self.r = fixture.root, fixture.s.HERE, fixture.g, fixture.r
        self.n = base.module('runner')
        self.n.R = self.r
        self.h = types.SimpleNamespace(read=self.g.raw, decode=self.g.decode, checked_ref=self.g.checked)
        self.pin = '8393ccf3eb537e4ded14371088e164dcf89bf6d1726278ca7fdadc0438898eaf'
        self.state = fixture.s.CONTROL
        (self.state / 'native-attempts/acceptor').mkdir(parents=True)
        self.native = self.here / 'native'
        self.native.mkdir()
        self.request = fixture.request
        self.g.freeze(self.native / 'request.txt', self.request)
        resource = dict(request=self.g.reference(self.root, self.here / 'request.txt'),
                        limits=dict(global_total=56, additional_calls=1))
        self.resource_path = self.state / 'resource-v2.json'
        self.g.freeze(self.resource_path, resource)
        self.intent_path = self.state / 'native-attempts/acceptor/launch-intent.json'
        self.g.freeze(self.intent_path, dict(unit='qf-native-successor11-remaining-facts-r3-qual',
            authorization_ref='manifest-sha256:' + self.pin, status='ATTEMPT_MAY_HAVE_STARTED_NO_PAID_RETRY',
            resource_revision=self.g.reference(self.root, self.resource_path)))
        template = self.g.decode(self.g.checked(self.root, self.g.NATIVE_TEMPLATE))['args']
        template[template.index('/usr/bin/env'):template.index('/usr/bin/env')] = ['--property=MemoryMax=768M']
        self.g.NATIVE_TEMPLATE = dict(self.g.NATIVE_TEMPLATE)
        template_file = self.root / '04_reports/recheck-template.json'
        self.g.freeze(template_file, {'args': template})
        self.g.NATIVE_TEMPLATE = self.g.reference(self.root, template_file)
        template = template.copy()
        for flag, value in (('--max-turns','40'), ('--run-budget','450'), ('--timeout','480')):
            template[template.index(flag) + 1] = value
        self.args, _ = self.n.inline_arguments(self.root, self.native, template, self.request.decode(),
            'manifest-sha256:' + self.pin, 'successor11-remaining-facts-r3-qual', 40)
        self.invocation = dict(args=self.args, template=self.g.NATIVE_TEMPLATE,
                               request_sha256=self.r.sha(self.request), automatic_from_settlement=False)
        self.g.freeze(self.native / 'invocation.json', self.invocation)
        self.g.freeze(self.state / 'native-attempts/acceptor/invocation.json', self.invocation)
        self.binding = {k: self.args[self.args.index('--' + k.replace('_','-')) + 1]
                        for k in ('task_id','source_id','run_id','attempt_id','authorization_ref')}
        self.binding['run_key'] = self.n.capture_argv_sha({k: self.binding[k] for k in ('task_id','source_id','run_id')})
        self.capture = self.native / 'capture' / self.binding['run_key'] / self.r.sha(self.binding['attempt_id'].encode())
        self.capture.mkdir(parents=True)
        self.check = custody_block()
        self.make_capture(0)

    def write_json(self, path, value):
        path.write_bytes(self.g.encoded(value))

    def entry(self, name, data):
        (self.capture / name).write_bytes(data)
        return dict(file=name, sha256=self.r.sha(data), bytes=len(data))

    def make_capture(self, code):
        execution = dict(native_exit_code=code, reason='exited', origin='observed_process',
                         raw_complete=True, error=None, wrapper_signal=None)
        result = dict(type='result', exit_code=code, session_id='synthetic-residual-session',
                      text='synthetic final with verifier footer; not stripped JSON')
        stdout = self.g.encoded(result)
        result_entry = self.entry('result.raw', stdout)
        result_entry['stdout_byte_range'] = [0, len(stdout)]
        stdout_entry = self.entry('stdout.raw', stdout)
        stdout_entry['issues'] = []
        stderr_entry = self.entry('stderr.raw', b'')
        stderr_entry['issues'] = []
        command = self.n.inline_command(self.args, self.request.decode())
        manifest = dict(schema='native-run/v1', mode='run', binding=self.binding,
                        input=dict(bytes=0, sha256=self.r.sha(b''), argv_sha256=self.n.capture_argv_sha(command)),
                        expected_session_id=None)
        manifest_entry = self.entry('manifest.json', self.g.encoded(manifest))
        summary = dict(schema='native-run/v1', binding=self.binding, session_id=result['session_id'],
                       result_available=True, issues=[])
        summary_entry = self.entry('summary.json', self.g.encoded(summary))
        self.entry('execution.json', self.g.encoded(execution))
        self.receipt_path = self.capture / 'receipt.json'
        receipt = dict(schema='native-run/v1', authority='capture_only_not_acceptance', binding=self.binding,
                       execution=execution, manifest_sha256=manifest_entry['sha256'],
                       raw=dict(stdout=stdout_entry, stderr=stderr_entry), summary=summary_entry,
                       session_id=result['session_id'], result_available=True, result_slice=result_entry)
        self.write_json(self.receipt_path, receipt)
        _, _, proof = self.n.inline_capture(self.root, self.native, self.invocation)
        self.write_json(self.native / 'capture-proof.json', proof)

    def run_check(self):
        return self.check(self.root, self.here, self.pin, self.h, self.g, self.n, self.r)

    def test_actual_exited_sdk0_full_capture_passes_without_stripping_final(self):
        proof = self.run_check()
        self.assertTrue(proof['native_success'])
        self.assertEqual(len(proof['files']), 7)

    def test_actual_exited_sdk1_full_capture_passes(self):
        self.make_capture(1)
        self.assertFalse(self.run_check()['native_success'])

    def test_actual_exited_sdk2_refuses(self):
        self.make_capture(2)
        with self.assertRaisesRegex(ValueError, 'actual_terminal_only_never_timeout'):
            self.run_check()

    def test_old_timeout_with_new_sdk0_projection_refuses(self):
        receipt = self.g.decode(self.g.raw(self.receipt_path))
        receipt['execution'].update(reason='timeout', native_exit_code=124, raw_complete=False)
        self.write_json(self.receipt_path, receipt)
        self.write_json(self.capture / 'execution.json', receipt['execution'])
        proof = self.g.decode(self.g.raw(self.native / 'capture-proof.json'))
        proof['files']['receipt'] = self.g.reference(self.root, self.receipt_path)
        proof['files']['execution'] = self.g.reference(self.root, self.capture / 'execution.json')
        self.write_json(self.native / 'capture-proof.json', proof)
        with self.assertRaisesRegex(ValueError, 'inline_observed_complete_execution'):
            self.run_check()

    def test_other_run_receipt_refuses(self):
        receipt = self.g.decode(self.g.raw(self.receipt_path))
        receipt['binding'] = dict(receipt['binding'], run_id='OLD55')
        self.write_json(self.receipt_path, receipt)
        with self.assertRaisesRegex(ValueError, 'inline_receipt_provenance'):
            self.run_check()

    def test_receipt_only_projection_refuses(self):
        proof = self.g.decode(self.g.raw(self.native / 'capture-proof.json'))
        proof['files'] = {'receipt': proof['files']['receipt']}
        self.write_json(self.native / 'capture-proof.json', proof)
        with self.assertRaisesRegex(ValueError, 'capture_proof_recomputed_not_trusted_projection'):
            self.run_check()

    def test_false_session_argv_query_projection_refuses(self):
        proof = self.g.decode(self.g.raw(self.native / 'capture-proof.json'))
        proof.update(session_id='fake', argv_sha256='0' * 64, query_sha256='0' * 64)
        self.write_json(self.native / 'capture-proof.json', proof)
        with self.assertRaisesRegex(ValueError, 'capture_proof_recomputed_not_trusted_projection'):
            self.run_check()

    def test_provider_model_and_memory_permissions_drift_refuses(self):
        original = self.g.raw(self.native / 'invocation.json')
        for flag in ('--provider', '--model', '--property=MemoryMax=768M', '--property=ProtectSystem=strict'):
            with self.subTest(flag=flag):
                invocation = self.g.decode(original)
                i = invocation['args'].index(flag)
                if flag.startswith('--property='):
                    invocation['args'][i] += '-ALTERED'
                else:
                    invocation['args'][i + 1] = 'ALTERED'
                self.write_json(self.native / 'invocation.json', invocation)
                with self.assertRaisesRegex(ValueError, 'complete_original_native_argv'):
                    self.run_check()
        (self.native / 'invocation.json').write_bytes(original)

    def test_wrong_debit_unit_or_revision_path_refuses(self):
        original = self.g.raw(self.intent_path)
        for field in ('unit', 'revision'):
            with self.subTest(field=field):
                value = self.g.decode(original)
                if field == 'unit':
                    value['unit'] = 'qf-native-OLD55'
                else:
                    value['resource_revision']['path'] = value['resource_revision']['path'].replace('resource-v2','resource')
                self.write_json(self.intent_path, value)
                with self.assertRaisesRegex(ValueError, 'exact_new_debit'):
                    self.run_check()
        self.intent_path.write_bytes(original)

    def test_raw_capture_hash_mutation_refuses(self):
        (self.capture / 'stdout.raw').write_bytes(b'changed')
        with self.assertRaisesRegex(ValueError, 'inline_capture_file_hash'):
            self.run_check()

    def test_signed_request_mutation_refuses(self):
        (self.here / 'request.txt').write_bytes(b'changed')
        with self.assertRaisesRegex(ValueError, 'reference_hash'):
            self.run_check()


if __name__ == '__main__':
    inputs = {'consumer': SOURCE, 'adapter': OUT.parent.parent / 'qualification_adapter34.py',
              'runner': base.SOURCES['runner'], 'relay': base.SOURCES['relay'], 'guard': base.SOURCES['guard'],
              'old_snapshot': OUT / 'consumer-source-ce280.py',
              'old_evidence': OUT / 'consumer-predicate-evidence.json', 'old_report': OUT / 'CONSUMER_REVIEW.md'}
    before = {k: base.sha(p.read_bytes()) for k, p in inputs.items()}
    stream = io.StringIO()
    result = unittest.TextTestRunner(stream=stream, verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(RecheckTests))
    after = {k: base.sha(p.read_bytes()) for k, p in inputs.items()}
    evidence = dict(scope='EXTRACTED_READ_ONLY_CAPTURE_CUSTODY_NOT_CONSUMER_EXECUTION',
                    consumer_main_executed=False, register_calls=0, sign_calls=0, paid_calls=0, hub_mutations=0,
                    inputs_before=before, inputs_after=after, inputs_unchanged=before == after,
                    tests_run=result.testsRun, failures=len(result.failures), errors=len(result.errors),
                    authority_and_signature_tests='SOURCE_REVIEW_ONLY_NOT_LIVE_ACCEPTANCE', unittest_output=stream.getvalue())
    with (OUT / 'consumer-recheck-evidence.json').open('x') as output:
        output.write(json.dumps(evidence, indent=2) + '\n')
    print(stream.getvalue(), end='')
    print(json.dumps({k: v for k, v in evidence.items() if k != 'unittest_output'}, indent=2))
    raise SystemExit(0 if result.wasSuccessful() and before == after else 1)
