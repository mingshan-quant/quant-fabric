"""Recheck only ingest-contract fixture; supply the original TASK global."""
from pathlib import Path
raw = Path(__file__).with_name("probe_recovery.py").read_text()
old = '"snapshot":snapshot}'
assert raw.count(old) == 1
raw = raw.replace(old, '"snapshot":snapshot,"TASK":m.TASK}')
old_suite = 'unittest.defaultTestLoader.loadTestsFromTestCase(Checks)'
assert raw.count(old_suite) == 1
raw = raw.replace(old_suite, 'unittest.TestSuite([Checks("test_06_confirmed_result_and_original_ingest_contract")])')
exec(compile(raw, str(Path(__file__).with_name("probe_recovery.py")), "exec"), globals())
