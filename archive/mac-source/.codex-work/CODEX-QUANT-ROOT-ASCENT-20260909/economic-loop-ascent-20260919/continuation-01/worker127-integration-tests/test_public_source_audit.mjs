import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import {pathToFileURL,fileURLToPath} from 'node:url';
import {createHash} from 'node:crypto';
const B=path.dirname(fileURLToPath(import.meta.url));
const source=path.resolve(B,'../worker127-diagnostic');
const anchor=path.resolve(B,'../../../continuation-20260913/worker/test-runtime/package.json');
const original=JSON.parse(fs.readFileSync(path.join(source,'qf_research_profile_pins.json')));
const sourceHash=createHash('sha256').update(fs.readFileSync(anchor)).digest('hex');
const scratch=fs.mkdtempSync(path.join(B,'audit-'));
const results=[];
try {
  for(const mode of ['healthy','two_mismatches','missing_file','missing_package','invalid_path']) {
    const root=path.join(scratch,mode);fs.mkdirSync(root);
    const pins=structuredClone(original);
    if(mode==='two_mismatches') {
      for(const p of pins.packages.slice(0,2)) p.files[Object.keys(p.files)[0]]='0'.repeat(64);
    }
    if(mode==='missing_file') pins.packages[0].files['lib/qf-absent-fixture.js']='0'.repeat(64);
    if(mode==='missing_package') pins.packages.push({name:'@deepseek-ai/qf-absent-fixture',files:{'package.json':'0'.repeat(64)}});
    if(mode==='invalid_path') pins.packages[0].files['../outside-secret']='0'.repeat(64);
    fs.copyFileSync(path.join(source,'qf_research_profile_guard.mjs'),path.join(root,'guard.mjs'));
    fs.writeFileSync(path.join(root,'qf_research_profile_pins.json'),JSON.stringify(pins));
    const mod=await import(pathToFileURL(path.join(root,'guard.mjs')));
    if(mode==='healthy') assert.equal(mod.verifySources(anchor).actual_execution,'MODEL_FREE_SOURCE_CHECK');
    else {
      let caught;try{mod.verifySources(anchor);}catch(e){caught=e;}
      assert.equal(caught?.message,'QF_REVIEWED_RUNTIME_HASH_MISMATCH');
      const a=caught.public_source_audit;
      assert.equal(a.packages.length,pins.packages.length);
      assert.equal(a.mismatches,mode==='two_mismatches'?2:1);
      assert.equal(a.model_calls,0);assert.equal(a.credentials_read,false);
      assert(!JSON.stringify(a).includes(path.dirname(anchor)));
      assert(!JSON.stringify(a).includes('outside-secret'));
      if(mode==='two_mismatches') assert(a.packages.at(-1).files.every(f=>f.match));
    }
    results.push({mode,passed:true});
  }
  assert.equal(createHash('sha256').update(fs.readFileSync(anchor)).digest('hex'),sourceHash);
  console.log(JSON.stringify({cases:results,model_calls:0,network_calls:0,installed_source_changed:false}));
}finally{fs.rmSync(scratch,{recursive:true,force:true});}
