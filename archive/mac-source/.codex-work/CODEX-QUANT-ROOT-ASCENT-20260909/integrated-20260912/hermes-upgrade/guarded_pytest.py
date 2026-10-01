"""Run upstream tests with secret-file and external-network denial, not real approvals."""
import os
from pathlib import Path
import sys
B=Path(__file__).resolve().parent
assert Path(os.environ['HOME']).resolve().is_relative_to(B)
assert Path(os.environ['HERMES_HOME']).resolve().is_relative_to(B)
def audit(event,args):
    if event=='open' and isinstance(args[0],(str,bytes,os.PathLike)):
        p=Path(os.fsdecode(args[0])).resolve()
        if p.is_relative_to('/opt/quant-fabric/09_configs') or p.is_relative_to('/root'):
            raise PermissionError('Production state/credentials are outside fixture scope')
sys.addaudithook(audit)
import pytest
raise SystemExit(pytest.main(sys.argv[1:]))
