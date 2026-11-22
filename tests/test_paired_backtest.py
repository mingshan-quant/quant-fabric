"""Known answers for shared capital, failed hedges, and raw funding clocks."""
from copy import deepcopy
from decimal import Decimal
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT/'core/producer'), str(ROOT/'core/runner')]
from producer import paired_backtest as P, freqai_research as F


def leg(market='PERP', symbol='BTCUSDT', side='SHORT', fraction='1', exit_open='100'):
    return dict(market=market,symbol=symbol,side=side,quantity='1',filled_fraction=fraction,
        entry_open='100',exit_open=exit_open,exit_at='2025-01-01T01:00:00Z',
        entry_source_ref='synthetic/open',exit_source_ref='synthetic/exit')


def document():
    return dict(schema='QF_PAIRED_COST_SCENARIO_V1',data_use='SEEN_DEVELOPMENT',
        initial_capital_usdt='1000',valuation_grid=dict(start='2025-01-01T00:00:00Z',
            end='2025-01-01T01:00:00Z',step_seconds=1800),
        cost_model=dict(basis='SUPPLIED_ESTIMATES_NOT_ACTUAL_FILLS',
            fee_per_side=dict(SPOT='.001',PERP='.001'),adverse_slippage_fraction='0',source_ref='synthetic/fee'),
        opportunities=[dict(opportunity_id='a',decision_at='2025-01-01T00:00:00Z',
            entry_at='2025-01-01T00:01:00Z',inputs=[dict(available_at='2025-01-01T00:00:00Z',
                source_ref='synthetic/closed')],legs=[leg('SPOT',side='LONG'),leg()])],
        funding=[],marks=[dict(at='2025-01-01T00:30:00Z',market=market,symbol='BTCUSDT',
            price='100',source_ref='synthetic/mark') for market in ('SPOT','PERP')])


