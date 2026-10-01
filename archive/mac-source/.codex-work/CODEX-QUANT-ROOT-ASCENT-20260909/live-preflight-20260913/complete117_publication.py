"""Resume the same staged publication after the source inventory transfer gap."""
import ast,json
from context import B,REMOTE,run,save,stage_files

save('publication117/staging-gap.json',{
    'phase':'STAGED_RELEASE_VALIDATION_BEFORE_PUBLICATION',
    'error':'missing staged member Install-WorkerHostScheduledTask.ps1',
    'production_mutation':False,'correction':'complete frozen 26-member staging; same release and CAS'})
paths=[p for p in (B/'publication117/worker-v117').iterdir() if p.is_file()]
save('publication117/member-staging-receipt.json',stage_files(paths))
tree=ast.parse((B/'publish117.py').read_bytes())
assignment=next(n for n in ast.walk(tree) if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='code' for t in n.targets))
code=eval(compile(ast.Expression(assignment.value),'retained-publication-expression','eval'),{'REMOTE':REMOTE})
result=run(code,120)
p=save('publication117/live-publication-transport.json',result)
stage_files([p,B/'publication117/staging-gap.json',B/'complete117_publication.py'])
print(json.dumps(result))
