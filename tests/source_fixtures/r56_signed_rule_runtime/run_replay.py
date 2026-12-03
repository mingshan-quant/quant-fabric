"""Replay two originally signed rules through Freqtrade 2026.11 without an exchange."""
from argparse import ArgumentParser
from contextlib import closing
from datetime import datetime, timedelta
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace
import base64
import importlib.util
import json
import sqlite3
import subprocess
import sys
import tarfile
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
import freqtrade
import pandas as pd
from freqtrade.enums import RunMode, TradingMode
from freqtrade.resolvers import StrategyResolver

from executor.intake_v1 import validate_contents
from producer.contract_v1 import ContractError, identity_hash, utc, validate_manifest, verify

def select(database, writer_run, target, *, now):
    """Keep the current usable projection on bad input; leave the native book alone.

    Package/receipt authentication belongs to the caller. This transaction uses
    its projection, with the original writer's scope as the row key.
    """
    with closing(sqlite3.connect(database)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        row = db.execute('SELECT state FROM rule_selection WHERE writer_run=?', (writer_run,)).fetchone()
        if row is None:
            raise ValueError('original_writer_required')
        state = json.loads(row[0])
        if state['scope'] != writer_run or target['scope'] != writer_run:
            raise ValueError('writer_scope_changed')
        if target['expires_at'] <= now:
            return 'EXPIRED', state
        prior = state['target']
        if (prior is not None and target['revision'] > prior['revision']
                and target['as_of'] < prior['as_of']):
            return 'OUT_OF_ORDER_AS_OF', state
        status, selected = ownership.adopt(state, target, now=now)
        if status == 'ACCEPTED':
            db.execute('UPDATE rule_selection SET state=? WHERE writer_run=?',
                       (json.dumps(selected), writer_run))
        return status, selected

def pinned(path, expected):
    raw = path.read_bytes()
    if sha256(raw).hexdigest() != expected:
        raise ValueError(f'fixture_hash_mismatch: {path.name}')
    return raw


if not __debug__:
    raise RuntimeError('replay requires Python assertions enabled')

parser = ArgumentParser(description=__doc__)
parser.add_argument('originals', type=Path, help='read-only Hub signature and admission export')
parser.add_argument('held_fixture', type=Path, help='sanitized R2327 held-position fixture directory')
parser.add_argument('ownership_source', type=Path, help='held_rule_adoption.py from frozen PR #1056 head')
parser.add_argument('--resume-state', type=Path, help='reopen only the isolated selection database')
args = parser.parse_args()
ownership_sha = 'bdb636859a9cc40537b6a9224318f9ffd9bf7aeb20f9939ec3c8425b0af13cbd'
spec = importlib.util.spec_from_file_location('frozen_held_rule_adoption', args.ownership_source)
ownership = importlib.util.module_from_spec(spec)
raw_ownership = pinned(args.ownership_source, ownership_sha)
exec(compile(raw_ownership, str(args.ownership_source), 'exec'), vars(ownership))
bundle_path = args.originals
bundle_sha = '3507d9b7e2d5b18b328a7aee3a3405454846ea02aba0b590dbff7c6509ffe68b'
bundle = json.loads(pinned(bundle_path, bundle_sha))
held_pin = 'e5f5b40f9064036f5da0838dcb1d541210b00116c4419127ca68557af0fe7806'
positions = json.loads(pinned(args.held_fixture / 'inputs.json', held_pin))
sdk = json.loads(pinned(args.held_fixture / 'export.json',
    'f84cb9eb85995e58001b925ff5be0eb5399974221083585285ee70d504931df9'))['sdk_sha256']
for module, name in (
    ('freqtrade.freqtradebot', 'freqtradebot.py'),
    ('freqtrade.strategy.interface', 'strategy/interface.py'),
    ('freqtrade.persistence.trade_model', 'persistence/trade_model.py'),
):
    assert sha256(Path(importlib.import_module(module).__file__).read_bytes()).hexdigest() == sdk[name]
assert freqtrade.__version__ == '2026.11'
assert bundle['writes'] == 0
a, b = (bundle['rules'][prefix] for prefix in ('49a1aa26', '5143f12b'))
now = datetime.fromisoformat(bundle['at'])
# This fingerprint comes from the Hub Intake registry read, independent of
# the signed strategy code. A matching key inside two JSON rows is insufficient.
producer_key_sha = '8b46835a83326833b60c823c45de4ae98dfc9b1acb751cf8189111208256333d'
assert a['public_key'] == b['public_key']
assert sha256(bytes.fromhex(a['public_key'])).hexdigest() == producer_key_sha
assert b['package'] == '5143f12beefef1c71f8b73075b121dffc18f5226b33022e7db807c8cadfbbf1a'
assert a['manifest']['producer_id'] == b['manifest']['producer_id'] == 'research-01'
assert a['run'] == positions['binding']['run_id']
assert a['package'] == positions['binding']['package_sha256']
assert a['state'] == 'RUNNING' and b['state'] == 'PREPARED'
assert b['prepared_proof'] == '12c2e66178057a86a0b4f77ca9e06e460284ce6dc2337f5cd6e2a265b8ee164e'
assert a['class_name'] != b['class_name'] and len(a['pairs']) == 30 and a['pairs'] == b['pairs']
pairs = a['pairs']
assert len({trade['pair'] for trade in positions['trades']}) == 3


def verify_source(item, at, *, files=None):
    manifest = item['manifest']
    validate_manifest(manifest, now=at)
    verify(manifest, a['public_key'])
    assert identity_hash(manifest) == item['package']
    if files is None:
        files = {name: base64.b64decode(raw, validate=True)
                 for name, raw in item['original_files'].items()}
    validate_contents(manifest, files)
    assert item['class_name'] == manifest['strategy_class']
    signed_config = json.loads(files['config_fragment.json'])
    assert signed_config['pairs'] == pairs and signed_config['timeframe'] == '1h'
    assert signed_config['trading_mode'] == 'futures'
    assert json.loads(files['params.json']) == {}
    assert sha256(files['strategy.py']).hexdigest() == manifest['files']['strategy.py']['sha256']
    return files


candles_path = args.held_fixture / 'public_candles.tar'
pinned(candles_path, 'c5ab7953aa4f98d3a4bca3e314ba936f2bd20410adfbc3cb84afc3cf77d89d4f')
with tarfile.open(candles_path) as candles:
    frames = {}
    for pair in pairs:
        member = 'futures/' + pair.replace('/', '_').replace(':', '_') + '-1h-futures.json'
        with candles.extractfile(member) as item:
            frame = pd.DataFrame(json.load(item), columns=('date', 'open', 'high', 'low', 'close', 'volume'))
        frame['date'] = pd.to_datetime(frame['date'], unit='ms', utc=True)
        assert frame['date'].is_unique and frame['date'].is_monotonic_increasing
        frames[pair] = frame

with tempfile.TemporaryDirectory() as scratch:
    home = Path(scratch)

    def load_original(item):
        file = home / (item['class_name'] + '.py')
        file.write_bytes(verify_source(item, now)['strategy.py'])
        config = {
            'strategy': item['class_name'], 'strategy_path': str(home), 'user_data_dir': home,
            'runmode': RunMode.BACKTEST, 'trading_mode': TradingMode.FUTURES,
            'exchange': {'pair_whitelist': pairs}, 'dry_run': True,
        }
        strategy = StrategyResolver.load_strategy(config)
        assert Path(strategy.__file__).read_bytes() == file.read_bytes()
        assert type(strategy).__name__ == item['manifest']['strategy_class'] and strategy.timeframe == '1h'
        strategy.dp = SimpleNamespace(get_pair_dataframe=lambda pair, **kwargs: frames[pair].copy())
        strategy.bot_start()
        return strategy

    old = load_original(a)
    def original_trades():
        held = []
        for trade in positions['trades']:
            # The export removes venue IDs and tags. Use surrogate IDs only
            # for ownership replay; they cannot serve as evidence of venue orders.
            birth = [f"fixture-entry-{trade['id']}"]
            held.append(dict(trade, run_id=a['run'], package_sha256=a['package'], is_open=True,
                             is_short=bool(trade['is_short']), timeframe=old.timeframe,
                             enter_tag=None, birth_entry_order_ids=birth, entry_order_ids=birth))
        return held

    held = original_trades()
    if args.resume_state:
        with closing(sqlite3.connect(args.resume_state.as_uri() + '?mode=ro', uri=True)) as db:
            [(writer, saved)] = db.execute('SELECT writer_run, state FROM rule_selection')
        assert writer == a['run']
        # The loaded original is verified at its protected receipt clock for exits.
        # Both entry packages are expired at this independent process's replay clock.
        state = json.loads(saved)
        view = ownership.execution_view(state, held, now=utc(b['manifest']['expires_at']).timestamp())
        assert state['target']['revision'] == 2 and not view['entries']
        assert len(view['exits']) == 3
        for route, trade in zip(view['exits'], held, strict=True):
            def original_exit(rule, original):
                assert original is trade and rule['rule_id'] == a['package']
                pair = original['pair']
                meta = {'pair': pair}
                frame = old.advise_indicators(frames[pair].copy(), meta)
                return old.advise_exit(old.advise_entry(frame, meta), meta)

            assert not ownership.dispatch_exit(route, trade, original_exit=original_exit).empty
        print(json.dumps({'revision': state['target']['revision'], 'original_exit_callbacks': len(view['exits'])}))
        sys.exit()

    new = load_original(b)

    def calculate(strategy):
        result = {}
        for pair, frame in frames.items():
            metadata = {'pair': pair}
            analyzed = strategy.advise_indicators(frame.copy(), metadata)
            entries = strategy.advise_entry(analyzed, metadata)
            result[pair] = strategy.advise_exit(entries, metadata)
        return result

    old_rows, new_rows = calculate(old), calculate(new)
    decisions = ('enter_long', 'enter_short', 'exit_long', 'exit_short')
    warmup = max(old.startup_candle_count, new.startup_candle_count)
    compared = sum(len(frame) - warmup for frame in old_rows.values())
    conflicts = {column: sum(int(old_rows[pair][column].iloc[warmup:].fillna(0).ne(
        new_rows[pair][column].iloc[warmup:].fillna(0)).sum()) for pair in pairs) for column in decisions}
    assert all(count > 0 for count in conflicts.values()), conflicts

    # The original package identity remains the writer in the isolated checkpoint.
    # Revisions below are replay-only projection metadata, never signed as a new package.
    policy = {'kind': 'NET_TARGET_DELTA', 'policy_sha256': 'a' * 64}

    def make_target(item, strategy, revision, as_of=now - timedelta(seconds=2), expires=None):
        manifest = item['manifest']
        rule = {
            'rule_id': item['package'], 'source_sha256': manifest['files']['strategy.py']['sha256'],
            'parameters': {}, 'pairs': pairs, 'timeframe': strategy.timeframe,
            'startup_candles': strategy.startup_candle_count,
            'starts_at': utc(manifest['generated_at']).timestamp(),
            'expires_at': utc(manifest['expires_at']).timestamp(),
        }
        return {
            'scope': a['run'], 'complete': True, 'revision': revision, 'as_of': as_of.timestamp(),
            'expires_at': (expires or utc(manifest['expires_at'])).timestamp(),
            'legacy_exit_policy': 'ORIGINAL_RULE', 'quantities': {}, 'target_rules_policy': policy,
            'rules': [{'rule': rule, 'state': 'ACTIVE'}],
        }

    incoming = make_target(b, new, 2)
    prior = make_target(a, old, 1)
    expired = make_target(b, new, 3, as_of=now - timedelta(seconds=2), expires=now - timedelta(seconds=1))

    selection = home / 'rule-selection.sqlite'
    original_rule = prior['rules'][0]['rule']
    state = ownership.new_state(a['run'])
    for original in held:
        state = ownership.bind_original_trade(state, original, original_rule, original_binding_sha256=held_pin)
    with sqlite3.connect(selection) as db:
        db.execute('CREATE TABLE rule_selection (writer_run TEXT PRIMARY KEY, state TEXT NOT NULL)')
        db.execute('INSERT INTO rule_selection VALUES (?, ?)', (a['run'], json.dumps(state)))
    assert select(selection, a['run'], prior, now=now.timestamp())[0] == 'ACCEPTED'
    status, state = select(selection, a['run'], incoming, now=now.timestamp())
    assert status == 'ACCEPTED'

    with sqlite3.connect(selection) as db:
        [(writer, saved)] = db.execute('SELECT writer_run, state FROM rule_selection')
    assert writer == a['run'] and json.loads(saved) == state
    assert state['target'] == incoming
    stale, stale_state = select(selection, writer, prior, now=now.timestamp())
    duplicate, duplicate_state = select(selection, writer, incoming, now=now.timestamp())
    future, future_state = select(selection, writer,
                                  make_target(b, new, 3, as_of=now + timedelta(seconds=3)),
                                  now=now.timestamp())
    expiry, expiry_state = select(selection, writer, expired, now=now.timestamp())
    conflict, conflict_state = select(selection, writer, dict(incoming, quantities={pairs[0]: '0'}),
                                      now=now.timestamp())
    older_clock, older_clock_state = select(
        selection, writer, make_target(b, new, 3, as_of=now - timedelta(seconds=3)), now=now.timestamp())
    assert conflict == 'CONFLICT' and conflict_state == state
    assert older_clock == 'OUT_OF_ORDER_AS_OF' and older_clock_state == state
    for writer_key, target, expected in (
        ('other-writer', incoming, 'original_writer_required'),
        (writer, dict(incoming, scope='other-writer'), 'writer_scope_changed'),
    ):
        try:
            select(selection, writer_key, target, now=now.timestamp())
        except ValueError as error:
            assert str(error) == expected
        else:
            raise AssertionError(expected)
    assert stale == 'STALE' and stale_state == state
    assert duplicate == 'DUPLICATE' and duplicate_state == state
    assert future == 'FUTURE' and future_state == state
    assert expiry == 'EXPIRED' and expiry_state == state
    with sqlite3.connect(selection) as db:
        assert db.execute('SELECT state FROM rule_selection').fetchone()[0] == saved
    view = ownership.execution_view(expiry_state, held, now=now.timestamp())
    assert len(view['exits']) == 3 and all(r['rule'] == original_rule for r in view['exits'])
    assert len(view['entries']) == 1 and view['entries'][0]['rule']['rule_id'] == b['package']
    assert set(view['entries'][0]['pairs']) == set(pairs) - {t['pair'] for t in held}
    for route, trade in zip(view['exits'], held, strict=True):
        def original_exit(rule, original):
            assert original is trade and rule['rule_id'] == a['package']
            return old_rows[original['pair']]

        routed = ownership.dispatch_exit(route, trade, original_exit=original_exit)
        assert routed is old_rows[trade['pair']]
    assert len(view['data_requests']) == 30
    assert all(x['startup_candles'] == warmup for x in view['data_requests'])
    after_a_expiry = ownership.execution_view(state, held, now=utc(a['manifest']['expires_at']).timestamp())
    assert len(after_a_expiry['exits']) == 3 and len(after_a_expiry['entries']) == 1
    after_b_expiry = ownership.execution_view(state, held, now=utc(b['manifest']['expires_at']).timestamp())
    assert len(after_b_expiry['exits']) == 3 and not after_b_expiry['entries']
    resumed = json.loads(subprocess.check_output([
        sys.executable, '-B', __file__, str(args.originals), str(args.held_fixture),
        str(args.ownership_source), '--resume-state', str(selection),
    ], timeout=90))
    assert resumed == {'revision': 2, 'original_exit_callbacks': 3}

    def expect_rejected(action):
        try:
            action()
        except ContractError as error:
            return str(error)
        raise AssertionError('signed original was accepted outside its contract')

    package_expiry = expect_rejected(lambda: verify_source(b, utc(b['manifest']['expires_at'])))
    raw = verify_source(b, now)
    tampered = expect_rejected(lambda: verify_source(b, now, files=raw | {'strategy.py': raw['strategy.py'] + b'\n'}))

    old_held = {trade['pair'] for trade in positions['trades']}
    old_exits_differ = 0
    for trade in positions['trades']:
        pair = trade['pair']
        column = 'exit_short' if trade['is_short'] else 'exit_long'
        old_exits_differ += int(old_rows[pair][column].iloc[warmup:].fillna(0).ne(new_rows[pair][column].iloc[warmup:].fillna(0)).sum())
    assert old_exits_differ > 0

print(json.dumps({
    'originals_sha256': sha256(bundle_path.read_bytes()).hexdigest(),
    'ownership_source_sha256': ownership_sha,
    'producer_key_sha256': producer_key_sha,
    'revision_and_scope_authority': 'ISOLATED_FIXTURE_ONLY',
    'engine': freqtrade.__version__, 'writer_run': writer, 'new_rule': b['package'],
    'public_pair_candles_after_warmup': compared, 'field_differences_between_A_and_B': conflicts,
    'differences_on_original_held_exit_side': old_exits_differ,
    'old_hold_count': len(old_held), 'persisted_restart_revision': resumed['revision'],
    'original_exit_callbacks': len(view['exits']),
    'out_of_order': stale, 'out_of_order_as_of': older_clock, 'conflicting_revision': conflict, 'duplicate': duplicate, 'future': future, 'signed_expiry': package_expiry,
    'tampered_content': tampered, 'expired_higher_projection': expiry,
    'expired_higher_changes_isolated_consumer_selection': expiry_state != state,
    'old_exit_routes_after_both_expire': len(after_b_expiry['exits']),
    'new_eligible_pair_routes': len(view['entries'][0]['pairs']),
    'full_universe_data_requests': len(view['data_requests']),
    'separate_process_exit_callbacks_after_expiry': resumed['original_exit_callbacks'],
    'trade_execution': 'NOT_EXERCISED',
}, sort_keys=True))
