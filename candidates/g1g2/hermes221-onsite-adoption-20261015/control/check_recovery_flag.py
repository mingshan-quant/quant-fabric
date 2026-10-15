import io,json,unittest
from unittest.mock import patch
from test_control_delta import Tests,c,HERE

class Flag(Tests):
    def test_native_acceptance_is_not_recovery_authorization(self):
        with self.assertRaisesRegex(ValueError,'Main_recovery_decision'):
            c.phase('forward-restore',self.l,self.tx,main_native=True)

names=['test_forward_restore_keeps_new_pointer_and_data','test_forward_restore_refuses_old_pointer','test_failed_quiescence_only_recovery_path']
suite=unittest.TestSuite([*(Tests(n) for n in names),Flag('test_native_acceptance_is_not_recovery_authorization')])
out=io.StringIO()
with patch.object(c,'retired_generation',return_value='SYNTHETIC_RETIRED'):
    result=unittest.TextTestRunner(stream=out,verbosity=2).run(suite)
data=dict(tests=result.testsRun,rechecked_existing_cases=names,new_distinct_cases=1,failures=len(result.failures),errors=len(result.errors),
transcript=out.getvalue(),production_commands=0,DB_opens=0)
with (HERE/'AUTHOR_RECOVERY_FLAG_DELTA.json').open('x') as f:json.dump(data,f,indent=2)
print(json.dumps(data));raise SystemExit(0 if result.wasSuccessful() else 1)
