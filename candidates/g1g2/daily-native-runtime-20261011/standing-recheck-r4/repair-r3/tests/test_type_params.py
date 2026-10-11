"""Conservative main.type_params boundary, without executing entry code."""
import ast
from unittest.mock import patch

import test_standing_recheck as author
import test_repair as repair


class TypeParameterCases(repair.RepairCases):
    # The runner selects only methods declared here, not inherited R2 cases.
    def test_actual_main_has_no_type_parameters(self):
        raw = self.f.files[self.f.entry]
        self.assertEqual(author.sha(raw), 'f6576697b47c1ad76480c9e6875c63e1836b3748d0db91180c8e7dd79788ddd8')
        mains = [node for node in ast.parse(raw).body if isinstance(node, ast.FunctionDef) and node.name == 'main']
        self.assertEqual(len(mains), 1)
        self.assertEqual(mains[0].lineno, 5240)
        self.assertFalse(getattr(mains[0], 'type_params', ()))
        self.f.check('CONFIGURED_DAEMON_ACTIVE')

    def test_generic_nongenerator_bootstrap_is_explicitly_unsupported(self):
        raw = self.f.files[self.f.entry].replace(b'def main():', b'def main[T]():', 1)
        self.check_new(raw, 'SUPPLY_MAIN_TYPE_PARAMS_UNSUPPORTED')

    def test_generic_nongenerator_direct_is_explicitly_unsupported(self):
        self.f.legacy(author.LEGACY.replace(b'def main():', b'def main[T]():', 1))
        self.assertEqual(self.f.check()['reason'], 'SUPPLY_MAIN_TYPE_PARAMS_UNSUPPORTED')
        self.f.run.assert_not_called()

    def test_generic_main_rejected_before_bytecode_compile(self):
        for parameters in (b'T', b'*Ts', b'**P'):
            for kind, raw in (('direct', author.LEGACY), ('bootstrap', self.f.files[self.f.entry])):
                with self.subTest(parameters=parameters, kind=kind):
                    generic = raw.replace(b'def main():', b'def main[' + parameters + b']():\n    yield None', 1)
                    with patch.object(author.report, 'compile', create=True,
                                      side_effect=AssertionError('unsupported main must not reach compile')):
                        with self.assertRaisesRegex(ValueError, '^SUPPLY_MAIN_TYPE_PARAMS_UNSUPPORTED$'):
                            author.report._standing_hook(generic, kind)

    def test_nested_generic_generator_does_not_reject_plain_main(self):
        raw = self.f.files[self.f.entry].replace(
            b'def main():', b'def main():\n    def unused[T]():\n        yield None', 1)
        self.check_new(raw)

    def test_delta_is_only_the_type_parameter_guard(self):
        r2 = (author.BASE.parent / 'repair-r2/candidate/reporting_snapshot.py').read_text()
        r3 = author.CANDIDATE.read_text()
        guard = ("    # Generic main uses a compiler wrapper outside this checker's supported form.\n"
                 "    if getattr(main, 'type_params', ()):\n"
                 "        raise ValueError('SUPPLY_MAIN_TYPE_PARAMS_UNSUPPORTED')\n")
        self.assertEqual(r3.count(guard), 1)
        self.assertEqual(r3.replace(guard, '', 1), r2)
        for name in ('test_standing_recheck.py', 'test_repair.py'):
            self.assertEqual((author.BASE / 'tests' / name).read_bytes(),
                             (author.BASE.parent / 'repair-r2/tests' / name).read_bytes())
