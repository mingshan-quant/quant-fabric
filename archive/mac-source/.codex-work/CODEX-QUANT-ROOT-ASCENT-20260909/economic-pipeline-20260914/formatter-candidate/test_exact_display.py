"""Builder-only tests; no ledger or report writes."""
import ast
from decimal import Decimal, localcontext
from fractions import Fraction
import importlib.util
import json
from pathlib import Path
import random
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
RAW = HERE.parent / 'audit-report/remote'
sys.dont_write_bytecode = True
sys.path.insert(0, str(RAW / '10_scripts'))
import operating_report as report
import reporting_snapshot as snapshot

spec = importlib.util.spec_from_file_location('candidate_dimensions', HERE / 'reporting_dimensions.py')
candidate = importlib.util.module_from_spec(spec)
spec.loader.exec_module(candidate)
tree = ast.parse((HERE / 'reporting_dimensions.py').read_text())
fn = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == 'amount')
ns = {'UNKNOWN': snapshot.UNKNOWN}
exec(compile(ast.fix_missing_locations(ast.Module(body=[fn], type_ignores=[])), '<amount>', 'exec'), ns)
amount = ns['amount']


def encoded(f):
    return {'numerator': str(f.numerator), 'denominator': str(f.denominator)}


class ExactDisplay(unittest.TestCase):
    def test_report_current_bytes_unchanged(self):
        folder = RAW / '04_reports/operating_daily/qf-daily-20260914-bj0600/revisions'
        source = json.loads((folder / '0002.json').read_bytes())
        with patch.dict(sys.modules, {'reporting_dimensions': candidate}):
            self.assertEqual(report.render_markdown(source).encode(), (folder / '0002.md').read_bytes())

    def test_no_aggregation_change(self):
        old = ast.parse((RAW / '10_scripts/reporting_dimensions.py').read_text())
        functions = lambda t: {n.name: ast.dump(n, include_attributes=False)
                               for n in t.body if isinstance(n, ast.FunctionDef)}
        before, after = functions(old), functions(tree)
        self.assertEqual(set(before), set(after))
        self.assertEqual([k for k in before if before[k] != after[k]], ['render_dimensions'])

    def test_counterexample_and_context_independence(self):
        f = Fraction(10000005, 10000000) + Fraction(1, 10 ** 40)
        for precision in (6, 28, 100):
            with localcontext() as ctx:
                ctx.prec = precision
                self.assertEqual(amount(encoded(f)), '1.000001')
                self.assertEqual(amount(encoded(-f)), '-1.000001')

    def test_half_even_exact_and_near(self):
        for i in range(-50, 51):
            f = Fraction(2 * i + 1, 2_000_000)
            with localcontext() as ctx:
                ctx.prec = 100
                for x in (f, f + Fraction(1, 10 ** 40), f - Fraction(1, 10 ** 40)):
                    want = format((Decimal(x.numerator) / Decimal(x.denominator)).quantize(Decimal('0.000001')), 'f')
                    self.assertEqual(amount(encoded(x)), want)

    def test_fuzz_deterministic(self):
        rng = random.Random(20260914)
        with localcontext() as ctx:
            ctx.prec = 160
            for _ in range(2000):
                f = Fraction(rng.randint(-10 ** 60, 10 ** 60), rng.randint(1, 10 ** 60))
                dp = rng.randrange(19)
                want = format((Decimal(f.numerator) / Decimal(f.denominator)).quantize(Decimal(1).scaleb(-dp)), 'f')
                self.assertEqual(amount(encoded(f), dp), want)

    def test_malformed_fraction_is_unknown(self):
        for item in (None, [], {}, {'numerator': True, 'denominator': '1'},
                     {'numerator': '1.5', 'denominator': '2'}, {'numerator': 'NaN', 'denominator': '2'},
                     {'numerator': '1', 'denominator': '0'}, {'numerator': '--1', 'denominator': '2'},
                     {'numerator': '1' * 4097, 'denominator': '2'}):
            self.assertEqual(amount(item), snapshot.UNKNOWN)
        self.assertEqual(amount({'numerator': '1', 'denominator': '-2'}), '-0.500000')
        self.assertEqual(amount({'numerator': '0', 'denominator': '1'}), '0.000000')

    def test_restore_preimage_behavior(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            scripts = root / '10_scripts'
            scripts.mkdir()
            for name in ('operating_report.py', 'reporting_snapshot.py', 'reporting_dimensions.py'):
                shutil.copyfile(RAW / '10_scripts' / name, scripts / name)
            shutil.copyfile(HERE / 'reporting_dimensions.py', scripts / 'reporting_dimensions.py')
            shutil.copyfile(RAW / '10_scripts/reporting_dimensions.py', scripts / 'reporting_dimensions.py')
            self.assertEqual((scripts / 'reporting_dimensions.py').read_bytes(),
                             (RAW / '10_scripts/reporting_dimensions.py').read_bytes())
            src = RAW / '04_reports/operating_daily/qf-daily-20260914-bj0600'
            shutil.copytree(src, root / src.relative_to(RAW))
            code = '''
import sys
from pathlib import Path
sys.path.insert(0,sys.argv[1]+'/10_scripts')
import operating_report as r
root=Path(sys.argv[1]);end=r.stamp('2026-09-13T22:00:00Z')
report,body,_pointer=r.read_ready(r.directory(root,end),end)
assert report['revision']==2 and body
def forbidden(*args,**kwargs):raise AssertionError('RESTORE_MUST_NOT_RESEND')
receipt=r.deliver(root,sender=forbidden,now=lambda:r.stamp('2026-09-14T01:00:00Z'))
assert receipt['status']=='SENT' and receipt['revision']==1
print('RESTORED_RENDER_READ_AND_EXISTING_SENT_DEDUP_OK')
'''
            result = subprocess.run([sys.executable, '-B', '-c', code, str(root)], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn('RESTORED_RENDER_READ_AND_EXISTING_SENT_DEDUP_OK', result.stdout)


if __name__ == '__main__':
    unittest.main(verbosity=2)
