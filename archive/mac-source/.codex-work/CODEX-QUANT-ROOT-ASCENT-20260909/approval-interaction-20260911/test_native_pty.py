"""Isolated real-PTY native modal tests. No tool execution, model, or production approval."""
import json
import os
from pathlib import Path
import pty
import select
import signal
import subprocess
import sys
import tempfile
import threading
import time
import unittest

H = Path('/opt/quant-fabric/06_services/hermes/hermes-agent').resolve()


def fixture(mode):
    with tempfile.TemporaryDirectory(prefix='qf-native-fixture-') as home:
        os.environ['HERMES_HOME'] = home
        sys.path.insert(0, str(H))
        import cli
        from prompt_toolkit import Application
        from prompt_toolkit.buffer import Buffer
        from prompt_toolkit.key_binding import KeyBindings
        from prompt_toolkit.layout import Layout
        from prompt_toolkit.layout.containers import Window
        from prompt_toolkit.layout.controls import BufferControl
        c = cli.HermesCLI.__new__(cli.HermesCLI)
        cli.CLI_CONFIG = {'approvals': {'timeout': 1}}
        c._approval_lock = threading.Lock()
        for name in ('approval', 'sudo', 'secret', 'slash_confirm', 'model_picker'):
            setattr(c, '_' + name + '_state', None)
        c._approval_deadline = 0
        c._ring_bell = lambda **kw: None
        c._paint_now = lambda: c._app.invalidate()
        c._invalidate = c._paint_now
        c._persist_prompt_summary = lambda *args: None
        result = {}
        keys = KeyBindings()
        @keys.add('enter')
        def enter(event):
            # Exercise installed native Enter routing, not response_queue.put().
            c._tui_enter_overlay(event)
        @keys.add('c-d')
        def eof(event):
            event.app.exit(exception=EOFError())
        c._app = Application(layout=Layout(Window(BufferControl(Buffer()))),
                             key_bindings=keys, full_screen=False)
        def callback():
            result['choice'] = c._approval_callback('fixture-only-no-execution',
                'isolated test', allow_session=False, allow_permanent=False)
            c._app.loop.call_soon_threadsafe(lambda: c._app.exit())
        def ready():
            threading.Thread(target=callback, daemon=True).start()
            def announce():
                while c._approval_state is None:
                    time.sleep(.005)
                if mode == 'deny':
                    c._approval_state['selected'] = 1
                print('FIXTURE_MODAL_READY', flush=True)
            threading.Thread(target=announce, daemon=True).start()
        try:
            # Pre-run precedes raw-mode attachment; do not announce an input-ready
            # fixture until the real event loop and PTY reader are installed.
            c._app.run(pre_run=lambda: c._app.loop.call_later(.2, ready))
        except EOFError:
            result['choice'] = 'stdin_eof_not_approval'
        print('FIXTURE_RESULT=' + json.dumps(result), flush=True)


def run_pty(mode):
    master, slave = pty.openpty()
    process = subprocess.Popen([sys.executable, __file__, '--fixture', mode],
        stdin=slave, stdout=slave, stderr=slave, close_fds=True,
        start_new_session=True, env={**os.environ, 'TERM': 'xterm-256color'})
    os.close(slave)
    data = bytearray()
    sent = False
    deadline = time.monotonic() + 20
    try:
        while time.monotonic() < deadline:
            if select.select([master], [], [], .1)[0]:
                try:
                    block = os.read(master, 65536)
                except OSError:
                    break
                if not block:
                    break
                data.extend(block)
                if b'FIXTURE_MODAL_READY' in data and not sent:
                    sent = True
                    if mode in ('once', 'deny'):
                        os.write(master, b'\r')
                    elif mode == 'eof':
                        os.write(master, b'\x04')
            if process.poll() is not None and not select.select([master], [], [], 0)[0]:
                break
        if process.poll() is None:
            raise TimeoutError('ISOLATED_FIXTURE_TIMEOUT')
        return process.returncode, data.decode(errors='replace')
    finally:
        if process.poll() is None:
            os.killpg(process.pid, signal.SIGTERM)
        process.wait(timeout=5)
        os.close(master)


class NativePTY(unittest.TestCase):
    def test_once_native_enter(self):
        code, output = run_pty('once')
        self.assertEqual(code, 0, output[-2000:])
        self.assertIn('"choice": "once"', output)

    def test_deny_native_enter(self):
        code, output = run_pty('deny')
        self.assertEqual(code, 0, output[-2000:])
        self.assertIn('"choice": "deny"', output)

    def test_timeout_no_input(self):
        code, output = run_pty('timeout')
        self.assertEqual(code, 0, output[-2000:])
        self.assertIn('"choice": "timeout"', output)

    def test_eof_never_approval(self):
        code, output = run_pty('eof')
        self.assertEqual(code, 0, output[-2000:])
        self.assertIn('"choice": "stdin_eof_not_approval"', output)


if __name__ == '__main__':
    if len(sys.argv) == 3 and sys.argv[1] == '--fixture':
        fixture(sys.argv[2])
    else:
        unittest.main()
