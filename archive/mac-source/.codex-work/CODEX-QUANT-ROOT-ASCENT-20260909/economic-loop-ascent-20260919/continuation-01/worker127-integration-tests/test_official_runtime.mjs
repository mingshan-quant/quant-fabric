import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import {createHash} from 'node:crypto';
import {createRequire} from 'node:module';
import {pathToFileURL,fileURLToPath} from 'node:url';
import {prepare,POLICY,streamBoundary} from '../worker127-diagnostic/qf_research_profile_guard.mjs';

const B=path.dirname(fileURLToPath(import.meta.url));
const anchor=path.resolve(process.argv[2] || path.join(B,'../../../../continuation-20260913/worker/test-runtime/package.json'));
const req=createRequire(anchor);
const {boot,loadOverlayPatches}=await import(pathToFileURL(req.resolve('@deepseek-ai/dsh-app-boot')));
const {LlmAdapter}=await import(pathToFileURL(req.resolve('@deepseek-ai/dsh-llm')));
const hash=x=>createHash('sha256').update(x).digest('hex');
const scratch=fs.mkdtempSync(path.join(B,'native-'));
const home=path.join(scratch,'home');
fs.mkdirSync(path.join(home,'profiles/headless'),{recursive:true});
fs.writeFileSync(path.join(home,'profiles/headless/package.json'),JSON.stringify({private:true,dsh:{profile:{bundles:['@deepseek-ai/dsh-base','@deepseek-ai/dsh-headless'],patchReload:'startup'}}}));
process.env.DSH_HOME=home;
const summary=[];
let captured='';
const stdoutWrite=process.stdout.write.bind(process.stdout);
process.stdout.write=x=>{captured+=x;return true;};
try {
  for (const mode of ['valid','tool','over_tokens','provider_fail','prompt_mutation']) {
    const root=path.join(scratch,mode);fs.mkdirSync(root);
    const task='JSON only. nonce=fixture & < > ^ % ! " Unicode 数据';
    const proof=await prepare({anchor,root,prompt_sha256:hash(task),input_sha256:'a'.repeat(64),nonce_sha256:hash('fixture')});
    assert.equal(proof.status_ok,true);
    assert(!proof.active_plugins.includes('@deepseek-ai/dsh-tool-fs'));
    assert(proof.disabled_plugins.includes('@deepseek-ai/dsh-tool-pwsh'));
    assert(proof.disabled_plugins.includes('@deepseek-ai/dsh-session-title-first-prompt-llm'));
    const patches=loadOverlayPatches('test',proof.overlay);
    // Only provider wiring is a test stub. The official loader, agent, loop,
    // sessions, tools, composition, and production guard are the actual modules.
    for(const id of ['llm-deepseek','llm-pi-ai','credentials','settings']) patches.push({id,disabled:true});
    const base=req.resolve('@deepseek-ai/dsh-base/package.json');
    const headless=req.resolve('@deepseek-ai/dsh-headless/package.json');
    const layers=[...loadOverlayPatches('test',path.join(path.dirname(base),'cordis.patch.yml')),
      ...loadOverlayPatches('test',path.join(path.dirname(headless),'cordis.patch.yml')),...patches];
    const empty=path.join(root,'root.json');fs.writeFileSync(empty,'[]');
    let calls=0, toolExecutions=0, exitResolve;
    const done=new Promise(r=>exitResolve=r);
    class Fixture extends LlmAdapter {
      async *stream(options) {
        calls++;
        assert.equal(options.maxTokens,8192);
        assert.deepEqual(options.tools ?? [],[]);
        if(mode==='provider_fail') throw new Error('fixture failure');
        if(mode==='tool') {
          yield {type:'block-start',index:0,blockType:'tool-call'};
          yield {type:'tool-call-delta',index:0,id:'bad',name:'read_file',argumentsDelta:'{}'};
          yield {type:'finish',reason:{kind:'tool-calls'}};
          return;
        }
        const text=JSON.stringify({fixture:true,large_dsl:'x'.repeat(12000)});
        yield {type:'block-start',index:0,blockType:'text'};
        yield {type:'text-delta',index:0,text};
        yield {type:'block-end',index:0,block:{type:'text',text}};
        yield {type:'usage',usage:{inputTokens:11,outputTokens:mode==='over_tokens'?8193:3000}};
        yield {type:'finish',reason:{kind:'stop'}};
      }
    }
    const ctx=await boot('fixture',empty,layers,c=>{
      c.provide('cmdlineArgs',{get:()=>[mode==='prompt_mutation'?task+'tampered':task]});
      c.provide('appExit',exitResolve);
      c.inject(['llm'],s=>s.llm.registerAdapter(['deepseek-official'],new Fixture()));
      c.inject(['tools'],s=>s.tools.register({name:'read_file',description:'Forbidden test sentinel',
        parameters:{type:'object'},output:{schema:{type:'string'},render:v=>[{type:'text',text:v}]},
        execute:async()=>{toolExecutions++;return 'never read';}}));
    },pathToFileURL(anchor).href);
    const timeout=setTimeout(()=>exitResolve(99),10000);
    const code=await done;clearTimeout(timeout);
    assert.equal(code,mode==='valid'?0:1,mode);
    assert.equal(calls,mode==='prompt_mutation'?0:1,mode);
    assert.equal(toolExecutions,0,mode);
    if(mode==='valid') {
      const receipt=JSON.parse(fs.readFileSync(path.join(root,'profile-proof.json')));
      assert(receipt.completed);
      assert.equal(receipt.request_attempts,1);
      assert.equal(receipt.request_max_tokens,8192);
      assert(fs.readdirSync(path.join(root,'sessions')).length>0);
    }
    await ctx.fiber.dispose();
    summary.push({mode,exit:code,model_stub_calls:calls,tool_executions:toolExecutions});
  }
  const state={request_attempts:0,model_requests:0};
  const guard=streamBoundary(state,'s');
  const opts={sessionId:'s',maxTokens:8192,tools:[]};
  async function* empty(){}
  for await (const x of guard(opts,empty)) {}
  await assert.rejects(async()=>{for await(const x of guard(opts,empty)){}},/QF_REQUEST_LIMIT/);
  const bad={request_attempts:0,model_requests:0};
  await assert.rejects(async()=>{for await(const x of streamBoundary(bad,'s')({...opts,tools:[{name:'read_file'}]},empty)){}},/QF_REQUEST_POLICY_MISMATCH/);
  summary.push({second_request:'REJECTED_BEFORE_PROVIDER',nonempty_tools:'REJECTED_BEFORE_PROVIDER'});
  const corrupt=path.join(scratch,'corrupt');fs.mkdirSync(corrupt);
  fs.copyFileSync(path.join(B,'../worker127-diagnostic/qf_research_profile_guard.mjs'),path.join(corrupt,'qf_research_profile_guard.mjs'));
  const pins=JSON.parse(fs.readFileSync(path.join(B,'../worker127-diagnostic/qf_research_profile_pins.json')));
  const first=Object.keys(pins.packages[0].files)[0];pins.packages[0].files[first]='0'.repeat(64);
  fs.writeFileSync(path.join(corrupt,'qf_research_profile_pins.json'),JSON.stringify(pins));
  const changed=await import(pathToFileURL(path.join(corrupt,'qf_research_profile_guard.mjs')));
  assert.throws(()=>changed.verifySources(anchor),/QF_REVIEWED_RUNTIME_HASH_MISMATCH/);
  summary.push({reviewed_source_mismatch:'REJECTED_BEFORE_PROVIDER'});
  process.stderr.write('QF_NATIVE_TEST_RESULT '+JSON.stringify({status:'PASS',summary,paid_model_calls:0})+'\n');
} finally {
  process.stdout.write=stdoutWrite;
  fs.rmSync(scratch,{recursive:true,force:true});
}
