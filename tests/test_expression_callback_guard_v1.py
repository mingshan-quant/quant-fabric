import unittest
from freqtrade.strategy.strategy_wrapper import strategy_safe_wrapper
from producer.expression_callback_guard_v1 import fail_closed_confirmation,fail_closed_stake

class CallbackGuards(unittest.TestCase):
 def test_official_default_true_does_not_override_guard(self):
  events=[]
  def broken(*args,**kwargs):raise ValueError('missing frame')
  guarded=strategy_safe_wrapper(fail_closed_confirmation(broken,on_error=lambda *x:events.append(x)),default_retval=True)
  self.assertIs(guarded(side='long'),False);self.assertEqual(events,[('confirm','ValueError')])
  def bad_reporter(*args):raise RuntimeError('sink broken')
  self.assertIs(strategy_safe_wrapper(fail_closed_confirmation(broken,on_error=bad_reporter),default_retval=True)(side='long'),False)
 def test_normal_confirmation_and_unexpected_truthy(self):
  for value,expected in ((True,True),(False,False),(None,False),(1,False),('yes',False)):
   with self.subTest(value=value):self.assertIs(strategy_safe_wrapper(fail_closed_confirmation(lambda **kwargs:value),default_retval=True)(side='long'),expected)
 def test_invalid_or_missing_side_fails_closed(self):
  callback=lambda **kwargs:True
  guarded=strategy_safe_wrapper(fail_closed_confirmation(callback),default_retval=True)
  for side in ('invalid','LONG','',None,1):
   with self.subTest(side=side):self.assertIs(guarded(side=side),False)
  self.assertIs(guarded(),False)
 def test_stake_exception_and_invalid_do_not_use_original_default(self):
  def broken():raise RuntimeError('bad stake')
  guarded=strategy_safe_wrapper(fail_closed_stake(broken),default_retval=40.0);self.assertEqual(guarded(),0.0)
  for value in (float('nan'),float('inf'),-1,True,None,'1'):
   with self.subTest(value=value):self.assertEqual(strategy_safe_wrapper(fail_closed_stake(lambda:value),default_retval=40.0)(),0.0)
  self.assertEqual(strategy_safe_wrapper(fail_closed_stake(lambda:32.5),default_retval=40.0)(),32.5)
if __name__=='__main__':unittest.main()
