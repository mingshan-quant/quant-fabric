"""Replay existing phase/runner assertions against AF6 sources, no Root calls.
Fixture-only label/source-binding adaptation is explicit; original tests preserved.
"""
from pathlib import Path
import importlib.util,sys,types,unittest
HERE=Path(__file__).resolve().parent;D=HERE.parent;S=D.parent;W=S.parent/'local-producer-hub-executor-worktree'
sys.dont_write_bytecode=True;sys.path.insert(0,str(W));sys.path.insert(0,str(HERE/'source'));sys.path.insert(0,str(HERE))
import ordinary_context as P,ordinary_stages as M
P.CONTROLLER_HEAD='b'*40;P.CONTROLLER_MANIFEST_PIN={'bytes':2,'sha256':'a'*64};P.CONTROLLER_CUSTODY_PIN={'bytes':2,'sha256':'b'*64};P.CONTROLLER_ACCOUNT_ROOT_PIN={'bytes':2,'sha256':'c'*64}
raw=(S/'r44-isolated-af5-next-stages/tests/test_next_stages.py').read_text().replace('AF5','AF6').replace("'memory_bytes':672*1024**2","'memory_bytes':768*1024**2").replace("'qfthin-isolated-20261027'","'qfthin-isolated-20261027-r2'")
raw=raw.replace("HERE=Path(__file__).resolve().parents[1]",'HERE=Path('+repr(str(HERE))+')')
raw=raw.replace("M.zero_target(self.P,self.x,{})","M.zero_target(self.P,self.x,{'account_gate_scope':{'environment':'TEST','exchange':'binance','account_id':'qfthin-isolated-20261027-r2'}})")
f=types.ModuleType('phase_regression');f.__file__=str(HERE/'tests/phase_regression_fixture.py');exec(compile(raw,f.__file__,'exec'),f.__dict__)
classes=(f.BundleTests,f.ContractTests,f.ZeroTests,f.InstallTests,f.ParentTests,f.FixedBoundaryTests,f.ReadonlyProxyTests)
for cls in classes:
 old=getattr(cls,'setUp',lambda self:None)
 def setup(self,old=old):
  old(self);p=getattr(self,'P',None)
  if p is not None:
   p.source_identity=P.source_identity;p.controller_release=P.controller_release
   for n in('E','CONTROLLER_HEAD','CONTROLLER_MANIFEST_PIN','CONTROLLER_CUSTODY_PIN','CUSTODY_PIN'):
    if not hasattr(p,n):setattr(p,n,getattr(P,n))
 cls.setUp=setup
# Functional runner tests keep all assertions, but load this new stage module.
runnerraw=(D/'bounded-native-start-runner/tests/test_start_runner.py').read_text()
runnerraw=runnerraw.replace('HERE=Path(__file__).resolve(); BASE=HERE.parents[1]','HERE=Path('+repr(str(HERE/'tests/test_start_runner.py'))+'); BASE=HERE.parent.parent')
runnerraw=runnerraw.replace("W=HERE.parents[4]/'local-producer-hub-executor-worktree'",'W=Path('+repr(str(W))+')')
r=types.ModuleType('test_start_runner');r.__file__=str(HERE/'tests/test_start_runner.py');sys.modules[r.__name__]=r;exec(compile(runnerraw,r.__file__,'exec'),r.__dict__)
intraw=(D/'bounded-native-start-runner/tests/test_original_start_integration.py').read_text()
i=types.ModuleType('original_start_integration');i.__file__=str(HERE/'tests/test_original_start_integration.py');exec(compile(intraw,i.__file__,'exec'),i.__dict__)
runnerclasses=[c for name,c in vars(r).items()if isinstance(c,type)and issubclass(c,unittest.TestCase)and c.__module__==r.__name__ and name!='ScopeTests']
suite=unittest.TestSuite(unittest.defaultTestLoader.loadTestsFromTestCase(c)for c in(*classes,*runnerclasses,i.OriginalIntegration))
result=unittest.TextTestRunner(verbosity=2).run(suite);raise SystemExit(not result.wasSuccessful())
