"""tools/repository_layout.py: stage-A pure renames, old-layout view and equivalence proof."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
import repository_layout as L  # noqa: E402
from producer import node_runtime_v1 as node  # noqa: E402


def sh(repo, *args):
    return subprocess.run(['git', '-C', str(repo), *args], check=True, capture_output=True, text=True).stdout.strip()


class Layout(unittest.TestCase):
    def setUp(self):
        self.repo = Path(tempfile.mkdtemp())
        sh(self.repo, 'init', '-q')
        sh(self.repo, 'config', 'user.email', 't@t'); sh(self.repo, 'config', 'user.name', 't')
        files = {'executor/live_ctl.py': 'live\n', 'executor/gate.py': 'gate\n',
                 'ops/repository_budget/policy.json': '{}\n', 'README.md': 'r\n', 'tools/run.sh': '#!/bin/sh\n'}
        for name, text in files.items():
            f = self.repo / name; f.parent.mkdir(parents=True, exist_ok=True); f.write_text(text)
        (self.repo / 'tools/run.sh').chmod(0o755)
        sh(self.repo, 'add', '-A'); sh(self.repo, 'commit', '-qm', 'p')
        self.parent = sh(self.repo, 'rev-parse', 'HEAD')
        self.rules = [('executor/', 'qf/execution/'), ('ops/repository_budget/', 'tools/repository_budget/')]

    def mapfile(self, rules):
        f = self.repo.parent / f'map-{os.getpid()}-{id(rules)}.json'
        f.write_text(json.dumps({'schema': 1, 'rules': [{'from': a, 'to': b} for a, b in rules]}))
        return f

    def rename_commit(self):
        L.apply(self.repo, self.rules)
        sh(self.repo, 'commit', '-qm', 'rename')
        return sh(self.repo, 'rev-parse', 'HEAD')

    def test_prepared_directories_preserve_exact_sources(self):
        path = self.mapfile([('ops/repository_budget/', 'tools/repository_budget/')])
        doc = json.loads(path.read_text())
        old = 'executor/live_ctl.py'
        row = dict(mode='100644', blob=sh(self.repo, 'rev-parse', self.parent + ':' + old),
                   to='qf/execution/live_ctl.py', **{'from': old})

        def load(prepared):
            path.write_text(json.dumps(dict(doc, prepared_moves=prepared)))
            return L.load_map(path)

        flat = load([row])
        grouped = load({'executor': [row], 'ops': []})
        self.assertEqual((flat, flat.prepared), (grouped, grouped.prepared))
        for commit in (self.parent, self.rename_commit()):
            self.assertEqual(L.GitSource(self.repo, commit, grouped).read(old), b'live\n')
        for bad in ({}, {'other': [row]}, {'executor': row}, {'executor': [row, row]},
                    {'executor': [dict(row, mode='000000')]}, {'executor': [None]}):
            with self.assertRaises(L.LayoutError):
                load(bad)
        for changed in (dict(row, blob='0' * 40), dict(row, mode='100755')):
            with self.assertRaisesRegex(L.LayoutError, 'identity changed'):
                L.GitSource(self.repo, self.parent, load({'executor': [changed]}))

    def test_view_restores_test_imports_without_loading_targets(self):
        names = {'qf.mini.new': 'producer.old', 'tests.data.f': 'tests.helper'}
        source = (
            b'from qf.mini import new as N  # explicit binding\n'
            b'from qf.mini import new\n'
            b'from tests.data.f import factory as make\n'
            b'def test_reader():\n    import qf.mini.new as node\n'
            b'    assert "qf.mini.new" == original\n'
        )
        self.assertEqual(L._legacy_test(source, names), (
            b'from producer import old as N  # explicit binding\n'
            b'from producer import old as new\n'
            b'from tests.helper import factory as make\n'
            b'def test_reader():\n    import producer.old as node\n'
            b'    assert "qf.mini.new" == original\n'
        ))

    def test_view_keeps_conditional_and_relative_imports_and_refuses_ambiguous_edits(self):
        names = {'qf.mini.new': 'producer.old'}
        source = b'if local:\n    from qf.mini import new\nfrom .qf.mini import new\n'
        self.assertEqual(L._legacy_test(source, names), source)
        for bad in (b'from qf.mini import new, untouched', b'import qf.mini.new'):
            with self.assertRaises(L.LayoutError):
                L._legacy_test(bad, names)

    def test_pure_rename_proves_equal_and_view_restores_old_tree(self):
        s = self.rename_commit()
        proof = L.prove(self.repo, self.rules, self.parent, s)
        self.assertTrue(proof['equal'], proof)
        self.assertTrue(proof['complete'], proof)
        self.assertEqual((proof['planned'], proof['moved']), (3, 3))
        self.assertEqual(sorted(L.tree(self.repo, s)), ['README.md', 'qf/execution/gate.py', 'qf/execution/live_ctl.py',
                                                       'tools/repository_budget/policy.json', 'tools/run.sh'])
        out = Path(tempfile.mkdtemp()) / 'v'
        L.view(self.repo, self.rules, s, out)
        self.assertEqual((out / 'executor/live_ctl.py').read_text(), 'live\n')
        self.assertTrue(os.access(out / 'tools/run.sh', os.X_OK))
        self.assertFalse((out / 'qf').exists())

    def test_git_source_reads_both_commits_and_rejects_ambiguous_or_unsafe_paths(self):
        parent = L.GitSource(self.repo, self.parent, self.rules)
        moved_commit = self.rename_commit()
        moved = L.GitSource(self.repo, moved_commit, self.rules)
        self.assertEqual(set(parent.names()), set(moved.names()))
        name = 'executor/live_ctl.py'
        self.assertEqual(parent.position(name), (name, '100644'))
        self.assertEqual(moved.position(name), ('qf/execution/live_ctl.py', '100644'))
        self.assertEqual(parent.read(name), moved.read(name))
        self.assertEqual(moved.position('tools/run.sh')[1], '100755')
        with self.assertRaisesRegex(L.LayoutError, 'exceeds 1 bytes'):
            moved.read(name, max_bytes=1)
        with self.assertRaisesRegex(L.LayoutError, 'no Git source'):
            L.GitSource(self.repo, moved_commit, []).read(name)

        (self.repo / 'shortcut').symlink_to('README.md')
        sh(self.repo, 'add', 'shortcut')
        sh(self.repo, 'commit', '-qm', 'symlink')
        new_commit = sh(self.repo, 'rev-parse', 'HEAD')
        with self.assertRaisesRegex(L.LayoutError, 'not a regular file'):
            L.GitSource(self.repo, new_commit, self.rules).read('shortcut')

        duplicate = self.repo / name
        duplicate.parent.mkdir(exist_ok=True)
        duplicate.write_bytes(parent.read(name))
        sh(self.repo, 'add', name)
        sh(self.repo, 'commit', '-qm', 'ambiguous')
        with self.assertRaisesRegex(L.LayoutError, 'two physical paths'):
            L.GitSource(self.repo, sh(self.repo, 'rev-parse', 'HEAD'), self.rules)

    def test_content_change_hidden_in_rename_is_caught(self):
        L.apply(self.repo, self.rules)
        (self.repo / 'qf/execution/gate.py').write_text('gate changed\n')
        sh(self.repo, 'commit', '-qam', 'rename+edit')
        proof = L.prove(self.repo, self.rules, self.parent, 'HEAD')
        self.assertFalse(proof['equal'])
        self.assertEqual(proof['changed'], ['executor/gate.py'])

    def test_mode_change_and_dropped_file_are_caught(self):
        L.apply(self.repo, self.rules)
        (self.repo / 'tools/run.sh').chmod(0o644)
        sh(self.repo, 'rm', '-qf', 'qf/execution/live_ctl.py')
        sh(self.repo, 'commit', '-qam', 'bad')
        proof = L.prove(self.repo, self.rules, self.parent, 'HEAD')
        self.assertEqual(proof['changed'], ['tools/run.sh'])
        self.assertEqual(proof['missing'], ['executor/live_ctl.py'])

    def test_collisions_and_ambiguous_maps_are_refused(self):
        with self.assertRaisesRegex(L.LayoutError, 'collision'):
            L.plan(self.repo, [('executor/live_ctl.py', 'README.md')], self.parent)
        with self.assertRaisesRegex(L.LayoutError, 'both map'):
            L.plan(self.repo, [('executor/gate.py', 'x.py'), ('tools/run.sh', 'x.py')], self.parent)
        with self.assertRaisesRegex(L.LayoutError, 'matches nothing'):
            L.plan(self.repo, [('nowhere/', 'qf/nowhere/')], self.parent)
        with self.assertRaisesRegex(L.LayoutError, 'would map back'):
            L.plan(self.repo, [('executor/', 'tools/')], self.parent)
        with self.assertRaisesRegex(L.LayoutError, 'directory and file mixed'):
            L.load_map(self.mapfile([('executor/', 'qf/x.py')]))

    def test_cli_exit_codes(self):
        m = self.mapfile(self.rules)
        self.assertEqual(L.main(['--repo', str(self.repo), '--map', str(m), 'plan']), 0)
        s = self.rename_commit()
        self.assertEqual(L.main(['--repo', str(self.repo), '--map', str(m), 'prove', '--parent', self.parent, '--commit', s]), 0)
        (self.repo / 'qf/execution/gate.py').write_text('x\n'); sh(self.repo, 'commit', '-qam', 'e')
        self.assertEqual(L.main(['--repo', str(self.repo), '--map', str(m), 'prove', '--parent', self.parent, '--commit', 'HEAD']), 2)
        self.assertEqual(L.main(['--repo', str(self.repo), '--map', str(self.repo / 'missing.json'), 'plan']), 1)

    def test_file_target_onto_existing_directory_is_refused_before_any_move(self):
        before = sh(self.repo, 'ls-files')
        with self.assertRaisesRegex(L.LayoutError, 'file and directory collide at executor'):
            L.apply(self.repo, [('README.md', 'executor')])
        with self.assertRaisesRegex(L.LayoutError, 'file and directory collide'):
            L.plan(self.repo, [('README.md', 'tools/run.sh/x')], self.parent)
        self.assertEqual(sh(self.repo, 'ls-files'), before)
        self.assertEqual(sh(self.repo, 'status', '--porcelain'), '')

    def assert_refused_unchanged(self, rules, pattern):
        before = sh(self.repo, 'ls-files', '-s')
        with self.assertRaisesRegex(L.LayoutError, pattern):
            L.apply(self.repo, rules)
        self.assertEqual(sh(self.repo, 'ls-files', '-s'), before)
        self.assertEqual(sh(self.repo, 'status', '--porcelain'), '')

    def test_target_on_a_directory_whose_contents_also_move_is_refused(self):
        # Final tree is valid (dest is a file, its old child moved away), but the first git mv
        # would put README.md inside the still-existing executor/ directory.
        rules = [('README.md', 'executor'), ('executor/', 'qf/execution/')]
        with self.assertRaisesRegex(L.LayoutError, 'target is an existing directory'):
            L.plan(self.repo, rules, self.parent)
        self.assert_refused_unchanged(rules, 'target is an existing directory')

    def test_target_that_exists_only_as_an_empty_directory_is_refused(self):
        (self.repo / 'dest').mkdir()
        self.assert_refused_unchanged([('README.md', 'dest')], 'already exists in the working tree')

    def test_rename_chain_is_refused_before_any_move(self):
        # a -> new, b -> x, x -> y: git mv in sorted order would fail halfway after moving a.
        for name in ('a', 'b', 'x'):
            (self.repo / name).write_text(name + '\n')
        sh(self.repo, 'add', '-A'); sh(self.repo, 'commit', '-qm', 'abx')
        self.assert_refused_unchanged([('a', 'new'), ('b', 'x'), ('x', 'y')], 'rename chain unsupported')

    def test_partial_or_missing_rename_is_equal_but_not_complete(self):
        sh(self.repo, 'mv', 'executor/gate.py', 'qf_tmp.py')
        (self.repo / 'qf/execution').mkdir(parents=True)
        sh(self.repo, 'mv', 'qf_tmp.py', 'qf/execution/gate.py')
        sh(self.repo, 'commit', '-qm', 'half')
        proof = L.prove(self.repo, self.rules, self.parent, 'HEAD')
        self.assertTrue(proof['equal'])
        self.assertFalse(proof['complete'])
        self.assertEqual(proof['not_moved'], ['executor/live_ctl.py', 'ops/repository_budget/policy.json'])
        self.assertEqual((proof['planned'], proof['moved']), (3, 1))
        same = L.prove(self.repo, self.rules, self.parent, self.parent)
        self.assertTrue(same['equal'])
        self.assertFalse(same['complete'])
        m = self.mapfile(self.rules)
        self.assertEqual(L.main(['--repo', str(self.repo), '--map', str(m), 'prove', '--parent', self.parent, '--commit', 'HEAD']), 2)


class NodeInstallationLayout(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.scratch = Path(temporary.name)
        self.repo = self.scratch / 'repo'
        self.repo.mkdir()
        sh(self.repo, 'init', '-q')
        sh(self.repo, 'config', 'user.email', 'test@example.invalid')
        sh(self.repo, 'config', 'user.name', 'Mini source fixture')
        for name in set(node.SOURCE_FILES) | set(node.LOCAL_EXTRAS):
            path = self.repo / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(f'# source fixture for {name}\n')
        self.policy = 'producer/node_installation_v1.json'
        (self.repo / self.policy).write_bytes((ROOT / self.policy).read_bytes())
        executable = 'producer/native_daily_summary.py'
        (self.repo / executable).chmod(0o755)
        sh(self.repo, 'add', '-A')
        sh(self.repo, 'commit', '-qm', 'original Mini build inputs')
        self.parent = sh(self.repo, 'rev-parse', 'HEAD')
        self.rules = [(self.policy, 'qf/runtime/mini/node_installation_v1.json'),
                      (executable, 'qf/runtime/mini/native_daily_summary.py'),
                      ('executor/', 'qf/execution/')]
        L.apply(self.repo, self.rules)
        sh(self.repo, 'commit', '-qm', 'move the original inputs')
        self.relocated = sh(self.repo, 'rev-parse', 'HEAD')
        self.source = L.GitSource(self.repo, self.relocated, self.rules)

    def test_mini_plan_and_tag_verification_use_the_relocated_git_objects(self):
        original = node.installation_plan(self.repo, self.parent)
        with self.assertRaises(subprocess.CalledProcessError):
            node.installation_plan(self.repo, self.relocated)
        relocated = node.installation_plan(self.repo, self.relocated, source=self.source)
        self.assertEqual(relocated['source_commit'], self.relocated)
        self.assertEqual(original['files'].keys(), relocated['files'].keys())
        for name, pin in original['files'].items():
            actual = relocated['files'][name]
            self.assertEqual(actual, pin)
            logical = pin['git_path']
            self.assertEqual(relocated['source_git_paths'].get(logical, logical),
                             self.source.position(logical)[0])
        self.assertNotIn('source_git_paths', original)

        parent_tag = 'r53-mini-a0-parent'
        new_tag = 'r53-mini-a0-relocated'
        sh(self.repo, 'tag', parent_tag, self.parent)
        sh(self.repo, 'tag', new_tag, self.relocated)
        old_plan = node.local_installation_plan(self.repo, self.parent, parent_tag)
        new_plan = node.local_installation_plan(self.repo, self.relocated, new_tag, source=self.source)
        self.assertEqual(new_plan['files'].keys(), old_plan['files'].keys())
        for name, pin in old_plan['files'].items():
            path, mode = self.source.position(pin['git_path'])
            self.assertEqual(new_plan['files'][name], dict(pin, mode=mode))
            self.assertEqual(new_plan['source_git_paths'].get(pin['git_path'], pin['git_path']), path)
        self.assertNotIn('source_git_paths', old_plan)
        node._verify_local_source(self.repo, self.parent, parent_tag, old_plan)
        node._verify_local_source(self.repo, self.relocated, new_tag, new_plan, source=self.source)
        with self.assertRaisesRegex(ValueError, 'local_git_manifest_mismatch'):
            node._verify_local_source(self.repo, self.relocated, new_tag,
                                      dict(new_plan, source_git_paths={}), source=self.source)
        wrong = dict(new_plan['source_git_paths'])
        wrong[self.policy] = 'unrelated/source.json'
        with self.assertRaisesRegex(ValueError, 'local_git_manifest_mismatch'):
            node._verify_local_source(self.repo, self.relocated, new_tag,
                                      dict(new_plan, source_git_paths=wrong), source=self.source)
        wrong_files = dict(new_plan['files'])
        wrong_files[self.policy] = dict(wrong_files[self.policy], git_path='wrong.py')
        with self.assertRaisesRegex(ValueError, 'local_git_manifest_mismatch'):
            node._verify_local_source(self.repo, self.relocated, new_tag,
                                      dict(new_plan, files=wrong_files), source=self.source)

    def test_mini_cli_reads_the_pinned_relocated_policy(self):
        mapping = self.scratch / 'map.json'
        mapping.write_text(json.dumps({'schema': 1, 'rules': [
            {'from': before, 'to': after} for before, after in self.rules]}))
        config = self.scratch / 'node.json'
        config.write_text(json.dumps({'schema_version': 1, 'node_id': 'a0-inert',
            'platform': 'linux', 'root': '/fixture/runtime', 'python': sys.executable,
            'data_dir': '/fixture/data'}))
        # A dirty worktree must not override the committed installation policy.
        published = self.repo / self.source.position(self.policy)[0]
        published.write_text('{}')
        run = subprocess.run(
            [sys.executable, str(ROOT / 'producer/node_runtime_v1.py'), '--node-config', str(config),
             '--source-root', str(self.repo), '--source-commit', self.relocated,
             '--source-layout-map', str(mapping)],
            check=True, capture_output=True, text=True,
        )
        observed = json.loads(run.stdout)
        self.assertIs(observed['actual_core_started'], False)
        self.assertEqual(observed['installation_plan']['source_commit'], self.relocated)
        self.assertEqual(observed['installation_plan']['files'][self.policy]['git_path'], self.policy)
        self.assertEqual(observed['installation_plan']['source_git_paths'][self.policy],
                         self.source.position(self.policy)[0])


if __name__ == '__main__':
    unittest.main()
