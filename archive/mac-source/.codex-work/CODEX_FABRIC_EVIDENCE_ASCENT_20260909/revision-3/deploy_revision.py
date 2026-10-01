"""Reuse the mission CAS deployer; source-only change, no mutable history rollback."""
import importlib.util
from datetime import datetime, timezone
from pathlib import Path
import shutil
import sys
import tempfile

BASE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('mission_deploy', BASE.parent / 'deploy_candidate.py')
deploy = importlib.util.module_from_spec(spec)
spec.loader.exec_module(deploy)
deploy.BASE = BASE
name = 'v7_market_opportunity_engine.py'
deploy.EXPECTED = {name: 'fa81bc6e6564852aa49b6353ab2c1fd1fd67ce49f60d8aadd46b644b44a49edd'}


def restore(preimage):
    with tempfile.TemporaryDirectory(prefix='qf-r3-restore-') as directory:
        path = Path(directory) / name
        shutil.copy2(preimage / name, path)
        assert deploy.sha(path) == deploy.EXPECTED[name]
        sys.path.insert(0, '/opt/quant-fabric/10_scripts')
        spec = importlib.util.spec_from_file_location('restored_r3_baseline', path)
        old = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(old)
        now = datetime(2026, 9, 9, 0, 0, tzinfo=timezone.utc)
        hour = 3600000
        end = int(now.timestamp() * 1000)
        rows = [{'pair': 'BNB/USDT:USDT', 'metric': 'basis', 'timestamp_ms': end - n * hour}
                for n in list(range(31 * 24, 90 * 24)) + [1]]
        stream = old.microstructure_streams(rows, now)[old.microstructure_stream_key('BNB/USDT:USDT', 'basis')]
        assert stream['coverage_ratio'] == 1.0 and stream['research_input_ready'] is True
        return {'restored_hash_match': True, 'restored_known_coverage_bug_reproduced': True,
                'scope': 'isolated functional restore, not a production rollback or OS reboot',
                'network_requests': 0, 'history_modified': False,
                'limitation': 'rollback retains original stale-cursor and coverage defects'}


deploy.isolated_restore_check = restore
deploy.main()
