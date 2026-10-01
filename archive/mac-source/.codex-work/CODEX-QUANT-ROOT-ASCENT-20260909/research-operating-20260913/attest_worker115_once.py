"""One no-model SYSTEM routing diagnostic through existing admission."""
import ast
import json
from context import B, run, save

if __name__ == '__main__':
    tree=ast.parse((B.parent/'continuation-20260913/attest_routing_once.py').read_text())
    code=next(ast.literal_eval(n.value) for n in tree.body if isinstance(n,ast.Assign)
              and isinstance(n.targets[0],ast.Name) and n.targets[0].id=='CODE')
    code=code.replace('1.1.23.112','1.1.23.115').replace(
        'root-ascent-20260909-dsh-routing-attestation-20260913',
        'root-ascent-20260909-dsh-routing-attestation-20260913-v115-001')
    result=run(code,80)
    save('worker115-routing-admission.json',result)
    print(json.dumps(result))
