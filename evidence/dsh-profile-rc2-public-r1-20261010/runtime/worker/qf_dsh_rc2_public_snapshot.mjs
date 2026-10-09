// Passive public-source inspection. No foreign code import, profile boot or model.
import fs from 'node:fs';
import path from 'node:path';
import {createHash} from 'node:crypto';
import {createRequire} from 'node:module';
import {fileURLToPath} from 'node:url';

const SELF=fileURLToPath(import.meta.url);
const PLAN_SHA='2a08f3e962a53db677006cd1f93fb30a1021cf018cdd2939f9a77f0d8a6c57f2';
const FIXED_INSTALLATION=String.raw`D:\dsh\global\node_modules\@deepseek-ai\dsh`;
const MAX_FILE=524288, MAX_TOTAL=1048576, MAX_RESPONSE=65536;
const sha=b=>createHash('sha256').update(b).digest('hex');
const fail=code=>{throw new Error(code);};
const inside=(root,file)=>{const rel=path.relative(root,file);return rel!==''&&!rel.startsWith('..'+path.sep)&&rel!=='..'&&!path.isAbsolute(rel);};
const same=(a,b)=>process.platform==='win32'?a.toLowerCase()===b.toLowerCase():a===b;

function plain(root,file) {
  root=path.resolve(root);file=path.resolve(file);
  if(!inside(root,file)) fail('QF_PUBLIC_PATH_ESCAPE');
  const parse=path.parse(file);let part=parse.root;
  for(const component of file.slice(parse.root.length).split(path.sep)) {
    if(!component)continue;part=path.join(part,component);
    if(fs.lstatSync(part).isSymbolicLink())fail('QF_PUBLIC_LINK_REJECTED');
  }
  if(!same(fs.realpathSync(file),file))fail('QF_PUBLIC_RESOLVED_PATH_DRIFT');
  return file;
}

function publicRead(root,file,budget) {
  file=plain(root,file);
  const fd=fs.openSync(file,fs.constants.O_RDONLY|(fs.constants.O_NOFOLLOW??0));
  try {
    const before=fs.fstatSync(fd,{bigint:true});
    if(!before.isFile()||before.size>BigInt(MAX_FILE)||before.nlink!==1n)fail('QF_PUBLIC_FILE_CUSTODY');
    if(budget.bytes+Number(before.size)>MAX_TOTAL)fail('QF_PUBLIC_TOTAL_BOUND');
    const raw=Buffer.alloc(Number(before.size));let n=0;
    while(n<raw.length){const got=fs.readSync(fd,raw,n,raw.length-n,null);if(!got)fail('QF_PUBLIC_READ_TRUNCATED');n+=got;}
    const after=fs.fstatSync(fd,{bigint:true});
    if(['dev','ino','size','mtimeNs','ctimeNs','nlink'].some(k=>before[k]!==after[k]))fail('QF_PUBLIC_CHANGED_DURING_READ');
    if(fs.readSync(fd,Buffer.alloc(1),0,1,null)!==0)fail('QF_PUBLIC_READ_GREW');
    budget.bytes+=raw.length;
    return {raw,record:{path:file,size_bytes:raw.length,sha256:sha(raw),links:Number(after.nlink)}};
  } finally {fs.closeSync(fd);}
}

function codeOf(e) {
  if(/^QF_[A-Z0-9_]+$/.test(e?.message??''))return e.message;
  return {ENOENT:'QF_PUBLIC_MISSING',MODULE_NOT_FOUND:'QF_PUBLIC_UNRESOLVED',EACCES:'QF_PUBLIC_UNREADABLE'}[e?.code]??'QF_PUBLIC_INSPECTION_ERROR';
}

function metadataPresence(file) {
  try {
    const st=fs.lstatSync(file,{bigint:true});
    return ['dev','ino','size','mtimeNs','ctimeNs','nlink'].map(k=>String(st[k])).join(':')+':'+st.isSymbolicLink();
  } catch(e) {if(e.code==='ENOENT'||e.code==='ENOTDIR')return 'ABSENT';throw e;}
}

function resolveBound(anchor,name,globalRoot,edges) {
  const req=createRequire(anchor);
  // Do not clear Node's module/path caches. Observe the controlled candidate
  // presence directly, so a newly inserted nested package cannot hide in caches.
  for(const lookup of req.resolve.paths(name)??[]) {
    const file=path.join(lookup,name,'package.json');
    if(inside(globalRoot,file))edges.push({file,presence:metadataPresence(file)});
  }
  return req.resolve(name);
}

export function readPlan() {
  const dir=path.dirname(SELF),result=publicRead(dir,path.join(dir,'qf_dsh_rc2_public_plan.json'),{bytes:0});
  if(result.record.sha256!==PLAN_SHA)fail('QF_PUBLIC_PLAN_DRIFT');
  return JSON.parse(result.raw.toString('utf8'));
}

function packageRoot(entry,expectedName,globalRoot,budget) {
  let dir=path.dirname(plain(globalRoot,entry));
  for(let i=0;i<8&&inside(globalRoot,path.join(dir,'package.json'));i++,dir=path.dirname(dir)) {
    const p=path.join(dir,'package.json');
    if(!fs.existsSync(p))continue;
    const manifest=publicRead(globalRoot,p,budget);
    let meta;try{meta=JSON.parse(manifest.raw.toString('utf8'));}catch{fail('QF_PUBLIC_MANIFEST_PARSE');}
    if(meta.name===expectedName)return {root:dir,meta,manifest};
  }
  fail('QF_PUBLIC_PACKAGE_ROOT_UNBOUND');
}

