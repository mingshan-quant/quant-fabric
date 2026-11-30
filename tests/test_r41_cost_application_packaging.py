"""Three unchanged R4 packaging checks using the current pinned synthetic chain fixture.
Only loop.py changes. Root/FT/data/HTTPS/original-target seams remain synthetic.
Both fixture and test temp roots remain inside the tests directory.
"""
from pathlib import Path
import argparse,importlib.util,sys,unittest
from unittest.mock import patch
HERE=Path(__file__).resolve().parent
ap=argparse.ArgumentParser();ap.add_argument('--repo',type=Path,default=HERE.parent);ap.add_argument('--overlay',type=Path)
args=ap.parse_args() if __name__=='__main__' else ap.parse_args([]);sys.dont_write_bytecode=True  # imported by a runner: its argv is not ours
caller_argv=sys.argv  # the fixture parses and rewrites sys.argv at import; the caller gets its own list back
try:
    sys.argv=[caller_argv[0],'--repo',str(args.repo)]+(['--overlay',str(args.overlay)] if args.overlay else [])
    spec=importlib.util.spec_from_file_location('frozen_r3_fixture',HERE/'test_r41_cost_application_chain.py')
    Fixture=importlib.util.module_from_spec(spec);spec.loader.exec_module(Fixture)
finally:sys.argv=caller_argv
Loop=Fixture.Loop
C,S=Fixture.C,Fixture.S
class Packaging(Fixture.Chain):
    def completed_cost(self):
        job=self.reserve();self.run_job(job)
        self.assertEqual(next(j for j in S.jobs(self.root) if j['item']==job['item'])['status'],'RESULT_READY')
        return job,(self.root/'state/continuation.json').read_bytes()
    def test_90_cost_frozen_corruption_propagates_from_actual_loop_packaging(self):
        job,before=self.completed_cost()
        path=self.root/job['cost_context']['relative']/'source.http';path.write_bytes(path.read_bytes()+b' ')
        with self.assertRaises(C.FrozenStateError):
            Loop.iteration(self.root,guard=lambda _:self.fail('pack precedes guard'))
        self.assertEqual((self.root/'state/continuation.json').read_bytes(),before)
        self.assertEqual(next(j for j in S.jobs(self.root) if j['item']==job['item'])['status'],'RESULT_READY')
    def test_91_cost_local_io_fault_propagates_from_actual_loop_packaging(self):
        job,before=self.completed_cost()
        error=OSError('synthetic local frozen-context disk fault')
        with patch.object(C,'resolve',side_effect=error),self.assertRaises(OSError) as caught:
            Loop.iteration(self.root,guard=lambda _:self.fail('pack precedes guard'))
        self.assertIs(caught.exception,error)
        self.assertEqual((self.root/'state/continuation.json').read_bytes(),before)
    def test_92_ordinary_packaging_keeps_original_retry(self):
        ordinary={**self.original_job,'item':'94','candidate_hash':'c'*64,'stage':'IS','status':'RESULT_READY'}
        ordinary.pop('historical_version')
        state=S.load(self.root/'state/continuation.json');state['supply']['jobs'].append(ordinary);S.save_state(self.root,state)
        def io(*_):raise OSError('same ordinary packaging disk fault')
        self.assertEqual(Loop.iteration(self.root,package_fn=io,guard=lambda _:self.fail('pack precedes guard')),'PROGRESS')
        current=next(j for j in S.jobs(self.root) if j['item']=='94')
        self.assertEqual(current['status'],'PACK_ERROR');self.assertEqual(current['pack_error'],'OSError')
        self.assertEqual(current['pack_attempts'],1);self.assertGreater(current['next_pack_attempt_epoch'],0)
if __name__=='__main__':
    suite=unittest.TestSuite(Packaging(name) for name in (
        'test_90_cost_frozen_corruption_propagates_from_actual_loop_packaging',
        'test_91_cost_local_io_fault_propagates_from_actual_loop_packaging',
        'test_92_ordinary_packaging_keeps_original_retry'))
    raise SystemExit(not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful())
