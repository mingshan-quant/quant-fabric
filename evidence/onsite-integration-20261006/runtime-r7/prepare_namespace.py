import contextlib
import hashlib
import io
import json
import os
from pathlib import Path

HERE = Path(__file__).resolve().parent
ns = {'__file__':str(HERE/'qualify_construct_r7.py'),'__name__':'qualification_build_only'}
captured = io.StringIO()
with contextlib.redirect_stdout(captured):
    try:
        exec(compile((HERE/'qualify_construct_r7.py').read_bytes(),ns['__file__'],'exec'),ns)
    except SystemExit as error:
        assert error.code == 0
assert ns['result']['status'].endswith('PASS_NOT_ADOPTED')
root = HERE/'namespace-fixture'
root.mkdir(mode=0o700)
for name, body in ns['images'].items():
    p = root/name; p.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
    fd = os.open(p,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
    with os.fdopen(fd,'wb') as stream:stream.write(body)
cfg = ns['images']['09_configs/github-delivery/receiver.json']
receipt = {'schema':'quant-fabric/isolated-binding-fixture/1',
           'qualification_fixture_only':True,'independent_acceptance':False,
           'config_sha256':hashlib.sha256(cfg).hexdigest(),
           'not_a_governance_or_runtime_receipt':True}
(root/'04_reports/github_delivery_receiver_install/receipt.json').write_text(json.dumps(receipt)+'\n')
os.chmod(root/'04_reports/github_delivery_receiver_install/receipt.json',0o600)
(root/'tmp').mkdir(mode=0o700)
print(json.dumps({'namespace_fixture':str(root),'source_images':16,
                  'private_config_exported':False,'production_target_writes':0,
                  'fixture_binding_not_authority':True}))
