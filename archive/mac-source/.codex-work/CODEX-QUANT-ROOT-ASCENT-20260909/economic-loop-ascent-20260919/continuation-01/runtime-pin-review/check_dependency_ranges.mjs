import fs from 'node:fs';
import path from 'node:path';
import {createRequire} from 'node:module';
import {fileURLToPath} from 'node:url';
import {createHash} from 'node:crypto';
const B=path.dirname(fileURLToPath(import.meta.url));
const anchor=path.join(B,'isolated-runtime/package.json'),req=createRequire(anchor);
const semver=req('semver');
const verified=JSON.parse(fs.readFileSync(path.join(B,'actual-official-verification.json')));
const edges=[];
for(const item of verified.results) {
  const parent=path.join(B,'isolated-runtime/node_modules',item.name,'package.json');
  const meta=JSON.parse(fs.readFileSync(parent));
  const resolver=createRequire(parent);
  for(const [kind,values] of Object.entries({dependencies:meta.dependencies??{},peerDependencies:meta.peerDependencies??{}})) {
    for(const [name,range] of Object.entries(values)) {
      const candidates=(resolver.resolve.paths(name)??[]).map(p=>path.join(p,name,'package.json'));
      const p=candidates.find(p=>fs.existsSync(p));
      const version=p?JSON.parse(fs.readFileSync(p)).version:null;
      const optional=kind==='peerDependencies'&&meta.peerDependenciesMeta?.[name]?.optional===true;
      edges.push({from:item.name,kind,name,range,version,optional,
        satisfied:version!==null?semver.satisfies(version,range):optional});
    }
  }
}
const result={scope:'LOCAL_REFERENCE_RESOLUTION_NOT_FULL_WINDOWS_DEPENDENCY_INVENTORY',
  semver_examples:{caret_rc1_allows_rc2:semver.satisfies('0.1.5-rc.2','^0.1.5-rc.1'),
    exact_rc1_allows_rc2:semver.satisfies('0.1.5-rc.2','0.1.5-rc.1')},
  edges,failed:edges.filter(x=>!x.satisfied),network_calls:0,model_calls:0};
const raw=JSON.stringify(result,null,2)+'\n';
fs.writeFileSync(path.join(B,'dependency-ranges.json'),raw,{flag:'wx'});
console.log(JSON.stringify({sha256:createHash('sha256').update(raw).digest('hex'),edges:edges.length,failed:result.failed}));
