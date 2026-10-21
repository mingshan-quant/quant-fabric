"""One versioned native CLI branch of the original typed finite transaction.

No alternate IO, issuer, admission, paths, resource defaults or replay route.
The original R4 adapter and original v3 arithmetic remain semantic authorities.
"""
from copy import deepcopy
from pathlib import PureWindowsPath
import hashlib
import json

MODE = 'typed-FT9-native-CLI-parent-capture-r19-v1'
LEGACY_MODE = 'typed-FT9-finite-backtesting-memory-r5'
PROFILE = 'freqtrade-2026.9-staged-v1'
STRATEGY_SHA = 'a5e72eeb88321305d953f3c36078cb0e865b81f927567de3ec9057e065ffc156'
STRATEGY_BYTES = 10128
RESERVE = 96 * 1024**2
PAYLOAD = 64 * 1024**2
MAX_FILES = 17  # original FT9 finite 16-file inventory plus one immutable config
MAX_STDOUT = 9 * 1024**2
MAX_STDERR = 256 * 1024


def need(ok, code):
    if not ok:
        raise ValueError('r19_native_cli:' + code)


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()


def selected(params):
    return type(params) is dict and params.get('D_ft_child_export') == MODE


def fixed_strategy(params, exact_r4):
    # The versioned original adapter accepts MODE explicitly after Source
    # review; no hidden mutation back to LEGACY_MODE is performed here.
    exact_r4.validate(params)
    preset = exact_r4.fixed_preset(params)
    need(selected(params), 'EXPLICIT_SELECTOR')
    raw = params.get('strategy_file_content')
    need(type(raw) is str, 'ORIGINAL_INLINE_SOURCE')
    raw = raw.encode()
    need(len(raw) == preset['strategy_bytes'] and hashlib.sha256(raw).hexdigest() == preset['strategy_sha256'],
         'ORIGINAL_FIXED_STRATEGY')
    need(params.get('pairs') == [preset['pair']] and params.get('timeframe') == '1h'
         and params.get('timerange') == '20250601-20260712', 'ORIGINAL_FIXED_SAMPLE')
    return raw


def forward_parent_plan(original, task):
    """Only an explicit file inventory changes; original byte limits persist."""
    need(selected(task.get('params')), 'EXPLICIT_SELECTOR')
    need(type(original) is dict and original.get('reservation_bytes') == RESERVE
         and original.get('payload_limit_bytes') == PAYLOAD
         and original.get('safety_margin_bytes') == RESERVE-PAYLOAD
         and original.get('max_created_directories') == 32
         and original.get('max_metadata_records') == 44
         and original.get('max_metadata_record_bytes') == 512*1024
         and original.get('authority') is False
         and original.get('requires_source_enforced_parent_effects') is True,
         'ORIGINAL_FINITE_PLAN_CHANGED')
    out = deepcopy(original)
    out['schema'] = 'typed_D_parent_effects_contract_r19_native_cli_v1'
    out['max_created_files'] = MAX_FILES
    out['effects'] += ['one_parent_counted_immutable_CLI_config',
                      'native_CLI_export_none_full_stats_to_original_capsule']
    return out


def cli_arguments(params, config_path):
    """No task supplied argv/path; config path comes from the occupied parent."""
    need(selected(params), 'EXPLICIT_SELECTOR')
    path = PureWindowsPath(config_path)
    need(type(config_path) is str and path.is_absolute() and path.drive.upper() == 'D:'
         and '..' not in path.parts and path.name == 'native-cli-config.json', 'COUNTED_D_CONFIG')
    return ['backtesting', '--config', config_path, '--cache', 'none', '--export', 'none',
            '--no-color']


def cli_config(original_config):
    out = deepcopy(original_config)
    need(type(out) is dict and out.get('export') == 'none'
         and out.get('backtest_cache') == 'none', 'FINITE_MEMORY_EXPORT_REQUIRED')
    need(not any(k in out for k in ('logfile', 'db_url', 'api_server', 'internals',
                                   'external_message_consumer', 'webhook')), 'DYNAMIC_CONFIG_WRITER')
    need(out.get('exchange', {}).get('name') == 'binanceusdm'
         and all(out['exchange'].get(k, '') == '' for k in ('key', 'secret', 'password', 'uid')),
         'CREDENTIALLESS_RESEARCH_CONFIG')
    # Original finite parent config uses runmode='backtest'; the native CLI
    # owns its RunMode enum. The original economic/path dimensions persist.
    out.pop('runmode', None)
    return out
