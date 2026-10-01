"""Run current and retained compatibility tests; record exact tested identities."""
import ast
import datetime
import hashlib
import io
import json
from pathlib import Path
import sys
import unittest

HERE=Path(__file__).resolve().parent
sys.dont_write_bytecode=True
sys.path.insert(0,str(HERE))
import test_successor as T

def main():
    output=HERE/sys.argv[1]
    if output.exists() or Path(sys.argv[1]).name!=sys.argv[1]:
        raise ValueError('new_receipt_required')
    pins={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in (HERE/'candidate').glob('*.py')}
    for p in (HERE/'candidate').glob('*.py'):
        ast.parse(p.read_text(),filename=str(p))
    log=io.StringIO()
    current=unittest.TextTestRunner(stream=log,verbosity=2).run(unittest.defaultTestLoader.loadTestsFromModule(T))
    retained=HERE.parent/'abstention-authority-correction/test_authority_reopen.py'
    source=retained.read_text()
    before="data = candidate.read_bytes() if name in {'research_development_supply', 'research_development_governance'} else decode(FIXTURE['sources'][file])"
    after="data = (Path("+repr(str(HERE/'candidate'))+")/file).read_bytes()"
    assert source.count(before)==1
    namespace={'__file__':str(retained),'__name__':'retained_compatibility'}
    exec(compile(source.replace(before,after),str(retained),'exec'),namespace)
    compat=unittest.TextTestRunner(stream=log,verbosity=2).run(
        unittest.defaultTestLoader.loadTestsFromTestCase(namespace['AuthorityReopenTests']))
    result={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'python':sys.version,
        'scope':'BUILDER_ISOLATED_TESTS_NOT_INDEPENDENT_ACCEPTANCE',
        'current_tests':current.testsRun,'compatibility_tests':compat.testsRun,
        'success':current.wasSuccessful() and compat.wasSuccessful(),
        'candidate_sha256':pins,'retained_test_sha256':hashlib.sha256(retained.read_bytes()).hexdigest(),
        'adapter':'Retained fixture unchanged; load all current candidate modules instead of only S/G',
        'fixture_limits':['program_runtime uses captured actual R55 terminal result',
                          'unrelated observed economic dedup keys stubbed; not testing admission quality'],
        'raw_output':log.getvalue(),'paid_model_calls':0,'research_dispatches':0}
    output.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
    print(log.getvalue())
    print(json.dumps({'receipt':str(output),'sha256':hashlib.sha256(output.read_bytes()).hexdigest(),
                      'success':result['success']}))
    return 0 if result['success'] else 1

if __name__=='__main__':raise SystemExit(main())
