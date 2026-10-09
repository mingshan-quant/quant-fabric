"""Original metadata launcher plus an explicit parent-only fixed-export carrier."""
from pathlib import Path
import runpy
import sys


def main():
    # -I omits the script directory. Only the actual installed sibling directory is added.
    home = str(Path(__file__).resolve().parent)
    sys.path.insert(0, home)
    fixed = sys.argv[1:2] == ['--qf-fixed-carrier']
    if fixed:
        import os
        import qf_ft_fixed_carrier as carrier
        path, expected = Path(sys.argv[2]), sys.argv[3]
        args = sys.argv[4:]
        value, boundary = carrier.child_load(path, expected, args, os.environ)
        # Pin source before importing any FT module through the metadata helper.
        for name, sha in {**carrier.export.ENGINE_PINS, 'loggers/__init__.py': carrier.LOGGER_SHA}.items():
            carrier.need(carrier.digest(carrier.read(Path(value['paths']['engine']) / name, 256 * 1024)) == sha,
                         'carrier_engine_pin_changed')
    from qf_freqtrade_offline_metadata import install_from_env
    install_from_env()
    if fixed:
        carrier.install_hooks(value, boundary, path, expected)
        sys.argv = ['freqtrade', *args]
    else:
        sys.argv = ['freqtrade', *sys.argv[1:]]
    runpy.run_module('freqtrade', run_name='__main__')


if __name__ == '__main__':
    try:
        main()
    except Exception:
        # No exception/config/path text is released from a failed fixed child.
        if sys.argv[1:2] == ['--qf-fixed-carrier'] or 'qf_ft_fixed_carrier' in sys.modules:
            sys.stderr.write('FIXED_EXPORT_CHILD_HELD_NO_RETRY\n')
            raise SystemExit(2) from None
        raise
