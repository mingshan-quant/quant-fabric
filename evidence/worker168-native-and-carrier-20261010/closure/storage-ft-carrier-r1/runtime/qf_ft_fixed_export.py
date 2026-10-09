"""One fixed BTC/1h export boundary, not a task/claim or storage-admission owner.

The original parent must call only after its claim, source and D reservation
checks. This module does not launch FT, accept economics, refund or retry.
"""
import hashlib
import io
import json
import os
from pathlib import Path
import re
import types
import zipfile

from qf_d_storage.checkpoint import plain

MIB = 1024 * 1024
ZIP_LIMIT = 32 * MIB
MEMBER_LIMIT = 32 * MIB
META_LIMIT = MIB
SMALL_LIMIT = 4096
STRATEGY_SHA = 'f333d4adba61dab8b8a3572ad988d4049e9adbe2e58268eb03bf1dedda986b89'
STRATEGY_BYTES = 10714
STRATEGY_NAME = 'QFDevelopmentefb52f726f8a56661c23e6e9'
ENGINE_PINS = {
    'optimize/optimize_reports/bt_storage.py': '1188cb6d128fbeb8b20c7b735bb7de6f8235872030c9eae466f9fe3536f40e18',
    'optimize/backtesting.py': '2420410f96451cb993a7b475e9f7a4232d89480185cc25c59da8883551be6384',
    'optimize/backtest_caching.py': 'c4df81ed9ff785d20d73847942cec8f32b2aeb4e8b36e33a1fd11154eeb1078d',
    'misc.py': '71e307111720704f2736ac24fcfae32870131cfcbc99499cfdf7f7779eaca21b',
    '__init__.py': 'a7dcde20fc68390fe688232022d6b2c18cb29de3a0f5e6748bf4ba2a3e17e457',
}
COMPONENTS = {
    'ohlcv': (9984, 586272, '0bf3b00e2905db4db6e3060b1ab77901194974acf4d24d75350bd2ee2af6e57f'),
    'mark': (9984, 670536, '45607443897aadc7a5c98f28e831c25ab2584d98517fc4c0d86c9c037c389091'),
    'funding': (1248, 51993, 'b7f6471034fe145bada1b1220739ad7602d597217b93a9897488b9d964ae43a8'),
}


class Held(ValueError):
    pass


def require(ok, code):
    if not ok:
        raise Held(code)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def encoded(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=True,
                      allow_nan=False).encode()


class LimitedBytes(io.BytesIO):
    def __init__(self, limit):
        super().__init__()
        self.limit = limit

    def write(self, data):
        require(self.tell() + len(data) <= self.limit, 'EXPORT_BYTE_LIMIT')
        return super().write(data)

    def seek(self, offset, whence=0):
        position = offset if whence == 0 else (self.tell() if whence == 1 else len(self.getbuffer())) + offset
        require(0 <= position <= self.limit, 'EXPORT_SEEK_LIMIT')
        return super().seek(offset, whence)

    def truncate(self, size=None):
        require(0 <= (self.tell() if size is None else size) <= self.limit, 'EXPORT_BYTE_LIMIT')
        return super().truncate(size)


class LimitedText(io.StringIO):
    def __init__(self, limit):
        super().__init__()
        self.limit, self.used = limit, 0

    def write(self, text):
        require(self.tell() == len(self.getvalue()), 'EXPORT_TEXT_NOT_APPEND')
        count = len(text.encode('utf-8'))
        require(self.used + count <= self.limit, 'EXPORT_BYTE_LIMIT')
        result = super().write(text)
        self.used += count
        return result


