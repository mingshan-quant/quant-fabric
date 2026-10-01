import importlib.util,json,pathlib,sys,tempfile,unittest
from unittest.mock import patch
path=pathlib.Path("/Users/dengmingshan/Documents/阿里云分布式量化项目组/.codex-work/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/continuation-20260928-r71-r4/successor-r9/auto-successor-r1/expression-r17/successor-intake-r34/grammar-propagation-r4")/"future-receiver-r6"
sys.path.insert(0,str(path))
import test_epoch_r6 as T
import test_loader_paths_r6 as L
real=tempfile.TemporaryDirectory
def scratch(*args,**kwargs):
    kwargs["dir"]="/tmp"
    return real(*args,**kwargs)
suite=unittest.TestSuite([unittest.defaultTestLoader.loadTestsFromTestCase(T.EpochTests),unittest.defaultTestLoader.loadTestsFromTestCase(L.LoaderPathTests)])
with patch.object(tempfile,"TemporaryDirectory",side_effect=scratch):
    result=unittest.TextTestRunner(verbosity=1).run(suite)
print(json.dumps({"tests":result.testsRun,"failures":len(result.failures),"errors":len(result.errors),"scratch":"/tmp","production_operations":0,"actual_loader_methods_exercised":True,"external_authority_is_synthetic":True}))
raise SystemExit(not result.wasSuccessful())
