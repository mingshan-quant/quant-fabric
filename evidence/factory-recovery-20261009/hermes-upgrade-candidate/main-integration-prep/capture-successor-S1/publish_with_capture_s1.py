"""Main-only adapter: fixed P1 publisher and original journal, successor reader only."""
import hashlib
import importlib.util
from pathlib import Path
import sys

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
P1 = HERE.parent
PINS = {
    P1 / 'publish.py': 'ca94789c909a9fcd1d94f518593dbe4332f316454c8536f6ff713a375593c829',
    P1 / 'capture.py': '07548b554815d6b32931edcf1278d95c065f43c8d8fecd19733db37a0785bcc8',
    HERE / 'capture.py': 'd83014015ecb9e6a7bc03e0216ea0ce5f9b1eefb0336ee77fb312e643a2099af',
}


def load_p1():
    for path, expected in PINS.items():
        if hashlib.sha256(path.read_bytes()).hexdigest() != expected:
            raise RuntimeError('FIXED_SOURCE_DRIFT: ' + str(path))
    spec = importlib.util.spec_from_file_location('capture', HERE / 'capture.py')
    capture = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(capture)
    previous = sys.modules.get('capture')
    try:
        sys.modules['capture'] = capture
        spec = importlib.util.spec_from_file_location('fixed_p1_with_capture_s1', P1 / 'publish.py')
        publisher = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(publisher)
    finally:
        if previous is None:
            sys.modules.pop('capture', None)
        else:
            sys.modules['capture'] = previous
    if publisher.HERE != P1 or publisher.read_file is not capture.read_file:
        raise RuntimeError('ORIGINAL_STATE_OR_SUCCESSOR_READER_NOT_BOUND')
    return publisher


if __name__ == '__main__':
    if len(sys.argv) < 2 or sys.argv[1] not in ('check', 'restore-consumers', 'restore-cron'):
        raise SystemExit('ONLY_CHECK_OR_EXISTING_P1_RESTORE; NO_REPUBLICATION')
    load_p1().main()
