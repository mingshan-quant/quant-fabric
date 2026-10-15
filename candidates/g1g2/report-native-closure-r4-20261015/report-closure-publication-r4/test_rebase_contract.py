"""Mechanical applicability and R3/R4 transaction trace comparison; local fixtures only."""
import ast
import importlib.util
import json
import os
from pathlib import Path
import unittest
from unittest import mock

HERE = Path(__file__).absolute().parent


def module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    value = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value


reb = module('r4_builder', HERE.parent / 'report-native-binding-home-noop-r4/build_r4.py')
fixtures = module('rebased_fixtures', HERE / 'test_publish_closure.py')
p = fixtures.p


def baseline():
    original = module('reviewed_R3_baseline', HERE / 'baseline/R3_publish_closure.py')
    # Data-only parameter equivalence, never a production CLI or target override.
    for name in ('OLD_ID', 'NEW_ID', 'OLD_ENTRY', 'NEW_ENTRY', 'INPUT_SHA', 'PREFLIGHT_NAME'):
        setattr(original, name, getattr(p, name))
    return original


class RebaseContractTests(unittest.TestCase):
    def test_data_only_rebase_all_transactions_exact(self):
        before=(HERE/'baseline/R3_publish_closure.py').read_bytes()
        after=(HERE/'publish_closure.py').read_bytes()
        self.assertEqual(reb.replace(before,json.loads((HERE/'REBASE_RULES.json').read_bytes())),after)
        defs=lambda raw:{n.name:ast.dump(n,include_attributes=False) for n in ast.parse(raw).body if isinstance(n,(ast.FunctionDef,ast.ClassDef))}
        a,b=defs(before),defs(after)
        self.assertEqual(set(a),set(b))
        self.assertEqual({k for k in a if a[k]!=b[k]},{'main','normalize_preflight'})
        self.assertEqual(p.INPUT_SHA,reb.INPUT_SHA)

    def test_actual_a4b326_normalizer_ABI_matches_R3_with_only_release_path_difference(self):
        raw = (HERE / 'INPUT_PREFLIGHT.json').read_bytes()
        self.assertEqual(p.sha(raw), p.INPUT_SHA)
        source = p.parsed(p.parsed(raw)['stdout'].encode())
        self.assertEqual(set(source['descriptor']['value']), {'spec', 'spec_id', 'target_lock_identity'})
        fake = mock.Mock()
        fake.entry = Path('/opt/quant-fabric/10_scripts/operating_report.py')
        fake.control = fake.entry.parent / '.qf-report-closure'
        contents = {}
        for key in ('descriptor', 'active'):
            row = source[key]; body = p.encoded(row['value'])
            self.assertEqual(p.sha(body), row['sha256'])
            mapping = {'dev': 'device', 'ino': 'inode', 'size': 'bytes'}
            contents[row['path']] = (body, {k: row[mapping.get(k, k)] for k in p.shape(os.stat(__file__))})
        for row in source['files']:
            path = fixtures.SOURCE / 'originals' / Path(row['path']).name
            contents[row['path']] = (path.read_bytes(), p.shape(path.stat()))
        fake.read.side_effect = lambda path: contents[str(path)]
        loader = (fixtures.SOURCE / 'originals/operating_report_loader.py').read_bytes()
        old_facts = baseline().normalize_preflight(raw, fake, loader)
        new_facts = p.normalize_preflight(raw, fake, loader)
        self.assertEqual(Path(new_facts['release_directory']),
                         p.HUB_SCOPE / 'report-native-binding-home-noop-r4/release')
        old_facts['release_directory'] = new_facts['release_directory']
        self.assertEqual(old_facts, new_facts)
        p.validate_facts(new_facts)

    def trace(self, implementation, scenario):
        case = fixtures.PublicationTests('runTest'); case.setUp()
        trace, statuses = [], []
        ack = case.records / 'publish/result.json'
        original_write, original_sync, original_mkdir = case.io.write, case.io.syncdir, case.io.mkdir
        def rel(path):return str(Path(path).relative_to(case.root))
        def writer(path, *args, **kwargs):
            trace.append(('write', rel(path)))
            if scenario == 'missing_result' and path == ack:raise OSError('fixture missing ACK')
            return original_write(path, *args, **kwargs)
        def sync(path):
            trace.append(('fsync_directory', rel(path)))
            if scenario == 'unknown_result' and path == case.live:raise OSError('fixture post-CAS UNKNOWN')
            return original_sync(path)
        def mkdir(path):
            trace.append(('mkdir', rel(path))); return original_mkdir(path)
        def run(action='publish'):
            return implementation.execute(case.io, case.facts, case.b, action, case.input_sha)
        try:
            with mock.patch.object(case.io, 'write', side_effect=writer), \
                    mock.patch.object(case.io, 'syncdir', side_effect=sync), \
                    mock.patch.object(case.io, 'mkdir', side_effect=mkdir):
                try:statuses.append(run()['status'])
                except OSError:
                    self.assertEqual(scenario, 'missing_result'); statuses.append('MISSING_ACK_AFTER_CAS')
            self.assertEqual(case.io.entry.read_bytes(), case.newloader)
            publication = case.retained(case.records / 'publish')
            before = case.inventory()
            statuses.append(run()['status'])
            self.assertEqual(before, case.inventory())
            # Trace recovery separately: injected publication faults do not carry
            # forward as new IO faults or grant a second publication attempt.
            with mock.patch.object(case.io, 'write', side_effect=lambda path, *a, **kw:
                                   (trace.append(('write', rel(path))), original_write(path, *a, **kw))[1]), \
                    mock.patch.object(case.io, 'syncdir', side_effect=lambda path:
                                      (trace.append(('fsync_directory', rel(path))), original_sync(path))[1]), \
                    mock.patch.object(case.io, 'mkdir', side_effect=mkdir):
                restored = run('restore-source'); statuses.append(restored['status'])
            self.assertEqual(restored['status'], 'SOURCE_RESTORED_NOT_SENT', restored)
            self.assertFalse(restored['reservation_released'])
            self.assertFalse(restored['publication_confirmation_upgraded'])
            self.assertEqual(publication, case.retained(case.records / 'publish'))
            self.assertEqual(case.io.entry.read_bytes(), case.oldloader)
            before = case.inventory()
            statuses.extend([run('restore-source')['status'], run()['status']])
            self.assertEqual(before, case.inventory())
            return {'trace': trace, 'statuses': statuses,
                    'preserved_ack_state': restored['publication_ack_preserved']['state']}
        finally:case.tearDown()

    def test_R3_R4_normal_and_ack_loss_source_restore_traces_identical(self):
        for scenario in ('normal', 'missing_result', 'unknown_result'):
            with self.subTest(scenario=scenario):
                self.assertEqual(self.trace(baseline(), scenario), self.trace(p, scenario))

    def test_frozen_R3_and_fixed_R4_custody(self):
        old=HERE.parent/'report-native-binding-state-link-r3'
        source=json.loads((old/'SOURCE_MANIFEST.json').read_bytes())
        delivery=json.loads((old/'DELIVERY_MANIFEST.json').read_bytes())
        files={**source['files'],**delivery['fixed_files'],delivery['source_manifest']['path']:delivery['source_manifest']}
        for name,pin in files.items():
            raw=(old/name).read_bytes()
            self.assertEqual(p.sha(raw),pin['sha256'],name)
            self.assertEqual(len(raw),pin['bytes'],name)
        for root,out in ((reb.BASE,reb.source_outputs()),(reb.PUB,reb.publisher_outputs())):
            self.assertEqual(out,{n:(root/n).read_bytes() for n in out})


if __name__ == '__main__':unittest.main(verbosity=2)
