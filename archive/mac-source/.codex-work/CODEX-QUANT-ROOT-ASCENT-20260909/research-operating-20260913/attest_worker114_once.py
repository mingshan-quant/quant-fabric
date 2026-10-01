"""One formal read-only SYSTEM routing proof after real release activation."""
import ast
import json
from context import B, run, save

if __name__ == '__main__':
    old=B.parent/'continuation-20260913/attest_routing_once.py'
    tree=ast.parse(old.read_text())
    code=next(ast.literal_eval(n.value) for n in tree.body if isinstance(n,ast.Assign)
              and isinstance(n.targets[0],ast.Name) and n.targets[0].id=='CODE')
    code=code.replace('1.1.23.112','1.1.23.114').replace(
        'root-ascent-20260909-dsh-routing-attestation-20260913',
        'root-ascent-20260909-dsh-routing-attestation-20260913-v114-001')
    result=run(code,80)
    save('worker114-routing-admission.json',result)
    print(json.dumps(result))
