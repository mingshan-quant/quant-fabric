import importlib.util,json,pathlib,tempfile,unittest
from unittest.mock import patch
path=pathlib.Path("/Users/dengmingshan/Documents/阿里云分布式量化项目组/.codex-work/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/continuation-20260928-r71-r4/successor-r9/auto-successor-r1/expression-r17/successor-intake-r34/grammar-propagation-r4/future-receiver-r5")/"test_epoch_r5.py"
spec=importlib.util.spec_from_file_location("bounded_future_epoch_review",path)
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
real=m.tempfile.TemporaryDirectory
def scratch(*args,**kwargs):
    kwargs["dir"]="/tmp"
    return real(*args,**kwargs)
with patch.object(m.tempfile,"TemporaryDirectory",side_effect=scratch):
    result=unittest.TextTestRunner(verbosity=1).run(unittest.defaultTestLoader.loadTestsFromTestCase(m.EpochTests))
print(json.dumps({"tests":result.testsRun,"failures":len(result.failures),"errors":len(result.errors),"fixture_root":"/tmp","epoch_source_authority_stubbed":True,"production_operations":0}))
raise SystemExit(not result.wasSuccessful())
