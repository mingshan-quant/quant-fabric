"""R2-only cases; all filesystem fixtures stay in repair-r2/tests/."""
import ast
import builtins
import json
from pathlib import Path
import unittest
from unittest.mock import patch

import test_standing_recheck as author


class RepairCases(unittest.TestCase):
    def setUp(self):
        self.f = author.StandingTests('test_fresh_new_exact_bytes_success')
        self.f.setUp()

    def tearDown(self):
        self.f.tearDown()

    def bind_entry(self, raw):
        f = self.f
        new_entry = f.entry.replace(f.arg('--entry-sha256'), author.sha(raw))
        owners_path = str(Path(new_entry).with_name('consumer_owner_scope.json'))
        owners = json.loads(f.files[f.owners])
        owners['entrypoints'].pop(f.entry)
        owners['entrypoints'][new_entry] = author.sha(raw)
        owners_raw = author.encode(owners)
        f.put(new_entry, raw)
        f.put(owners_path, owners_raw)
        for flag, value in (('--entry', new_entry), ('--entry-sha256', author.sha(raw)),
                            ('--owner-scope', owners_path), ('--owner-scope-sha256', author.sha(owners_raw))):
            f.setarg(flag, value)
        f.json_change(f.profile, '--profile-sha256', lambda obj:
                     obj['profiles']['result'].update({'observer_candidate_bridge.py': author.sha(raw)}))

    def check_new(self, raw, reason=None):
        self.bind_entry(raw)
        result = self.f.check('UNKNOWN' if reason else 'CONFIGURED_DAEMON_ACTIVE')
        if reason:
            self.assertEqual(result['reason'], reason)
            self.f.run.assert_not_called()
        return result

    def test_generator_yield_from(self):
        raw = self.f.files[self.f.entry].replace(b'def main():', b'def main():\n    yield from ()', 1)
        self.check_new(raw, 'SUPPLY_MAIN_IS_GENERATOR')

    def test_generator_unreachable_yield(self):
        raw = self.f.files[self.f.entry].replace(b'def main():', b'def main():\n    if False:\n        yield None', 1)
        self.check_new(raw, 'SUPPLY_MAIN_IS_GENERATOR')

    def test_legacy_yield_after_return_still_generator(self):
        raw = author.LEGACY.replace(b'    return return_value', b'    return return_value\n    yield None')
        self.f.legacy(raw)
        self.assertEqual(self.f.check()['reason'], 'SUPPLY_MAIN_IS_GENERATOR')
        self.f.run.assert_not_called()

    def test_nested_generator_does_not_make_main_generator(self):
        raw = self.f.files[self.f.entry].replace(
            b'def main():', b'def main():\n    def unused_generator():\n        yield None', 1)
        self.check_new(raw)

    def test_nested_lambda_generator_does_not_make_main_generator(self):
        raw = self.f.files[self.f.entry].replace(
            b'def main():', b'def main():\n    unused_generator = lambda: (yield None)', 1)
        self.check_new(raw)

    def test_yield_in_nested_default_does_make_main_generator(self):
        raw = self.f.files[self.f.entry].replace(
            b'def main():', b'def main():\n    def unused(value=(yield None)):\n        pass', 1)
        self.check_new(raw, 'SUPPLY_MAIN_IS_GENERATOR')

    def test_required_positional_only_main(self):
        raw = self.f.files[self.f.entry].replace(b'def main():', b'def main(required, /):', 1)
        self.check_new(raw, 'SUPPLY_MAIN_REQUIRES_ARGUMENTS')

    def test_required_keyword_only_main(self):
        raw = self.f.files[self.f.entry].replace(b'def main():', b'def main(*, required):', 1)
        self.check_new(raw, 'SUPPLY_MAIN_REQUIRES_ARGUMENTS')

    def test_legacy_required_argument(self):
        self.f.legacy(author.LEGACY.replace(b'def main():', b'def main(required):'))
        self.assertEqual(self.f.check()['reason'], 'SUPPLY_MAIN_REQUIRES_ARGUMENTS')
        self.f.run.assert_not_called()

    def test_optional_and_variadic_main_remains_callable(self):
        raw = self.f.files[self.f.entry].replace(
            b'def main():', b'def main(value=None, /, *args, other=None, **kwargs):', 1)
        self.check_new(raw)

    def test_legacy_extra_cli_arguments_not_assumed_valid(self):
        self.f.legacy(author.LEGACY.replace(b'    main()', b'    main(1)'))
        self.assertEqual(self.f.check()['reason'], 'SUPPLY_MAIN_NOT_CALLED')
        self.f.run.assert_not_called()

    def test_root_Path_class_definition_rebind(self):
        raw = self.f.files[self.f.entry].replace(
            b'from pathlib import Path\n', b'from pathlib import Path\nclass Path:\n    pass\n', 1)
        self.check_new(raw, 'SUPPLY_ROOT_BINDING')

    def test_root_Path_async_definition_rebind(self):
        raw = self.f.files[self.f.entry].replace(
            b'from pathlib import Path\n', b'from pathlib import Path\nasync def Path(value):\n    return value\n', 1)
        self.check_new(raw, 'SUPPLY_ROOT_BINDING')

    def test_root_Path_import_alias_rebind(self):
        raw = self.f.files[self.f.entry].replace(
            b'from pathlib import Path\n', b'from pathlib import Path\nfrom os import fspath as Path\n', 1)
        self.check_new(raw, 'SUPPLY_ROOT_BINDING')

    def test_root_Path_optional_parameter_shadow(self):
        raw = self.f.files[self.f.entry].replace(b'def main():', b'def main(Path=None):', 1)
        self.check_new(raw, 'SUPPLY_ROOT_BINDING')

    def test_root_Path_local_definition_shadow(self):
        raw = self.f.files[self.f.entry].replace(
            b'def main():', b'def main():\n    def Path(value):\n        return value', 1)
        self.check_new(raw, 'SUPPLY_ROOT_BINDING')

    def test_compiler_does_not_execute_entry_or_main(self):
        with patch.object(builtins, 'exec', side_effect=AssertionError('must not execute source')):
            self.check_new(self.f.files[self.f.entry])

    def test_original_44_assertions_unchanged(self):
        original = (author.BASE.parent / 'tests/test_standing_recheck.py').read_text()
        relocated = (author.BASE / 'tests/test_standing_recheck.py').read_text()
        self.assertEqual(relocated, original.replace("SOURCE = BASE / 'source'", "SOURCE = BASE.parent / 'source'"))
        self.assertEqual(len(unittest.defaultTestLoader.getTestCaseNames(author.StandingTests)), 44)

    def test_only_two_checker_definitions_changed_since_r1(self):
        r1 = ast.parse((author.BASE.parent / 'candidate/reporting_snapshot.py').read_bytes())
        r2 = ast.parse(author.CANDIDATE.read_bytes())
        def fixed(tree):
            return [ast.dump(n) for n in tree.body if not (
                isinstance(n, ast.FunctionDef) and n.name in ('_standing_hook', '_standing_eager_call'))]
        self.assertEqual(fixed(r1), fixed(r2))


if __name__ == '__main__':
    unittest.main(verbosity=2)
