"""Observe actual cold config import/read without printing configuration values."""
import hashlib
import json
import os
from pathlib import Path
import sys

ROOT = Path('/opt/quant-fabric')
home = ROOT / '09_configs/hermes'
installation = ROOT / '06_services/hermes/hermes-agent'
reads = []


def audit(event, args):
    if event == 'open' and isinstance(args[0], (str, bytes, os.PathLike)):
        path = Path(os.fsdecode(args[0])).resolve()
        if path.suffix in ('.yaml', '.yml'):
            reads.append({'path': str(path), 'mode': args[1], 'flags': args[2]})


sys.addaudithook(audit)
os.environ['HERMES_HOME'] = str(home)
sys.path.insert(0, str(installation))
from hermes_cli import config

cache_before = str(config.get_config_path()) in config._LOAD_CONFIG_CACHE
imports = list(reads)
reads.clear()
value = config.load_config_readonly()
getter_reads = list(reads)
result = {
    'schema': 'quant-fabric/installed-getter-observation/1',
    'actual_module': str(Path(config.__file__).resolve()),
    'module_sha256': hashlib.sha256(Path(config.__file__).read_bytes()).hexdigest(),
    'actual_config_path': str(config.get_config_path()),
    'config_sha256': hashlib.sha256((home / 'config.yaml').read_bytes()).hexdigest(),
    'getter_return_type': type(value).__name__,
    'cache_present_after_import_before_getter': cache_before,
    'yaml_opens_during_import': imports,
    'yaml_opens_during_getter': getter_reads,
    'provider_calls': 0, 'credential_values_exported': False,
    'production_adoption_or_signature': False}
print(json.dumps(result))
