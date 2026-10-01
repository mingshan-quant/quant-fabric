"""Exclusive historical copy only; never modifies Main's test or consumer."""
import hashlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent
raw = (ROOT.parent/'tests/test_original_export_consumer.py').read_bytes()
expected = 'bbca235706ae770adfef4315ca2951e38959486aa3115728123d54b7cd4b0dfb'
assert hashlib.sha256(raw).hexdigest() == expected
history = ROOT/'historical-consumer-tests'
history.mkdir(exist_ok=False)
with (history/'test_original_export_consumer.py').open('xb') as stream:
    stream.write(raw)
with (history/'LAST_OBSERVED_OUTPUT.txt').open('x') as stream:
    stream.write('Historical Builder run summary, not a current acceptance result.\n'
        'Consumer SHA256: 605b05bb4454dcb1be732134f8a1ea705fc0bdb5bfa1c49a9530657f24726bae\n'
        'Custody SHA256: cee5af0d2d8dff55696148a4af318535c23a36f93e64a270f38dbf8be4653800\n'
        'Test SHA256: '+expected+'\n'
        'Ran 25 tests in 0.302s\nFAILED (failures=1)\n'
        '24 PASS; test_native_export_cannot_add_another_strategy FAIL: ValueError not raised.\n'
        'The test first confirmed original Worker rejection of the same synthetic ZIP.\n'
        'Main subsequently reported exact strategy-set/strict JSON corrections and 25 PASS.\n'
        'Main owns that successor consumer and its acceptance. No Main file changed here.\n')
print('historical consumer test and observed output summary preserved')
