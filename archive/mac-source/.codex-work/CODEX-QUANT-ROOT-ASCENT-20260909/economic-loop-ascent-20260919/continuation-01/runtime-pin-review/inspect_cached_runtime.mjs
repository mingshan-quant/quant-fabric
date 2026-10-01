import fs from 'node:fs';
import path from 'node:path';
import {createRequire} from 'node:module';
import {fileURLToPath} from 'node:url';
import {createHash} from 'node:crypto';
const B=path.dirname(fileURLToPath(import.meta.url));
const C=path.dirname(B);
const anchor=path.resolve(C,'../../continuation-20260913/worker/test-runtime/package.json');
const req=createRequire(anchor);
const pins=JSON.parse(fs.readFileSync(path.join(C,'worker127-diagnostic/qf_research_profile_pins.json')));
const sha=raw=>createHash('sha256').update(raw).digest('hex');
const packages=[];
for(const item of pins.packages) {
  let root=path.dirname(req.resolve(item.name));
  while(path.dirname(root)!==root) {
    const p=path.join(root,'package.json');
    if(fs.existsSync(p)&&JSON.parse(fs.readFileSync(p)).name===item.name)break;
    root=path.dirname(root);
  }
  const raw=fs.readFileSync(path.join(root,'package.json')),meta=JSON.parse(raw);
  packages.push({name:item.name,version:meta.version,package_sha256:sha(raw),
    dependencies:meta.dependencies??{},peerDependencies:meta.peerDependencies??{},
    optionalDependencies:meta.optionalDependencies??{},engines:meta.engines??{},
    repository:meta.repository??null,
    files:Object.keys(item.files).map(rel=>({path:rel,sha256:sha(fs.readFileSync(path.join(root,rel)))}))});
}
const result={at:new Date().toISOString(),anchor,node:process.version,packages,
  installation_form:'minimal development test-runtime, not installed dsh CLI',
  scope:'READ_ONLY_CACHED_REVIEW_RUNTIME_NOT_WINDOWS_PROOF',model_calls:0};
const raw=JSON.stringify(result,null,2)+'\n';
fs.writeFileSync(path.join(B,'cached-runtime.json'),raw,{flag:'wx'});
console.log(JSON.stringify({path:path.join(B,'cached-runtime.json'),sha256:sha(raw),
  packages:packages.map(({name,version})=>({name,version}))}));
