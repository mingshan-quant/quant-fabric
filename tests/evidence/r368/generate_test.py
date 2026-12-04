"""Derive a readable test from the existing signed-net SDK exit fixture."""
from pathlib import Path
p=Path('tests/test_live_execution.py');text=p.read_text()
start=text.index('    def test_net_add_unknown_recovers_the_same_ft11_trade_and_preserves_original_order(self):')
end=text.index('        close = dict(reduction',start)
method=text[start:end]
method=method.replace('def test_net_add_unknown_recovers_the_same_ft11_trade_and_preserves_original_order(self):','def test_owned_reduce_after_root_publication_advances(self):',1)
method=method.replace("        run = self.j.binding['run_id']\n        pin = '8' * 64", "        self.j.binding = dict(self.j.binding, run_id=self.root_fixture.oldrec['run_id'])\n        run = self.j.binding['run_id']\n        pin = self.root_first['revision_sha256']",1)
method=method.replace("package_sha256='c' * 64,", "package_sha256=self.root_fixture.old,",1)
needle="        reduction = dict(add, client_order_id='qf-target-reduce'"
insert="""        second = self.root_account.stage_rule_revision([self.root_fixture.digest,self.root_fixture.old], expected_previous=pin)
        published = self.root_account.publish_rule_inputs(self.root_gate(),second)
        self.assertEqual(published['live_rule_revision_sha256'],second['revision_sha256'])
        self.assertNotEqual(second['revision_sha256'],pin)
"""
assert method.count(needle)==1
method=method.replace(needle,insert+needle,1)
method+='''        # Simulate the supervisor replacing the stale projected offer after the\n        # first fake reduction; do not submit any new order.\n        atomic(self.j.control_path, dict(control, live_rule_revision_sha256=second['revision_sha256'],\n                                       live_target_order=None, new_entries_allowed=False))\n        self.assertIsNone(reduce_published_target(bot, guard, ordinary, inputs))\n        self.assertEqual(self.api.calls,3)\n        print('R368 owned_reduce_root_newer=FAKE_CALL_1 refreshed_no_offer=NO_NEW_CALL')\n'''
header='''"""Derived SDK integration test; all data and Root keys are temporary."""\nfrom test_live_execution import *\nfrom test_r187_exact_helper_integration import ExactHelperIntegration\nfrom executor.live_account_v1 import LiveAccountRoot\nfrom datetime import datetime,timedelta,timezone\n\nclass TestOwnedExit(OfficialOrmRecovery):\n    def setUp(self):\n        super().setUp()\n        self.root_fixture=ExactHelperIntegration('runTest');self.root_fixture.setUp()\n        self.addCleanup(self.root_fixture.doCleanups)\n        f=self.root_fixture\n        f.consumer.prepare(f.digest,native_profile=f.release/'live-profile.json',execution_mode='LIVE')\n        with f.consumer.connect() as db:db.execute("UPDATE runs SET status='RUNNING' WHERE digest=?",(f.old,))\n        self.root_now=datetime.now(timezone.utc)\n        self.root_account=LiveAccountRoot(f.consumer,f.oldrec,clock=lambda:self.root_now)\n        (self.root_account.base/'control').mkdir()\n        self.root_first=self.root_account.stage_rule_revision([f.old],expected_previous=None)\n        self.root_account.publish_rule_inputs(self.root_gate(),self.root_first)\n    def root_gate(self):\n        now=self.root_now\n        return dict(run_id=self.root_fixture.oldrec['run_id'],package_sha256=self.root_fixture.old,\n                    observed_at=now.isoformat().replace('+00:00','Z'),\n                    valid_until=(now+timedelta(seconds=15)).isoformat().replace('+00:00','Z'))\n\n'''
Path('tests/evidence/r368/test_owned_exit.py').write_text(header+method)