def fixed_request(task, manifest_raw, expected_input_sha256):
    p = task['params']
    intent = {'task_type': str(task['task_type']).lower().replace('-', '_'), 'params': p}
    require(sha(encoded(intent)) == expected_input_sha256, 'INPUT_IDENTITY_CHANGED')
    require(intent['task_type'] in {'freqtrade_min_backtest', 'freqtrade_structured_backtest', 'structured_backtest'}, 'TASK_SCOPE')
    require(all(p.get(k) is True for k in ('research_only', 'live_forbidden', 'dry_run_forbidden')), 'TASK_SCOPE')
    require(p.get('freqtrade_version') == '2026.8' and p.get('pair') == 'BTC/USDT:USDT'
            and p.get('pairs') == ['BTC/USDT:USDT'] and p.get('timeframe') == '1h'
            and p.get('timerange') == '20250601-20260712' and p.get('max_open_trades') == 1
            and p.get('backtest_cache_policy') == 'none' and p.get('auto_download_missing_data') is False
            and p.get('feature_sidecars') == [], 'FIXED_MARKET_SCOPE')
    require(p.get('strategy_class') == p.get('strategy') == STRATEGY_NAME
            and p.get('strategy_file_name') == STRATEGY_NAME + '.py'
            and p.get('strategy_file_sha256') == p.get('strategy_artifact_sha256') == STRATEGY_SHA,
            'FIXED_STRATEGY_IDENTITY')
    require(sha(p['strategy_file_content'].encode()) == STRATEGY_SHA, 'FIXED_STRATEGY_BYTES')
    spec = p['research_input_artifact']
    require(len(manifest_raw) <= 65536 and sha(manifest_raw) == spec['manifest_sha256'], 'INPUT_MANIFEST_CHANGED')
    manifest = json.loads(manifest_raw)
    require(manifest['research_identity'] == spec['research_identity'], 'INPUT_RESEARCH_IDENTITY')
    identity_keys = ('candidate_id', 'strategy_artifact_sha256', 'strategy_contract_sha256',
                     'execution_contract_sha256', 'pair', 'pairs', 'timeframe', 'timerange')
    identity = {key: p[key] for key in identity_keys}
    require(spec['research_identity'] == identity and sha(encoded(identity)) == spec['research_identity_sha256'],
            'INPUT_RESEARCH_IDENTITY')
    actual = {x['component']: (x['row_count'], x['byte_size'], x['sha256']) for x in manifest['components']}
    require(len(manifest['components']) == 3 and actual == COMPONENTS, 'FIXED_INPUT_COMPONENTS')
    require(re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{1,160}', task['task_id']) is not None, 'TASK_ID')
    return {'task_id': task['task_id'], 'input_sha256': expected_input_sha256}


def data_file_bound(allocation_unit=None):
    # File data only. Directory/MFT/old-risk and the rest of Worker stay UNKNOWN.
    limits = [ZIP_LIMIT, META_LIMIT, SMALL_LIMIT, SMALL_LIMIT, SMALL_LIMIT]
    result = {'files': 5, 'logical_bytes': sum(limits), 'allocated_file_data_bytes': None,
              'directory_metadata_bytes': None, 'whole_task_bound': None, 'admission': False}
    if allocation_unit is not None:
        require(type(allocation_unit) is int and 512 <= allocation_unit <= 2**21
                and allocation_unit & (allocation_unit - 1) == 0, 'ALLOCATION_UNIT')
        result['allocated_file_data_bytes'] = sum(
            ((n + allocation_unit - 1) // allocation_unit) * allocation_unit for n in limits)
    return result


class FixedExport:
    def __init__(self, task, manifest_raw, expected_input_sha256, export_root, strategy_file):
        self.identity = fixed_request(task, manifest_raw, expected_input_sha256)
        self.root, self.strategy_file = Path(export_root), Path(strategy_file)
        plain(self.root); plain(self.strategy_file)
        require(self.root.is_dir() and self.strategy_file.is_file(), 'OWNED_PATH_REQUIRED')
        require(self.strategy_file.name == STRATEGY_NAME + '.py', 'STRATEGY_BASENAME')
        self._strategy()
        self.attempted = False

    def _strategy(self):
        plain(self.strategy_file)
        require(self.strategy_file.stat().st_size == STRATEGY_BYTES, 'STRATEGY_FILE_SIZE')
        with self.strategy_file.open('rb') as f:
            raw = f.read(STRATEGY_BYTES + 1)
        require(sha(raw) == STRATEGY_SHA, 'STRATEGY_FILE_CHANGED')
        require(not os.path.lexists(self.strategy_file.with_suffix('.json')), 'STRATEGY_PARAMETER_FILE_UNSELECTED')

    def _create(self, path, raw, limit):
        require(path.parent == self.root and len(raw) <= limit, 'EXPORT_PATH_OR_LIMIT')
        plain(path)
        # No replace/unlink: a failed write remains owned by this attempt.
        with path.open('xb') as f:
            require(f.write(raw) == len(raw), 'EXPORT_SHORT_WRITE')
            f.flush()
            os.fsync(f.fileno())

    def run(self, original, config, stats, dtappendix, **kwargs):
        require(not self.attempted, 'EXPORT_NO_AUTOMATIC_REPLAY')
        self.attempted = True
        require(config.get('export') == 'trades' and config.get('backtest_cache') == 'none', 'EXPORT_OR_CACHE_SCOPE')
        require(config.get('strategy') == STRATEGY_NAME and config.get('timeframe') == '1h'
                and config.get('timerange') == '20250601-20260712'
                and config.get('max_open_trades') == 1
                and config.get('exchange', {}).get('pair_whitelist') == ['BTC/USDT:USDT']
                and not config.get('timeframe_detail') and not config.get('freqai', {}).get('enabled')
                and config.get('strategy_list', [STRATEGY_NAME]) == [STRATEGY_NAME], 'RESOLVED_ENGINE_SCOPE')
        require(re.fullmatch(r'\d{4}-\d{2}-\d{2}_\d{2}-\d{2}-\d{2}', dtappendix) is not None, 'EXPORT_APPENDIX')
        require(kwargs.get('strategy_files') == {STRATEGY_NAME: str(self.strategy_file)}, 'STRATEGY_FILES_SCOPE')
        require(set(stats['strategy']) == {STRATEGY_NAME}, 'STRATEGY_STATS_SCOPE')
        require(set((kwargs.get('wallet_summary') or {})) <= {STRATEGY_NAME}, 'WALLET_SCOPE')
        self._strategy()
        generate = original.__globals__['_generate_filename']
        archive = generate(Path(config['exportdirectory']), dtappendix, '.zip')
        base = generate(Path(config['exportdirectory']), dtappendix, '')
        json_name = generate(Path(config['exportdirectory']), dtappendix, '.json')
        metadata = original.__globals__['get_backtest_metadata_filename'](json_name)
        latest = archive.parent / original.__globals__['LAST_BT_RESULT_FN']
        require(all(x.parent == self.root for x in (archive, metadata, latest)), 'EXPORT_ROOT_CHANGED')
        allowed = {json_name.name, base.stem+'_config.json', base.stem+'_'+STRATEGY_NAME+'.py',
                   base.stem+'_market_change.feather', base.stem+'_'+STRATEGY_NAME+'_wallet.feather'}
        expected_files = {archive: ZIP_LIMIT, metadata: META_LIMIT, latest: SMALL_LIMIT}
        require(len(expected_files) == 3, 'EXPORT_NAME_COLLISION')
        captured = {}
        original_dump = original.__globals__['dump_json_to_file']

        def capture_json(path, value, is_zip=False, log=True):
            path = Path(path)
            require(not is_zip and path in (metadata, latest) and path not in captured, 'UNEXPECTED_JSON_FILE')
            buf = LimitedText(expected_files[path]); original_dump(buf, value)
            captured[path] = buf.getvalue().encode('utf-8')

        class Archive:
            def __init__(inner, path, mode, compression):
                require(Path(path) == archive and mode == 'w' and compression == zipfile.ZIP_DEFLATED,
                        'ARCHIVE_SCOPE')
                inner.buffer = LimitedBytes(ZIP_LIMIT)
                inner.zip = zipfile.ZipFile(inner.buffer, mode, compression)
                inner.names = set()
            def __enter__(inner): return inner
            def writestr(inner, name, data):
                require(name in allowed and name not in inner.names, 'ZIP_MEMBER_SCOPE')
                raw = data.encode('utf-8') if isinstance(data, str) else data
                require(len(raw) <= MEMBER_LIMIT, 'EXPORT_BYTE_LIMIT')
                if name.endswith('.py'): require(sha(raw) == STRATEGY_SHA, 'ZIP_STRATEGY_CHANGED')
                inner.names.add(name); inner.zip.writestr(name, raw)
            def __exit__(inner, kind, value, traceback):
                try: inner.zip.close()
                finally:
                    if kind is None: captured[archive] = inner.buffer.getvalue()
                return False

        intent = self.root/'.qf-fixed-export.intent'
        receipt = self.root/'.qf-fixed-export.result'
        try:
            self._create(intent, encoded({'schema': 'fixed_export_attempt_v1', **self.identity,
                'automatic_retry': False}), SMALL_LIMIT)
        except FileExistsError:
            raise Held('EXPORT_NO_AUTOMATIC_REPLAY') from None
        try:
            require(not any(os.path.lexists(p) for p in expected_files), 'EXPORT_PREEXISTING_NO_REPLAY')
            scope = dict(original.__globals__)
            scope.update(ZipFile=Archive, BytesIO=lambda: LimitedBytes(MEMBER_LIMIT),
                         StringIO=lambda: LimitedText(MEMBER_LIMIT), file_dump_json=capture_json)
            # Exact original function body and serializer; only its I/O objects differ.
            clone = types.FunctionType(original.__code__, scope, original.__name__, original.__defaults__, original.__closure__)
            clone.__kwdefaults__ = original.__kwdefaults__
            result = clone(config, stats, dtappendix, **kwargs)
            require(result == archive and set(captured) == set(expected_files), 'EXPORT_CLOSURE')
            self._strategy()
            for path in (metadata, archive, latest):
                self._create(path, captured[path], expected_files[path])
            self._create(receipt, encoded({'status': 'EXPORT_CAPTURE_COMPLETE_NOT_ACCEPTANCE',
                **self.identity, 'files': [{'name': p.name, 'bytes': len(raw), 'sha256': sha(raw)}
                                          for p, raw in captured.items()]}), SMALL_LIMIT)
            return result
        except Exception as error:
            code = str(error) if type(error) is Held else 'EXPORT_IO_OR_SERIALIZER_FAILURE'
            # Only static internal codes; never exception text or original config/data.
            if not re.fullmatch(r'[A-Z_]+', code): code = 'EXPORT_IO_OR_SERIALIZER_FAILURE'
            if not os.path.lexists(receipt):
                self._create(receipt, encoded({'status': 'EXPORT_HELD_OR_PARTIAL', **self.identity,
                    'code': code, 'complete_result_preserved': False, 'automatic_retry': False,
                    'risk_released': False}), SMALL_LIMIT)
            raise Held(code) from None


def install(backtesting, storage, boundary):
    """Explicit child-only hook. Caller retains original claim/reservation custody."""
    root = Path(storage.__file__).parents[2]
    for name, expected in ENGINE_PINS.items():
        require(sha((root/name).read_bytes()) == expected, 'ENGINE_SOURCE_PIN_CHANGED')
    original = storage.store_backtest_results
    require(backtesting.store_backtest_results is original, 'EXPORT_HOOK_ALREADY_CHANGED')
    backtesting.store_backtest_results = lambda *a, **kw: boundary.run(original, *a, **kw)
    return original
