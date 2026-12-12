"""Two REQUESTED price-recovery cases on the existing strict amd64 SDK lane.

Reuse real init/hooks/Root/permit/ORM. No verification or host override; public
quotes are fixture inputs. This is not a full OS process-restart claim.
"""
from decimal import Decimal
import json,sqlite3,unittest
from unittest.mock import patch
import test_dynamic_official_ft10 as dynamic
from executor.daily_native_bridge import DailyNativeRuntime

class RequestedOfficial(dynamic.DynamicOfficialFT10):
    def request(self, *, daily=False):
        with sqlite3.connect(self.guard.db)as c:
            rows=c.execute("SELECT client_id,body,phase,order_id FROM account_native_requests").fetchall()
        selected=[r for r in rows if r[0].startswith('qf-dp-')==daily]
        self.assertEqual(len(selected),1,selected)
        return selected[0]

    def test_requested_market_up_waits_down_fills_original_quantity(self):
        self.assertFalse(self.enter(dynamic.ETH))
        client,raw,phase,oid=self.request();self.assertEqual((phase,oid),('REQUESTED',None))
        frozen=json.loads(raw);self.poll();self.poll()
        rate=self.rates[dynamic.ETH]
        self.rates[dynamic.ETH]=rate*1.001
        self.assertFalse(self.enter(dynamic.ETH))
        self.assertEqual(self.request(),(client,raw,'REQUESTED',None))
        self.assertEqual(dynamic.official.Trade.get_open_trades(),[])
        self.rates[dynamic.ETH]=rate*.999
        self.assertTrue(self.enter(dynamic.ETH));self.poll()
        after=self.request();self.assertEqual(after[:2],(client,raw));self.assertIsNotNone(after[3])
        trade=dynamic.official.Trade.get_open_trades()[0]
        self.assertEqual(Decimal(str(trade.amount)),Decimal(frozen['order_plan']['amount']))
        self.assertEqual(Decimal(str(trade.leverage)),Decimal(frozen['leverage']))
        self.assertLessEqual(Decimal(str(trade.stake_amount)),Decimal(frozen['position_plan']['margin']))
        original_ids={o.order_id for o in trade.orders}
        self.assertFalse(self.enter(dynamic.ETH));self.assertEqual({o.order_id for t in dynamic.official.Trade.get_open_trades()for o in t.orders},original_ids)
        self.save_evidence('dynamic_requested_price_recovery.json',dict(client_id=client,frozen_body=raw,
            original_order_id=after[3],actual_quantity=str(trade.amount),actual_leverage=str(trade.leverage),
            rate_before=str(rate),rate_down=str(self.rates[dynamic.ETH]),full_process_restart=False))

    def test_diagnostic_requested_price_change_through_actual_hold_cycle(self):
        original=DailyNativeRuntime.step;injected=[];owner=self
        def shifted(runtime):
            with sqlite3.connect(owner.guard.db)as c:
                rows=c.execute("SELECT client_id,body FROM account_native_requests WHERE phase='REQUESTED' AND client_id LIKE 'qf-dp-%'").fetchall()
            if rows and not injected:
                client,raw=rows[0];body=json.loads(raw);pair=body['pair'];rate=owner.rates[pair]
                owner.rates[pair]=rate*1.001
                waiting=original(runtime)
                owner.assertEqual(waiting['status'],'PLANNED',waiting)
                owner.assertEqual(waiting['reason'],'WAIT_ROOT_ACCOUNT_PERMIT',waiting)
                owner.assertEqual(owner.request(daily=True),(client,raw,'REQUESTED',None))
                owner.assertIsNone(runtime.journal.lookup(client))
                owner.rates[pair]=rate*.999;injected.append((client,raw))
            return original(runtime)
        with patch.object(DailyNativeRuntime,'step',shifted):
            # Full existing true diagnostic entry -> HOLD -> exit/reconciliation,
            # with its original production before/boot/after hook ordering.
            super().test_dynamic_diagnostic_avoids_owned_pairs_and_ordinary_coexists()
        self.assertEqual(len(injected),1)
        self.assertEqual(self.request(daily=True)[:2],injected[0])
        self.save_evidence('dynamic_diagnostic_requested_price_recovery.json',dict(
            original_client=injected[0][0],original_body=injected[0][1],real_root_permit=True,
            real_native_HOLD_exit_reconciliation=True,full_process_restart=False))


def load_tests(loader,tests,pattern):
    return unittest.TestSuite(RequestedOfficial(name)for name in (
        'test_requested_market_up_waits_down_fills_original_quantity',
        'test_diagnostic_requested_price_change_through_actual_hold_cycle'))

if __name__=='__main__':unittest.main()
