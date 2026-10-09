"""Isolated child: stdlib only, no site-packages, no system TZPATH or network."""
from datetime import datetime
import importlib.util
import json
from pathlib import Path
import socket
import sys
import zoneinfo


def main():
    root, mode = Path(sys.argv[1]).resolve(), sys.argv[2]
    zoneinfo.reset_tzpath([])
    zoneinfo.ZoneInfo.clear_cache()
    assert zoneinfo.TZPATH == ()
    assert importlib.util.find_spec('tzdata') is None
    def forbidden(*args, **kwargs):
        raise AssertionError('network_forbidden')
    socket.socket = forbidden
    sys.path.insert(0, str(root))
    if mode == 'normal_preferred':
        spec = importlib.util.spec_from_file_location('isolated_zone_loader', root/'qf_d_storage/shanghai_zone.py')
        module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
        sentinel = object()
        module.ZoneInfo = lambda key: sentinel
        assert module.load_shanghai() is sentinel
        print(json.dumps({'status': 'NORMAL_SOURCE_PRESERVED_NO_WHEEL_READ'}))
        return
    try:
        from qf_d_storage import consumer, sampler
    except Exception as exc:
        expected = {'old': 'ZoneInfoNotFoundError', 'missing': 'FileNotFoundError',
                    'corrupt': 'ValueError', 'symlink': 'ValueError', 'hardlink': 'ValueError',
                    'v2_tamper': 'ValueError'}
        assert mode in expected and type(exc).__name__ == expected[mode], (mode, type(exc).__name__)
        print(json.dumps({'status': 'EXPECTED_REFUSAL', 'mode': mode, 'exception_class': type(exc).__name__}))
        return
    assert mode == 'new'
    v2 = consumer.v2
    zone = v2.SHANGHAI
    assert zone.key == 'Asia/Shanghai'
    assert datetime(2026, 10, 9, 12, tzinfo=zone).utcoffset().total_seconds() == 28800
    assert datetime(1988, 7, 1, 12, tzinfo=zone).utcoffset().total_seconds() == 32400
    assert datetime(1988, 1, 1, 12, tzinfo=zone).utcoffset().total_seconds() == 28800
    adopted = '2026-10-09T15:29:00Z'
    before = v2.business_window('2026-10-09T21:59:59Z', adopted)
    at = v2.business_window('2026-10-09T22:00:00Z', adopted)
    assert before['start'] == '2026-10-09T06:00:00+08:00'
    assert before['status'] == 'BEFORE_FIRST_FULL_WINDOW'
    assert at['start'] == '2026-10-10T06:00:00+08:00'
    assert at['end'] == '2026-10-11T06:00:00+08:00'
    assert at['status'] == 'ACTIVE_FULL_WINDOW'
    assert not any(name == 'tzdata' or name.startswith('tzdata.') for name in sys.modules)
    print(json.dumps({'status': 'PASS', 'zone_key': zone.key, 'TZPATH': list(zoneinfo.TZPATH),
        'site_enabled': not sys.flags.no_site, 'vendor_python_executed': False,
        'consumer_and_sampler_imported': True, 'historic_summer_seconds': 32400,
        'current_offset_seconds': 28800, 'before06': before, 'at06': at,
        'network_calls': 0, 'native_sampler_called': False}))


if __name__ == '__main__':
    main()
