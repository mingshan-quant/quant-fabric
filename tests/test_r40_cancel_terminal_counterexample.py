from pathlib import Path
import json,textwrap,types,unittest,logging,math
texts=json.loads((Path(__file__).resolve().parent/'fixtures/r40_ft2026_9_cancel_public.json').read_text())['functions']
class InvalidOrderException(Exception):pass
def method(name,ns):
 scope={'InvalidOrderException':InvalidOrderException,**ns}
 exec('from __future__ import annotations\n'+textwrap.dedent(texts[name]),scope)
 return scope[name]
class Replay(unittest.TestCase):
 def scenario(self,fill):
  events=[];oid='dry_run_buy_ETH/USDT:USDT_89c2f4bf-f8da-4c2a-a1ff-1eddb06d45c7';pair='ETH/USDT:USDT'
  class Exchange:
   _config={'dry_run':True}
   def fetch_dry_run_order(self,key):
    self.before={'id':oid,'symbol':pair,'side':'buy','amount':.008,'filled':fill,'remaining':.008-fill,'status':'closed' if fill else 'open'}
    self.pre_original=dict(self.before);return self.before
   def is_cancel_order_result_suitable(self,row):return True
  Exchange.cancel_order=method('cancel_order',{})
  Exchange.cancel_order_with_result=method('cancel_order_with_result',{})
  order_obj=types.SimpleNamespace(order_id=oid,ft_is_open=True,ft_cancel_reason=None,ft_amount=.008)
  class Trade:
   entry_side='buy';pair='ETH/USDT:USDT';amount=0;open_rate=2397.02;nr_of_successful_entries=0;orders=[order_obj]
   def delete(self):events.append('DELETE')
   def __str__(self):return 'Trade(id=4, amount=0)'
  exchange=Exchange();bot=types.SimpleNamespace(exchange=exchange,strategy=types.SimpleNamespace(order_types={'entry':'limit'}),
   wallets=types.SimpleNamespace(update=lambda:None),_notify_enter_cancel=lambda *a,**k:events.append(('RPC',a[0].amount,k['reason'])))
  log=types.SimpleNamespace(info=lambda text:events.append(('LOG',text)),warning=lambda text:events.append(('WARNING',text)))
  constants=types.SimpleNamespace(NON_OPEN_EXCHANGE_STATES={'canceled','closed','expired','rejected'},MATH_CLOSE_PREC=1e-14,CANCEL_REASON={'FULLY_CANCELLED':'fully cancelled'})
  fn=method('handle_cancel_enter',{'constants':constants,'logger':log,'isclose':math.isclose,'safe_value_fallback2':lambda a,b,x,y:a.get(x,b.get(y))})
  initial={'id':oid,'status':'open','filled':0}
  result=fn(bot,Trade(),initial,order_obj,'cancelled due to timeout',False)
  return result,events,exchange.pre_original,exchange.before
 def test_same_complete_cancel_evidence_after_real_nonzero_pre_fetch(self):
  zero=self.scenario(0);filled=self.scenario(.008)
  self.assertEqual(zero[:2],filled[:2])
  self.assertEqual(zero[2]['filled'],0);self.assertEqual(filled[2]['filled'],.008)
  self.assertEqual(zero[3]['filled'],0);self.assertEqual(filled[3]['filled'],0)
  self.assertIn('DELETE',zero[1]);self.assertTrue(zero[0])
if __name__=='__main__':unittest.main(verbosity=2)