class Paired(unittest.TestCase):
    def test_flat_pair_loses_four_fees_on_one_account_not_two_profits(self):
        d=document();original=deepcopy(d);r=P.evaluate_pairs(d)
        self.assertEqual(Decimal(r['net_pnl_usdt']),Decimal('-.4'))
        self.assertEqual(Decimal(r['fees_usdt']),Decimal('.4'))
        self.assertEqual(Decimal(r['equity_path'][1]['free_cash_usdt']),Decimal('799.8'))
        self.assertEqual(Decimal(r['equity_path'][1]['equity_usdt']),Decimal('999.8'))
        self.assertEqual(r['equity_path'][1]['open_legs'],2)
        self.assertEqual(d,original);self.assertFalse(r['ranking_eligible'])
        self.assertIn('UNKNOWN',r['actual_costs'])

    def test_funding_is_raw_settlement_only_not_an_hourly_join_or_spot_charge(self):
        d=document();f=dict(symbol='BTCUSDT',at='2025-01-01T00:15:00.015Z',
            rate='.01',mark_price='100',source_ref='synthetic/raw-ms')
        d['funding']=[f,deepcopy(f),dict(f,at='2025-01-01T01:00:00.001Z')]
        r=P.evaluate_pairs(d)
        self.assertEqual(Decimal(r['funding_cash_usdt']),Decimal('1'))
        self.assertEqual(Decimal(r['net_pnl_usdt']),Decimal('.6'))
        self.assertEqual(r['duplicate_records'],1)
        self.assertIn('.015',r['funding_changes'][0]['at'])
        d['funding'][1]['rate']='.02'
        with self.assertRaisesRegex(ValueError,'settlement_conflict'):P.evaluate_pairs(d)

    def test_failed_and_partial_second_leg_retain_unhedged_price_risk_and_fees(self):
        for fraction,expected in [('0','9.79'),('.5','4.685'),('1','-.42')]:
            d=document()
            for p in d['opportunities'][0]['legs']:p['exit_open']='110'
            d['opportunities'][0]['legs'][1]['filled_fraction']=fraction
            r=P.evaluate_pairs(d)
            self.assertEqual(Decimal(r['net_pnl_usdt']),Decimal(expected))
            self.assertEqual(r['equity_path'][-1]['open_legs'],0)
        d=document();d['opportunities'][0]['legs'][1]['filled_fraction']='UNKNOWN'
        r=P.evaluate_pairs(d)
        self.assertEqual((r['status'],r['net_pnl_usdt']),('UNKNOWN','UNKNOWN'))
        self.assertTrue(r['equity_path'][-1]['missing'])

    def test_perp_pair_keeps_relative_price_risk_not_just_funding_spread(self):
        d=document();d['opportunities'][0]['legs']=[leg(symbol='BNBUSDT',side='LONG',exit_open='120'),leg(exit_open='110')]
        d['marks'][0].update(market='PERP',symbol='BNBUSDT')
        r=P.evaluate_pairs(d)
        self.assertEqual(Decimal(r['net_pnl_usdt']),Decimal('9.57'))

    def test_shared_cash_rejects_joint_notional_and_does_not_reuse_open_spot_principal(self):
        d=document()
        for p in d['opportunities'][0]['legs']:p['quantity']='6'
        r=P.evaluate_pairs(d)
        self.assertEqual(r['outcomes'][0]['status'],'UNFILLED_CAPITAL_OR_EXISTING_LEG')
        self.assertEqual(Decimal(r['net_pnl_usdt']),0)
        d=document();op=deepcopy(d['opportunities'][0]);op['opportunity_id']='b';d['opportunities'].append(op)
        r=P.evaluate_pairs(d)
        self.assertEqual(r['outcomes'][1]['status'],'UNFILLED_CAPITAL_OR_EXISTING_LEG')
        self.assertEqual(Decimal(r['fees_usdt']),Decimal('.4'))

    def test_unknown_mark_and_future_input_cannot_become_a_complete_score(self):
        d=document();d['marks']=[];r=P.evaluate_pairs(d)
        self.assertEqual(r['status'],'UNKNOWN')
        self.assertIn('COMMON_TIME_MARK_MISSING',str(r['missing']))
        d=document();d['opportunities'][0]['inputs'][0]['available_at']='2025-01-01T00:00:00.001Z'
        with self.assertRaisesRegex(ValueError,'future_input'):P.evaluate_pairs(d)
        d=document();d['opportunities'][0]['legs'][0]['side']='SHORT'
        with self.assertRaisesRegex(ValueError,'borrow'):P.evaluate_pairs(d)

    def test_announced_opening_ban_keeps_opportunity_without_filling_either_leg(self):
        d=document()
        d['venue_opening_restrictions']=[dict(market='PERP',symbol='BTCUSDT',
            announced_at='2025-01-01T00:00:30Z',starts_at='2025-01-01T00:01:00Z',
            source_ref='venue/opening-notice')]
        r=P.evaluate_pairs(d)
        self.assertEqual([(x['opportunity_id'],x['status']) for x in r['outcomes']],
                         [('a','UNFILLED_VENUE_OPENING_RESTRICTED')])
        self.assertEqual(r['outcomes'][0]['source_refs'],['venue/opening-notice'])
        self.assertEqual(Decimal(r['executed_notional_usdt']),0)
        self.assertEqual(Decimal(r['net_pnl_usdt']),0)
        self.assertFalse(r['ranking_eligible'])

        # The exact opening time ending a prelisting restriction is tradable
        # within this supplied scenario, subject to its other requirements.
        d['venue_opening_restrictions'][0].update(starts_at='2025-01-01T00:00:30Z',
                                                 ends_at='2025-01-01T00:01:00Z')
        self.assertEqual(P.evaluate_pairs(d)['outcomes'][0]['status'],'FILLED')

    def test_opening_ban_preserves_earlier_exit_but_unobserved_settlement_is_unknown(self):
        d=document()
        d['venue_opening_restrictions']=[dict(market='PERP',symbol='BTCUSDT',
            announced_at='2025-01-01T00:01:30Z',starts_at='2025-01-01T00:20:00Z',
            settlement_at='2025-01-01T00:59:00Z',source_ref='venue/delisting-notice')]
        # A resting position can still exit after the opening-only restriction.
        d['opportunities'][0]['legs'][1]['exit_at']='2025-01-01T00:58:00Z'
        r=P.evaluate_pairs(d)
        self.assertEqual(Decimal(r['net_pnl_usdt']),Decimal('-.4'))
        self.assertEqual(r['outcomes'][0]['status'],'FILLED')

        # A provided price after the scheduled settlement does not prove the
        # actual close or settlement receipt of the still-open leg.
        d['opportunities'][0]['legs'][1]['exit_at']='2025-01-01T01:00:00Z'
        r=P.evaluate_pairs(d)
        self.assertEqual((r['status'],r['net_pnl_usdt']),('UNKNOWN','UNKNOWN'))
        self.assertEqual(r['missing'],['VENUE_SETTLEMENT_OUTCOME_UNKNOWN:PERP:BTCUSDT'])
        self.assertLess(Decimal(r['fees_usdt']),Decimal('.4'))

    def test_receipt_retransmission_dedups_but_changed_original_rejects(self):
        d=document();d['opportunities'].append(deepcopy(d['opportunities'][0]))
        r=P.evaluate_pairs(d)
        self.assertEqual((r['duplicate_records'],len(r['outcomes'])),(1,1))
        self.assertEqual(Decimal(r['net_pnl_usdt']),Decimal('-.4'))
        d['opportunities'][1]['legs'][0]['quantity']='2'
        with self.assertRaisesRegex(ValueError,'opportunity_conflict'):P.evaluate_pairs(d)

    def test_isolated_insolvency_is_not_hidden_by_other_leg_or_idle_capital(self):
        d=document()
        for row in d['marks']:
            if row['market']=='PERP':row['price']='310'
        r=P.evaluate_pairs(d)
        self.assertEqual(r['status'],'UNKNOWN')
        self.assertIn('ISOLATED_POSITION_INSOLVENT',r['missing'])

    def test_same_time_funding_order_is_a_labelled_convention_not_venue_fact(self):
        d=document();base=dict(symbol='BTCUSDT',rate='.01',mark_price='100',source_ref='synthetic')
        d['funding']=[dict(base,at='2025-01-01T00:01:00Z'),dict(base,at='2025-01-01T01:00:00Z')]
        r=P.evaluate_pairs(d)
        self.assertEqual(Decimal(r['funding_cash_usdt']),1)
        self.assertEqual(len(r['funding_changes']),1)
        self.assertIn('NOT_VENUE_ORDERING_PROOF',r['funding_eligibility'])

    def test_exit_price_crossing_isolated_zero_between_marks_has_no_known_net(self):
        for price in ('199','200','310'):
            with self.subTest(price=price):
                d=document();d['opportunities'][0]['legs'][1]['exit_open']=price
                result=P.evaluate_pairs(d)
                if price == '199':
                    self.assertEqual(Decimal(result['net_pnl_usdt']),Decimal('-99.499'))
                    self.assertEqual(result['cash_flow_scope'],'ALL_SUPPLIED_SIMULATED_FLOWS')
                else:
                    self.assertEqual((result['net_pnl_usdt'],result['equity_usdt']),('UNKNOWN','UNKNOWN'))
                    self.assertIn('ISOLATED_POSITION_INSOLVENT',result['missing'])

    def test_insolvency_at_grid_or_funding_mark_stays_unknown_after_price_recovers(self):
        for observation in ('grid','funding'):
            with self.subTest(observation=observation):
                d=document();first=d['opportunities'][0]
                for leg in first['legs']:leg['exit_at']='2025-01-01T00:40:00Z'
                if observation == 'grid':d['marks'][1]['price']='200'
                d['funding']=[dict(symbol='BTCUSDT',at='2025-01-01T00:35:00Z',rate='.01',
                    mark_price='200' if observation=='funding' else '100',source_ref='test/mark')]
                second=deepcopy(first);second.update(opportunity_id='b',entry_at='2025-01-01T00:45:00Z')
                for leg in second['legs']:leg['exit_at']='2025-01-01T00:55:00Z'
                d['opportunities'].append(second)
                r=P.evaluate_pairs(d)
                self.assertEqual(r['outcomes'][1]['status'],'UNKNOWN_NO_NEW_SIMULATED_FILL')
                self.assertEqual(r['cash_flow_scope'],'KNOWN_SIMULATED_SUBTOTALS_ONLY')
                self.assertEqual(tuple(Decimal(r[k]) for k in ('fees_usdt','funding_cash_usdt','executed_notional_usdt')),
                                 (Decimal('.300'),0,300))
                self.assertEqual((r['net_pnl_usdt'],r['equity_path'][-1]['free_cash_usdt'],
                                  r['equity_path'][-1]['open_legs']),('UNKNOWN',)*3)

    def test_existing_journal_actually_executes_then_decides_and_does_not_repeat(self):
        with tempfile.TemporaryDirectory() as tmp:
            base=Path(tmp).resolve();root=base/'runtime';(root/'state').mkdir(parents=True)
            def pin(path):return dict(path=str(path),bytes=path.stat().st_size,sha256=F.digest(path.read_bytes()))
            data=base/'document.json';data.write_text(json.dumps(document()))
            plan=base/'plan.json';plan.write_text(json.dumps(dict(schema='QF_PAIRED_COST_PLAN_V1',
                recipe_identity=dict(document_sha256=pin(data)['sha256']),document=pin(data),
                sources={n:{k:v for k,v in pin(ROOT/n).items() if k!='path'} for n in
                    ('producer/paired_backtest.py','producer/research_evaluation.py','producer/freqai_research.py')})))
            spec=dict(backend='PAIRED_COST_BACKTEST',hypothesis='known paired accounting',data_use='SEEN_DEVELOPMENT',
                source_sha256=F.digest(Path(F.__file__).read_bytes()),as_of='2025-01-02T00:00:00Z',
                ready_at='2025-01-02T00:00:00Z',inputs=dict(plan=pin(plan)))
            F.append_trial(root,'paired',dict(kind=F.OFFLINE_BATCH_KIND,state='READY',spec=spec))
            with patch('producer.runtime_context_v1.execution_guard',return_value=dict(ok=False)):
                self.assertEqual(F.run_registered_batch(root,['paired'])['experiments'][0]['state'],'WAIT_RESOURCE')
                self.assertEqual(len((root/'records/qfthin_research.jsonl').read_text().splitlines()),1)
            with patch('producer.runtime_context_v1.execution_guard',return_value=dict(ok=True)):
                r=F.run_registered_batch(root,['paired'])
                self.assertEqual(r['experiments'][0]['state'],'DECIDED')
                self.assertEqual(F.run_registered_batch(root,['paired'])['experiments'][0]['state'],'DECIDED')
            records,_=F._offline_records(root,['paired'])
            output=records['paired']['result']['result']['output'];artifact=Path(output['artifact']['path'])
            self.assertEqual(F.digest(artifact.read_bytes()),output['artifact']['sha256'])
            self.assertEqual(Decimal(output['net_pnl_usdt']),Decimal('-.4'))
            self.assertEqual(len((root/'records/qfthin_research.jsonl').read_text().splitlines()),4)
            self.assertFalse(records['paired']['latest']['result']['decision']['ranking_eligible'])


if __name__ == '__main__':unittest.main()
