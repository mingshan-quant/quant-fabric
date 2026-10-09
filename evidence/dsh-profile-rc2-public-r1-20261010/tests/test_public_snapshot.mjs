import fs from 'node:fs';
import path from 'node:path';
import assert from 'node:assert/strict';
import {test} from 'node:test';
import {fileURLToPath} from 'node:url';
import {inspectPublic,readPlan,fixedCli} from '../runtime/worker/qf_dsh_rc2_public_snapshot.mjs';

const HERE=path.dirname(fileURLToPath(import.meta.url));
const originals=JSON.parse(fs.readFileSync(path.join(HERE,'../inputs/OFFICIAL_PUBLIC_BYTES.json')));
const plan=readPlan();
function fixture(fn) {
  const root=fs.mkdtempSync(path.join(HERE,'isolated-public-'));
  const global=path.join(root,'global'),worker=path.join(root,'worker');fs.mkdirSync(worker,{recursive:true});
  const dirs={};
  for(const spec of plan.packages) {
    const dir=path.join(global,'node_modules',spec.name);dirs[spec.name]=dir;
    for(const file of spec.files) {
      const target=path.join(dir,file.path);fs.mkdirSync(path.dirname(target),{recursive:true});
      fs.writeFileSync(target,originals[spec.name+'/'+file.path]);
    }
  }
  fs.writeFileSync(path.join(worker,'qf_research_profile_guard.mjs'),'// SYNTHETIC public guard; never imported\n');
  fs.writeFileSync(path.join(worker,'qf_research_profile_pins.json'),'{}\n');
  const installation=dirs['@deepseek-ai/dsh'];
  try{return fn({root,global,worker,dirs,installation,inspect:options=>inspectPublic(installation,worker,options)});}
  finally{fs.rmSync(root,{recursive:true,force:true});}
}

