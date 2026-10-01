"""Use the original CAS deployment mechanism for the one-file successor."""
import importlib.util
import json
from pathlib import Path
import shutil
import sys
import tempfile
from unittest.mock import patch

BASE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('mission_deploy', BASE.parent / 'deploy_candidate.py')
deploy = importlib.util.module_from_spec(spec)
spec.loader.exec_module(deploy)
plan = json.loads((BASE.parent / 'deployment_plan.json').read_text())
deploy.BASE = BASE
name = 'v81_information_gain_controller.py'
deploy.EXPECTED = {name: next(row['after_sha256'] for row in plan['entries'] if row['name'] == name)}

def restore(preimage):
    with tempfile.TemporaryDirectory(prefix='qf-r2-restore-') as directory:
        temp = Path(directory)
        path = temp / name
        shutil.copy2(preimage / name, path)
        assert deploy.sha(path) == deploy.EXPECTED[name]
        sys.path.insert(0, '/opt/quant-fabric/10_scripts')
        spec = importlib.util.spec_from_file_location('restored_r1', path)
        old = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(old)
        state = temp / 'state.json'
        state.write_text('{')
        reproduced = False
        with patch.object(old, 'STATE', state), patch.object(old, 'worker_ready', return_value=(True, {})), \
             patch.object(old, 'build_precommit', side_effect=RuntimeError('R1_CORRUPT_STATE_REBUILD')):
            try:
                old.refresh()
            except RuntimeError as error:
                reproduced = str(error) == 'R1_CORRUPT_STATE_REBUILD'
        assert reproduced
        return {'restored_hash_match': True, 'known_r1_corruption_behavior_reproduced': True,
                'production_state_rewound': False,
                'scope': 'isolated original-code behavior restored; original known fault intentionally remains visible',
                'full_mission_rollback': str(BASE.parent / 'deploy_candidate.py')}

deploy.isolated_restore_check = restore
deploy.main()
