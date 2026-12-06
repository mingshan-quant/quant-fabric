"""Original commission validator and immutable research quote bindings."""
import base64
import hashlib
import json
import sys
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'core/producer')]
import research_fee_snapshot as fee
import supply_core as core


def raw_quote(second='0.0005'):
    rows = []
    for symbol, value in [('ETHUSDT', '0.0005'), ('BNBUSDT', second)]:
        raw = json.dumps(dict(symbol=symbol, makerCommissionRate='0.0002',
                              takerCommissionRate=value), sort_keys=True).encode()
        rows.append(dict(body_base64=base64.b64encode(raw).decode(), bytes=len(raw),
                         sha256=hashlib.sha256(raw).hexdigest(), endpoint='/fapi/v1/commissionRate',
                         http_status=200, received_at='2026-12-06T00:59:59Z'))
    value = dict(schema_version=1, producer_id='synthetic', account_scope=['LIVE', 'binance', 'fixture'],
                 reader_source_commit='a'*40, valid_until='2026-12-06T01:10:00Z', original_sources=rows)
    return json.dumps(value, sort_keys=True).encode()


class ResearchFeeSnapshot(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.scope = dict(account_scope=['LIVE', 'binance', 'fixture'], reader_source_commit='a'*40)
        self.pairs = ['ETH/USDT:USDT', 'BNB/USDT:USDT']
        self.at = datetime(2026, 12, 6, 1, tzinfo=timezone.utc)

    def run_quote(self, raw, **changes):
        args = dict(original_ref=dict(bytes=len(raw), sha256=hashlib.sha256(raw).hexdigest()),
                    scope=self.scope, producer='synthetic', authorized_pairs=self.pairs,
                    pairs=self.pairs, origin_root=self.root, at=self.at)
        args.update(changes)
        with patch.object(fee.package, 'original_status_read', return_value={'sha256':'b'*64}):
            return fee.snapshot(self.root, raw, **args)

    def bind(self, task, quote, **kwargs):
        kwargs.setdefault('at',self.at)
        with patch.object(fee.package, 'original_status_read', return_value={'sha256':'b'*64}):
            return fee.bind_task(self.root, task, quote, origin_root=self.root, **kwargs)

    def test_read_only_bridge_checks_scope_clock_and_existing_lock(self):
        state = self.root/'state'; state.mkdir(); lock = state/'.core-pack.lock'; lock.write_bytes(b'')
        current = state/'candidate_execution_commission'; current.mkdir(); path = current/'CURRENT.json'
        raw = raw_quote(); path.write_bytes(raw)
        before = {p.relative_to(self.root): p.read_bytes() for p in self.root.rglob('*') if p.is_file()}
        args = dict(scope=self.scope, producer='synthetic', authorized_pairs=self.pairs,
                    pairs=self.pairs, at=self.at)
        with patch.object(fee.package, 'original_status_read', return_value={'sha256':'b'*64}):
            result = fee.bridge_current(self.root, **args)
            self.assertEqual((result['state'], result['base_fee_bps']), ('QUOTE_BRIDGE','5.0000'))
            self.assertEqual(base64.b64decode(result['source_base64']), raw)
            self.assertEqual(fee.bridge_current(self.root, **dict(args, pairs=['X/USDT:USDT']))['state'], 'UNKNOWN')
            self.assertEqual(fee.bridge_current(self.root, **dict(args, at=self.at+timedelta(days=1)))['state'], 'UNKNOWN')
            import fcntl
            with lock.open('rb') as held:
                fcntl.flock(held,fcntl.LOCK_EX|fcntl.LOCK_NB)
                self.assertEqual(fee.bridge_current(self.root, **args)['state'], 'UNKNOWN')
        after = {p.relative_to(self.root): p.read_bytes() for p in self.root.rglob('*') if p.is_file()}
        self.assertEqual(before, after)

    def test_base_and_double_are_frozen_and_existing_task_is_unchanged(self):
        raw = raw_quote(); first = self.run_quote(raw)
        self.assertEqual((first['base_fee_bps'], first['double_fee_bps']), ('5.0000', '10.0000'))
        self.assertEqual(set(first['received_at_by_pair']), set(self.pairs))
        self.assertEqual(Path(first['source_path']).read_bytes(), raw)
        self.assertEqual(self.run_quote(raw), first)
        second = self.run_quote(raw_quote('0.0007'))
        self.assertEqual((second['base_fee_bps'], second['double_fee_bps']), ('7.0000', '14.0000'))
        self.assertEqual(Path(first['source_path']).read_bytes(), raw)

    def test_expired_missing_scope_tamper_and_future_are_unknown_without_writes(self):
        raw = raw_quote(); wrong = json.loads(raw); wrong['original_sources'][0]['sha256'] = '0'*64
        future = json.loads(raw); future['original_sources'][0]['received_at'] = '2026-12-06T01:00:01Z'
        cases = [self.run_quote(raw, at=self.at+timedelta(minutes=11)),
                 self.run_quote(raw, pairs=self.pairs+['SOL/USDT:USDT']),
                 self.run_quote(raw, authorized_pairs=self.pairs[:1]),
                 self.run_quote(raw, producer='other'),
                 self.run_quote(raw, scope=dict(account_scope=['LIVE','binance','other'], reader_source_commit='a'*40)),
                 self.run_quote(json.dumps(wrong).encode()), self.run_quote(json.dumps(future).encode()),
                 self.run_quote(raw, original_ref=dict(bytes=len(raw), sha256='0'*64))]
        self.assertTrue(all(case['state']=='UNKNOWN' for case in cases))
        self.assertEqual(list(self.root.iterdir()), [])

    def test_tampered_existing_snapshot_cannot_be_overwritten(self):
        raw = raw_quote(); result = self.run_quote(raw); path = Path(result['source_path'])
        path.write_bytes(b'different')
        with self.assertRaisesRegex(ValueError, 'exclusive_output_conflict'):
            self.run_quote(raw)
        self.assertEqual(path.read_bytes(), b'different')

    def test_task_keeps_original_quote_after_refresh_and_restart(self):
        old = self.run_quote(raw_quote()); task = 'a'*64
        first = self.bind(task, old)
        newer = self.run_quote(raw_quote('0.0007'))
        self.assertEqual(self.bind(task, newer, at=self.at+timedelta(days=1), expected_binding_sha256=first['binding_sha256']), first)
        self.assertEqual(self.bind('b'*64, newer)['quote']['base_fee_bps'], '7.0000')
        self.assertEqual(self.bind('c'*64, {'state':'UNKNOWN'})['state'], 'UNKNOWN')
        self.assertFalse((self.root/'research_fee_tasks'/('c'*64+'.json')).exists())
        Path(first['quote']['source_path']).write_bytes(b'tampered')
        with self.assertRaisesRegex(ValueError,'research_fee_task_original_changed'):
            self.bind(task, newer, expected_binding_sha256=first['binding_sha256'])

    def test_snapshot_created_before_registration_pin_is_not_recreated(self):
        quote=self.run_quote(raw_quote());task='7'*64
        original=self.bind(task,quote)
        path=self.root/'research_fee_tasks'/(task+'.json');before=path.read_bytes()
        # Simulate caller interruption before its registration saved the pin.
        with self.assertRaisesRegex(ValueError,'original_pin_required'):
            self.bind(task,quote)
        self.assertEqual(path.read_bytes(),before)
        self.assertEqual(self.bind(task,quote,expected_binding_sha256=original['binding_sha256']),original)

    def test_concurrent_quote_candidates_never_overwrite_one_task(self):
        quotes = [self.run_quote(raw_quote()), self.run_quote(raw_quote('0.0007'))]
        def bind(quote):
            try:
                return fee.bind_task(self.root, 'd'*64, quote, at=self.at, origin_root=self.root)
            except ValueError as error:
                self.assertTrue(any(x in str(error) for x in ('exclusive_output_conflict','original_pin_required')))
                return None
        with patch.object(fee.package, 'original_status_read', return_value={'sha256':'b'*64}):
            with ThreadPoolExecutor(max_workers=2) as executor:
                results = list(executor.map(bind, quotes))
        raw = (self.root/'research_fee_tasks'/('d'*64+'.json')).read_bytes()
        stored = dict(json.loads(raw),binding_sha256=hashlib.sha256(raw).hexdigest())
        self.assertTrue(any(result == stored for result in results))
        self.assertTrue(all(result is None or result == stored for result in results))
        self.assertIn(stored['quote']['base_fee_bps'], ('5.0000', '7.0000'))

    def test_derived_fee_tampering_and_new_task_expiry_are_rejected(self):
        quote = self.run_quote(raw_quote()); bad = dict(quote,base_fee_bps='0.01',double_fee_bps='0.02')
        with self.assertRaisesRegex(ValueError,'research_fee_task_projection_changed'):
            self.bind('e'*64,bad)
        expired = self.bind('f'*64,quote,at=self.at+timedelta(minutes=10))
        self.assertEqual(expired['state'],'UNKNOWN')
        self.assertFalse((self.root/'research_fee_tasks'/('f'*64+'.json')).exists())
        first = self.bind('e'*64,quote)
        path = self.root/'research_fee_tasks'/('e'*64+'.json'); value=json.loads(path.read_bytes())
        value['quote']['base_fee_bps']='0.01'; path.write_text(json.dumps(value))
        with self.assertRaisesRegex(ValueError,'original_pin_required'):
            self.bind('e'*64,quote,expected_binding_sha256=first['binding_sha256'])

    def test_original_transport_and_authorized_pair_scope_are_checked(self):
        raw = raw_quote(); digest = hashlib.sha256(raw).hexdigest()
        origin = self.root / 'origin'; origin.mkdir()
        for directory in ('handoff', 'state', 'inbox/execution_commission'):
            (origin / directory).mkdir(parents=True)
        (origin / 'handoff/HANDOFF.json').write_bytes(core.canonical({'producer_id': 'synthetic'}))
        (origin / 'inbox/execution_commission' / (digest+'.json')).write_bytes(raw)
        offer = dict(state='AVAILABLE', bytes=len(raw), sha256=digest, body_base64=base64.b64encode(raw).decode())
        wire = core.canonical(dict(producer_id='synthetic', execution_commission_candidate=offer))
        wire_hash = hashlib.sha256(wire).hexdigest()
        wire_path = 'inbox/execution_commission/'+wire_hash+'.http.json'
        (origin / wire_path).write_bytes(wire)
        proof = dict(http_content_encoding='identity', http_wire_sha256=wire_hash,
                     http_wire_bytes=len(wire), path='/api/research/status', request_sha256='a'*64)
        state = dict(scope_sha256=core.digest(dict(scope=self.scope, producer_id='synthetic',
                          template=dict(registered_rule_pairs=self.pairs))),
                     original_ref=dict(bytes=len(raw),sha256=digest),
                     transport_ref=dict(path=wire_path,bytes=len(wire),sha256=wire_hash,proof=proof))
        (origin / 'state/native_execution_commission_candidate.json').write_bytes(core.canonical(state))
        (origin / 'state/.core-pack.lock').write_bytes(b'')
        current = origin/'state/candidate_execution_commission'; current.mkdir(); (current/'CURRENT.json').write_bytes(raw)
        bridged=fee.bridge_current(origin,scope=self.scope,producer='synthetic',authorized_pairs=self.pairs,
                                   pairs=self.pairs,at=self.at)
        self.assertEqual((bridged['state'],bridged['transport_sha256']),('QUOTE_BRIDGE',wire_hash))
        args = dict(origin_root=origin, original_ref=state['original_ref'], scope=self.scope,
                    producer='synthetic', authorized_pairs=self.pairs, pairs=self.pairs, at=self.at)
        target = self.root / 'out'; target.mkdir()
        result = fee.snapshot(target, raw, **args)
        self.assertEqual((result['base_fee_bps'],result['double_fee_bps']),('5.0000','10.0000'))
        self.assertEqual(result['transport_sha256'],wire_hash)
        self.assertEqual(fee.snapshot(target,raw,**dict(args,pairs=self.pairs+['SOL/USDT:USDT']))['state'],'UNKNOWN')
        # A 2-row response from a 1-pair authorized request does not authorize
        # the second row, even if the in-memory quote fields are forged to match.
        state['scope_sha256']=core.digest(dict(scope=self.scope,producer_id='synthetic',
                                             template=dict(registered_rule_pairs=self.pairs[:1])))
        (origin / 'state/native_execution_commission_candidate.json').write_bytes(core.canonical(state))
        one=fee.snapshot(target,raw,**dict(args,authorized_pairs=self.pairs[:1],pairs=self.pairs[:1]))
        forged=dict(one,taker_by_pair=dict(one['taker_by_pair'],**{self.pairs[1]:'0.0005'}),
                    received_at_by_pair=dict(one['received_at_by_pair'],**{self.pairs[1]:'2026-12-06T00:59:59Z'}))
        with self.assertRaisesRegex(ValueError,'research_fee_task_scope_changed'):
            fee.bind_task(target,'9'*64,forged,at=self.at,origin_root=origin)
        forged['authorized_pairs']=self.pairs
        self.assertEqual(fee.bind_task(target,'9'*64,forged,at=self.at,origin_root=origin)['state'],'UNKNOWN')
        self.assertFalse((target/'research_fee_tasks'/('9'*64+'.json')).exists())
        # The incumbent reader is a separate supported original path; keep the
        # stage with the snapshot rather than silently changing it on bind.
        state['scope_sha256']=core.digest(dict(scope=self.scope,producer_id='synthetic',
                                             template=dict(registered_rule_pairs=self.pairs)))
        incumbent_wire=core.canonical(dict(producer_id='synthetic',execution_commission=offer))
        incumbent_hash=hashlib.sha256(incumbent_wire).hexdigest()
        incumbent_path='inbox/execution_commission/'+incumbent_hash+'.http.json'
        (origin/incumbent_path).write_bytes(incumbent_wire)
        incumbent_proof=dict(http_content_encoding='identity',http_wire_sha256=incumbent_hash,
                             http_wire_bytes=len(incumbent_wire),path='/api/research/status',request_sha256='a'*64)
        state['transport_ref']=dict(path=incumbent_path,bytes=len(incumbent_wire),
                                    sha256=incumbent_hash,proof=incumbent_proof)
        (origin/'state/native_execution_commission.json').write_bytes(core.canonical(state))
        incumbent=fee.snapshot(target,raw,**dict(args,candidate_fee_stage=False))
        self.assertFalse(incumbent['candidate_fee_stage'])
        bound=fee.bind_task(target,'8'*64,incumbent,at=self.at,origin_root=origin)
        self.assertEqual(bound['quote']['base_fee_bps'],'5.0000')
        (origin / wire_path).write_bytes(wire+b'!')
        self.assertEqual(fee.snapshot(target,raw,**args)['state'],'UNKNOWN')
        self.assertEqual(fee.bridge_current(origin,scope=self.scope,producer='synthetic',authorized_pairs=self.pairs,
                                            pairs=self.pairs,at=self.at)['state'],'UNKNOWN')


if __name__ == '__main__':
    unittest.main()