test('official source byte fixtures resolve without executing CLI/app/SDK or importing foreign code',()=>fixture(f=>{
  const before=fs.readdirSync(f.root),r=f.inspect();
  assert.equal(r.status,'PUBLIC_SOURCE_IDENTITIES_OBSERVED_NOT_PROFILE_QUALIFIED');
  assert.equal(r.files.length,17);assert.equal(r.resolutions.length,5);
  assert.ok(r.files.every(x=>x.match));assert.ok(Buffer.byteLength(JSON.stringify(r))<65536);
  for(const field of ['runtime_qualified','profile_qualified','model_execution_authorization','source_evaluated','profile_booted','credentials_read'])assert.equal(r[field],false);
  assert.equal(r.model_calls,0);assert.deepEqual(fs.readdirSync(f.root),before);
}));
test('tampered version/bin or metadata rejects before any dependency resolution',()=>fixture(f=>{
  const p=path.join(f.installation,'package.json'),m=JSON.parse(fs.readFileSync(p));m.version='0.2.1-alpha.1';m.bin.dsh='evil.js';fs.writeFileSync(p,JSON.stringify(m));
  const r=f.inspect();assert.equal(r.first_failure,'QF_PUBLIC_SOURCE_PIN_MISMATCH');assert.equal(r.resolutions.length,0);assert.equal(r.runtime_qualified,false);
}));
test('CLI entry drift remains rejected despite correct package metadata',()=>fixture(f=>{
  fs.appendFileSync(path.join(f.installation,'lib/bin.js'),'\n');assert.equal(f.inspect().first_failure,'QF_PUBLIC_SOURCE_PIN_MISMATCH');
}));
test('actual nested dependency resolution cannot be substituted by identical top-level bytes',()=>fixture(f=>{
  const nested=path.join(f.dirs['@deepseek-ai/dsh-app-boot'],'node_modules/@deepseek-ai/dsh-home-paths');
  fs.cpSync(f.dirs['@deepseek-ai/dsh-home-paths'],nested,{recursive:true});
  assert.equal(f.inspect().first_failure,'QF_PUBLIC_NESTED_RESOLUTION_MISMATCH');
}));
test('resolved public dependency escaping selected installation is rejected',()=>fixture(f=>{
  const d=f.dirs['@deepseek-ai/dsh-app-boot'],outside=path.join(f.root,'outside-boot');fs.renameSync(d,outside);fs.symlinkSync(outside,d,'junction');
  const r=f.inspect();assert.ok(['QF_PUBLIC_PATH_ESCAPE','QF_PUBLIC_LINK_REJECTED'].includes(r.first_failure));assert.equal(r.public_sources_match,false);
}));
test('hardlinked public source is refused before body read',()=>fixture(f=>{
  const file=path.join(f.installation,'lib/bin.js');fs.linkSync(file,path.join(f.root,'alias.js'));
  assert.equal(f.inspect().first_failure,'QF_PUBLIC_FILE_CUSTODY');
}));
test('source modified after last initial read cannot return a valid observation',()=>fixture(f=>{
  const r=f.inspect({lateCheck:()=>fs.appendFileSync(path.join(f.installation,'package.json'),'\n')});
  assert.equal(r.first_failure,'QF_PUBLIC_SOURCE_DRIFT_BEFORE_RETURN');assert.equal(r.public_sources_match,false);
}));
test('a nested package inserted during observation cannot hide behind Node resolution cache',()=>fixture(f=>{
  const r=f.inspect({lateCheck:()=>{
    const nested=path.join(f.dirs['@deepseek-ai/dsh-app-boot'],'node_modules/@deepseek-ai/dsh-home-paths');
    fs.cpSync(f.dirs['@deepseek-ai/dsh-home-paths'],nested,{recursive:true});
  }});
  assert.equal(r.first_failure,'QF_PUBLIC_RESOLUTION_DRIFT_BEFORE_RETURN');assert.equal(r.public_sources_match,false);
}));
test('adjacent guard drift during final verification is refused',()=>fixture(f=>{
  const r=f.inspect({lateCheck:()=>fs.appendFileSync(path.join(f.worker,'qf_research_profile_guard.mjs'),'changed')});
  assert.equal(r.first_failure,'QF_PUBLIC_SOURCE_DRIFT_BEFORE_RETURN');
}));
test('missing project pins remain explicit; no generated pinset or qualification',()=>fixture(f=>{
  fs.unlinkSync(path.join(f.worker,'qf_research_profile_pins.json'));const r=f.inspect();
  assert.equal(r.first_failure,'QF_PUBLIC_MISSING');assert.equal(r.profile_qualified,false);assert.equal(fs.existsSync(path.join(f.worker,'qf_research_profile_pins.json')),false);
}));
test('missing dependency remains unresolved and never boots a replacement',()=>fixture(f=>{
  fs.rmSync(f.dirs['@deepseek-ai/dsh-app-boot'],{recursive:true});assert.equal(f.inspect().first_failure,'QF_PUBLIC_UNRESOLVED');
}));
test('CLI accepts no arbitrary installation/path/mode arguments',()=>{
  for(const args of [[],['--inspect-installed-public','C:\\'],['--root','D:\\'],['--execute']])assert.throws(()=>fixedCli(args),/QF_PUBLIC_FIXED_CLI_ONLY/);
  if(process.platform!=='win32')assert.throws(()=>fixedCli(['--inspect-installed-public']),/QF_PUBLIC_WINDOWS_ONLY/);
});
test('official rc2 profile has real settings migration and skipped bundle branch; old guard cannot simply add version',()=>{
  const base=originals['@deepseek-ai/dsh-base/cordis.patch.yml'];
  assert.ok(base.includes("name: '@deepseek-ai/dsh-settings'"));assert.equal(base.includes("name: '@deepseek-ai/dsh-settings-file'"),false);
  const boot=originals['@deepseek-ai/dsh-app-boot/lib/index.js'];
  assert.ok(boot.includes('skippedBundles.push'));assert.ok(boot.includes('function loadProfileDirectory'));
  const cli=originals['@deepseek-ai/dsh/lib/profile-boot-BZ2ZjNWi.js'];assert.ok(cli.includes('writeFileSync(join(profile.dir, PROFILE_ROOT_FILENAME)'));
});