// The pure function permits isolated fixture roots. The production CLI below has
// no install/home/argv selector and always binds the one observed D installation.
export function inspectPublic(installation,workerRoot,{lateCheck=()=>{}}={}) {
  const plan=readPlan(),globalRoot=path.resolve(installation,'../../..');
  const rows=[],resolutions=[],budget={bytes:0},rechecks=[],edges=[];
  const held={schema:'qf_dsh_rc2_public_snapshot_v1',status:'HELD_PUBLIC_INPUTS',
    model_calls:0,source_evaluated:false,profile_booted:false,credentials_read:false,
    model_execution_authorization:false,runtime_qualified:false,profile_qualified:false,
    installation:installation,files:rows,resolutions,project_files:[],first_failure:null};
  try {
    for(const spec of plan.packages) {
      let root=installation,entry=null;
      if(spec.name!=='@deepseek-ai/dsh') {
        entry=resolveBound(path.join(installation,'package.json'),spec.name,globalRoot,edges);
        root=packageRoot(entry,spec.name,globalRoot,budget).root;
        const expected='lib/index.js';
        if(!same(path.resolve(entry),path.join(root,expected)))fail('QF_PUBLIC_ENTRY_UNEXPECTED');
        resolutions.push({from:'CLI_ANCHOR',specifier:spec.name,entry:entry,package_root:root});
      }
      for(const pin of spec.files) {
        const file=path.join(root,pin.path),got=publicRead(globalRoot,file,budget);
        const row={package:spec.name,relative_path:pin.path,...got.record,
          expected_sha256:pin.sha256,expected_size_bytes:pin.size_bytes,
          match:got.record.sha256===pin.sha256&&got.record.size_bytes===pin.size_bytes};
        rows.push(row);
        if(!row.match)fail('QF_PUBLIC_SOURCE_PIN_MISMATCH');
        rechecks.push({file,root:globalRoot,sha256:pin.sha256,size_bytes:pin.size_bytes});
        if(pin.path==='package.json') {
          const meta=JSON.parse(got.raw.toString('utf8'));
          if(meta.name!==spec.name||meta.version!==spec.version)fail('QF_PUBLIC_PACKAGE_IDENTITY');
          if(spec.name==='@deepseek-ai/dsh'&&JSON.stringify(meta.bin)!==JSON.stringify({dsh:'lib/bin.js'}))fail('QF_PUBLIC_CLI_BIN_IDENTITY');
        }
      }
    }
    // Exact resolution from app-boot can differ from CLI's hoisted resolution.
    const boot=resolutions.find(x=>x.specifier==='@deepseek-ai/dsh-app-boot');
    const fromBoot=resolveBound(boot.entry,'@deepseek-ai/dsh-home-paths',globalRoot,edges);
    const home=resolutions.find(x=>x.specifier==='@deepseek-ai/dsh-home-paths');
    plain(globalRoot,fromBoot);
    resolutions.push({from:'APP_BOOT_ANCHOR',specifier:'@deepseek-ai/dsh-home-paths',entry:fromBoot});
    if(!same(path.resolve(fromBoot),path.resolve(home.entry)))fail('QF_PUBLIC_NESTED_RESOLUTION_MISMATCH');
    // Adjacent project bytes are observed only, never treated as newly accepted pins.
    for(const name of ['qf_research_profile_guard.mjs','qf_research_profile_pins.json']) {
      const file=path.join(workerRoot,name),got=publicRead(workerRoot,file,budget);
      held.project_files.push({relative_path:name,...got.record,qualification:'OBSERVED_NOT_ACCEPTED'});
      rechecks.push({file,root:workerRoot,sha256:got.record.sha256,size_bytes:got.record.size_bytes});
    }
    lateCheck();
    const endBudget={bytes:0};
    for(const pin of rechecks) {
      const got=publicRead(pin.root,pin.file,endBudget);
      if(got.record.sha256!==pin.sha256||got.record.size_bytes!==pin.size_bytes)fail('QF_PUBLIC_SOURCE_DRIFT_BEFORE_RETURN');
    }
    for(const edge of edges)if(metadataPresence(edge.file)!==edge.presence)fail('QF_PUBLIC_RESOLUTION_DRIFT_BEFORE_RETURN');
    held.status='PUBLIC_SOURCE_IDENTITIES_OBSERVED_NOT_PROFILE_QUALIFIED';
    held.public_sources_match=true;
  } catch(e){held.first_failure=codeOf(e);held.public_sources_match=false;}
  held.public_read_bytes=budget.bytes;
  return held;
}

export function fixedCli(argv) {
  if(argv.length!==1||argv[0]!=='--inspect-installed-public')fail('QF_PUBLIC_FIXED_CLI_ONLY');
  if(process.platform!=='win32')fail('QF_PUBLIC_WINDOWS_ONLY');
  if(process.env.NODE_OPTIONS||process.env.NODE_PATH)fail('QF_PUBLIC_NODE_INJECTION_ENV');
  const result=inspectPublic(FIXED_INSTALLATION,path.dirname(SELF));
  const raw=JSON.stringify(result)+'\n';
  if(Buffer.byteLength(raw)>MAX_RESPONSE)fail('QF_PUBLIC_RESPONSE_BOUND');
  process.stdout.write(raw);
  process.exitCode=result.public_sources_match?0:2;
}

if(process.argv[1]&&path.resolve(process.argv[1])===path.resolve(SELF)) {
  try{fixedCli(process.argv.slice(2));}catch(e){
    process.stdout.write(JSON.stringify({schema:'qf_dsh_rc2_public_snapshot_v1',status:'HELD_PUBLIC_INPUTS',
      first_failure:codeOf(e),model_calls:0,source_evaluated:false,credentials_read:false,
      runtime_qualified:false,model_execution_authorization:false})+'\n');process.exitCode=2;
  }
}
