import errno,io,json,unittest
from unittest.mock import patch
from test_control_delta import c,HERE

class Tests(unittest.TestCase):
    def test_exact_absence_not_permission_is_retired(self):
        p=dict(pid=123,start_time=456)
        with patch.object(c.os,'open',side_effect=FileNotFoundError(errno.ENOENT,'fixture missing')):
            self.assertEqual(c.retired_generation(p),'EXACT_PID_ABSENT')
        with patch.object(c.os,'open',side_effect=PermissionError(errno.EACCES,'fixture denied')):
            with self.assertRaises(PermissionError):c.retired_generation(p)
    def test_generation_must_change(self):
        p=dict(pid=123,start_time=456)
        def raw(start):return ('123 (fixture) '+' '.join(['0']*19+[str(start)])).encode()
        with patch.object(c.os,'open',return_value=91),patch.object(c.os,'close'),patch.object(c.os,'read',return_value=raw(456)):
            with self.assertRaisesRegex(ValueError,'still_live'):c.retired_generation(p)
        with patch.object(c.os,'open',return_value=91),patch.object(c.os,'close'),patch.object(c.os,'read',return_value=raw(457)):
            self.assertEqual(c.retired_generation(p),'PID_REUSED_ORIGINAL_GENERATION_RETIRED')

out=io.StringIO();result=unittest.TextTestRunner(stream=out,verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Tests))
data=dict(tests=result.testsRun,failures=len(result.failures),errors=len(result.errors),transcript=out.getvalue(),proc_source='STUBBED',production_effects=False)
with (HERE/'AUTHOR_RETIREMENT_DELTA.json').open('x') as f:json.dump(data,f,indent=2)
print(json.dumps(data));raise SystemExit(0 if result.wasSuccessful() else 1)
