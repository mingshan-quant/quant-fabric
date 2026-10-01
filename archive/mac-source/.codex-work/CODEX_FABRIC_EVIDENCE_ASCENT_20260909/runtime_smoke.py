"""No tasks or economic records are created by this read-only smoke."""
import importlib.util
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path('/opt/quant-fabric')
SOURCE = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / '10_scripts'
sys.path.insert(0, str(ROOT / '10_scripts'))
def module(name):
    spec = importlib.util.spec_from_file_location(name, SOURCE / (name + '.py'))
    obj = importlib.util.module_from_spec(spec)
    sys.modules[name] = obj
    spec.loader.exec_module(obj)
    return obj

module('research_supply_starvation_detector')
autonomy = module('autonomy_sleep_wake')
controller = module('v81_information_gain_controller')
state = autonomy.evaluate_autonomy_state()
ready, worker = controller.worker_ready()
gate = json.loads((ROOT / '14_ledgers/level_gate_v2.json').read_text())
root = json.loads((ROOT / '00_root_seed/current_root_package.json').read_text())
print(json.dumps({
    'observed_at': datetime.now(timezone.utc).isoformat(), 'source': str(SOURCE),
    'no_dispatch': True, 'mode': state.get('mode'), 'reason': state.get('reason'),
    'worker_ready': ready, 'worker_version': worker.get('version'),
    'worker_blockers': worker.get('blockers'),
    'supply': state.get('research_supply'),
    'root_sha256': root.get('sha256'),
    'gates': {k: gate.get(k) for k in ('current_level', 'verified_positive', 'forward_candidate', 'live_small')},
    'services': {name: subprocess.run(['systemctl', 'is-active', name], capture_output=True, text=True).stdout.strip()
                 for name in ('cloud-hub-api.service', 'cloud-hub-api-tls.service',
                              'cloud-hub-worker-transport-mux.service', 'hermes-gateway-cloud-hub.service',
                              'quant-fabric-self-operating-daemon.service')},
}, indent=2))
