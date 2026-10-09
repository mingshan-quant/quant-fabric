// Project policy on official --patch / agents.create / tools.restrict / llm/stream APIs.
// It is not an upstream maxSteps setting and never changes a provider or credential.
import fs from 'node:fs';
import path from 'node:path';
import {createHash, randomUUID} from 'node:crypto';
import {createRequire} from 'node:module';
import {fileURLToPath, pathToFileURL} from 'node:url';

export const POLICY = Object.freeze({contract:'qf_research_only_profile_v122', max_requests:1,
  max_tokens:8192, max_output_bytes:131072, timeout_seconds:240, tools:[], retries:0});
export const COMPLETION = Object.freeze({contract:'qf_structured_completion_v130',
  reasoning_effort:'none', response_format:'json_object', thinking:'disabled'});
// The pinned official SDK uses off; the additive API field uses none.
export const ADAPTER_EFFORT = 'off';
const SELF = fileURLToPath(import.meta.url);
const hash = value => createHash('sha256').update(value).digest('hex');
const fail = code => {throw new Error(code);};
const object = x => x !== null && typeof x === 'object' && !Array.isArray(x);
const safeError = e => /^QF_[A-Z0-9_]+$/.test(e?.message ?? '') ? e.message : 'QF_PROFILE_FAILED';
const KEEP = new Set(['@deepseek-ai/cordis-plugin-timer','@deepseek-ai/dsh-llm',
  '@deepseek-ai/dsh-deepseek-llm-api-extensions','@deepseek-ai/dsh-session',
  '@deepseek-ai/dsh-session-log-deepseek','@deepseek-ai/dsh-agent',
  '@deepseek-ai/dsh-agent-default-model','@deepseek-ai/dsh-settings-file',
  '@deepseek-ai/dsh-credentials-local','@deepseek-ai/dsh-llm-pi-ai',
  '@deepseek-ai/dsh-session-persistence-jsonl','@deepseek-ai/dsh-session-projection',
  '@deepseek-ai/dsh-tools','@deepseek-ai/dsh-system-prompt','@deepseek-ai/dsh-agent-loop',
  '@deepseek-ai/dsh-llm-deepseek','@deepseek-ai/dsh-headless/startup']);

function readFile(file) {
  const stat = fs.lstatSync(file);
  if (!stat.isFile() || stat.isSymbolicLink() || stat.size > 4194304) fail('QF_UNBOUNDED_SOURCE');
  return fs.readFileSync(file);
}

export function verifySources(anchor) {
  const req = createRequire(anchor);
  const pinsPath = path.join(path.dirname(SELF), 'qf_research_profile_pins.json');
  const pins = JSON.parse(readFile(pinsPath));
  const observed = [];
  const audit = {schema:'qf_reviewed_source_audit_v1', scope:'PINNED_PUBLIC_PACKAGE_FILES_ONLY',
    model_calls:0, credentials_read:false, packages:[], mismatches:0};
  for (const item of pins.packages) {
    const record = {name:item.name, version:'UNKNOWN', files:[]};
    try {
    let root = path.dirname(req.resolve(item.name));
    while (path.dirname(root) !== root) {
      if (fs.existsSync(path.join(root,'package.json')) &&
          JSON.parse(readFile(path.join(root,'package.json'))).name === item.name) break;
      root = path.dirname(root);
    }
    const meta = JSON.parse(readFile(path.join(root,'package.json')));
    record.version = /^[0-9A-Za-z.+-]{1,80}$/.test(meta.version) ? meta.version : 'UNKNOWN';
    for (const [rel, sha256] of Object.entries(item.files)) {
      if (path.isAbsolute(rel) || rel.split(/[\\/]/).includes('..')) fail('QF_PIN_PATH_INVALID');
      try {
        const raw = readFile(path.join(root,rel)), actual = hash(raw);
        record.files.push({path:rel, expected_sha256:sha256, actual_sha256:actual,
          bytes:raw.length, match:actual===sha256});
        if (actual !== sha256) audit.mismatches++;
      } catch (e) {
        record.files.push({path:rel, expected_sha256:sha256, match:false,
          failure:e.code === 'ENOENT' ? 'MISSING' : safeError(e)});
        audit.mismatches++;
      }
    }
    } catch(e) {
      record.failure = e.code === 'MODULE_NOT_FOUND' ? 'PACKAGE_UNRESOLVED' : safeError(e);
      audit.mismatches++;
    }
    audit.packages.push(record);
    observed.push({name:item.name, files:Object.keys(item.files).length});
  }
  if (audit.mismatches) {
    const error = new Error('QF_REVIEWED_RUNTIME_HASH_MISMATCH');
    error.public_source_audit = audit;
    throw error;
  }
  return {pins_sha256:hash(readFile(pinsPath)), guard_sha256:hash(readFile(SELF)),
    reviewed_packages:observed, actual_execution:'MODEL_FREE_SOURCE_CHECK'};
}

export function overlayFor(entries, config) {
  const ids = new Set(), names = new Set();
  for (const e of entries) {
    if (!object(e) || typeof e.id !== 'string' || typeof e.name !== 'string' ||
        ids.has(e.id) || e.isolate || e.intercept || e.filter || e.name.startsWith('cordis:'))
      fail('QF_PROFILE_SCOPE_UNSUPPORTED');
    ids.add(e.id);
    if (KEEP.has(e.name)) {
      if (names.has(e.name)) fail('QF_DUPLICATE_RUNTIME_OWNER');
      names.add(e.name);
    }
  }
  for (const name of KEEP) if (!names.has(name)) fail('QF_REQUIRED_RUNTIME_OWNER_MISSING');
  const patches = entries.map(e => {
    const p = {id:e.id, disabled:KEEP.has(e.name) ? (e.disabled ?? false) : true};
    if (e.name === '@deepseek-ai/dsh-tools') p.config = {mode:'native',maxParallelSubCalls:1};
    if (e.name === '@deepseek-ai/dsh-agent-loop') p.config = {agents:[],maxParallelToolCalls:1};
    if (e.name === '@deepseek-ai/dsh-system-prompt') p.config = {
      personaPrefix:'Research-only structured response using only the supplied observations.', personaSuffix:''};
    if (e.name === '@deepseek-ai/dsh-session-persistence-jsonl') p.config = {
      root:path.join(config.root,'sessions'), compression:'none'};
    return p;
  });
  patches.push({insert:[{id:'qf-research-only-runner',name:SELF,
    inject:['headlessStartup'],config}]});
  return patches;
}

export async function prepare(input) {
  if (!object(input) || !path.isAbsolute(input.anchor) || !path.isAbsolute(input.root) ||
      !['prompt_sha256','input_sha256','nonce_sha256'].every(k => /^[a-f0-9]{64}$/.test(input[k])))
    fail('QF_PREPARE_INPUT_INVALID');
  const identity = verifySources(input.anchor);
  const req = createRequire(input.anchor);
  const load = async n => import(pathToFileURL(req.resolve(n)));
  const boot = await load('@deepseek-ai/dsh-app-boot');
  const hp = await load('@deepseek-ai/dsh-home-paths');
  const home = hp.resolveDshHome();
  const profile = path.join(home,'profiles','headless');
  const loaded = boot.loadProfileDirectory('qf-research',profile,input.anchor);
  const homePatches = boot.loadOptionalPatches('qf-research',path.join(home,'cordis.patch.yml')) || [];
  const layers = [...loaded.layers.map(l=>l.patches),loaded.patches,homePatches];
  const warning = () => fail('QF_UNRESOLVED_PATCH');
  const entries = boot.composeEntries(layers,warning);
  const config = {...input, policy:POLICY, identity};
  const overlay = overlayFor(entries,config);
  const final = boot.composeEntries([...layers,overlay],warning);
  const active = final.filter(e=>e.disabled!==true);
  if (active.some(e=>!KEEP.has(e.name) && e.name!==SELF)) fail('QF_UNEXPECTED_ACTIVE_PLUGIN');
  const file = path.join(input.root,'research-only-overlay.json');
  fs.writeFileSync(file,JSON.stringify(overlay),{encoding:'utf8',flag:'wx',mode:0o600});
  return {status_ok:true,contract:POLICY.contract, policy:POLICY, ...identity,
    completion_policy:COMPLETION,
    completion_policy_sha256:hash(JSON.stringify(COMPLETION)),
    overlay:file, overlay_sha256:hash(readFile(file)), active_plugins:active.map(e=>e.name===SELF?'qf-research-only-runner':e.name),
    disabled_plugins:entries.filter(e=>!KEEP.has(e.name)).map(e=>e.name),
    provider_config_changed:false, credentials_read_or_copied:false,
    target_behavior:'NOT_RUN', model_calls:0};
}

export function streamBoundary(state, sessionId) {
  return async function* (options, next) {
    const reject = code => {state.boundary_failure=code; fail(code);};
    if (++state.request_attempts > POLICY.max_requests) reject('QF_REQUEST_LIMIT');
    if (options.sessionId !== sessionId || options.maxTokens !== POLICY.max_tokens ||
        (options.tools ?? []).length !== 0 || options.reasoningEffort !== ADAPTER_EFFORT ||
        options.provider !== state.selected_provider || options.model !== state.selected_model)
      reject('QF_REQUEST_POLICY_MISMATCH');
    state.model_requests++;
    state.request_max_tokens = options.maxTokens;
    state.adapter_reasoning_effort = options.reasoningEffort;
    state.request_reasoning_effort = COMPLETION.reasoning_effort;
    let bytes = 0;
    for await (const chunk of next()) {
      if (chunk.type === 'tool-call-delta' ||
          (chunk.type === 'block-start' && chunk.blockType === 'tool-call') ||
          (chunk.type === 'block-end' && chunk.block?.type === 'tool-call')) reject('QF_TOOL_CALL_FORBIDDEN');
      if (chunk.type === 'text-delta' || chunk.type === 'reasoning-delta') {
        if (chunk.type === 'reasoning-delta' && Buffer.byteLength(chunk.text)) reject('QF_NONTHINKING_REASONING_CONTENT');
        bytes += Buffer.byteLength(chunk.text);
        const field = chunk.type === 'text-delta' ? 'text_bytes' : 'reasoning_bytes';
        state[field] = (state[field] ?? 0) + Buffer.byteLength(chunk.text);
        if (bytes > POLICY.max_output_bytes) reject('QF_OUTPUT_BYTE_LIMIT');
      }
      if (chunk.type === 'usage') {
        if (state.usage) reject('QF_DUPLICATE_STREAM_USAGE');
        const output = chunk.usage?.outputTokens;
        if (!Number.isSafeInteger(output) || output < 0 || output > POLICY.max_tokens) reject('QF_USAGE_LIMIT');
        const usage = {};
        for (const key of ['inputTokens','outputTokens','cacheReadTokens','reasoningTokens','totalTokens']) {
          if (chunk.usage[key] === undefined) continue;
          if (!Number.isSafeInteger(chunk.usage[key]) || chunk.usage[key] < 0) reject('QF_USAGE_INVALID');
          usage[key] = chunk.usage[key];
        }
        if (!Number.isSafeInteger(usage.inputTokens) || (usage.reasoningTokens ?? 0) > output)
          reject('QF_USAGE_INVALID');
        if ((usage.reasoningTokens ?? 0) !== 0) reject('QF_NONTHINKING_REASONING_USAGE');
        state.usage = usage;
        state.output_tokens = output;
      }
      if (chunk.type === 'finish') {
        if (state.finish_kind) reject('QF_DUPLICATE_FINISH');
        state.finish_kind = ['stop','max-tokens','tool-calls','error','aborted'].includes(chunk.reason?.kind)
          ? chunk.reason.kind : 'UNKNOWN';
      }
      yield chunk;
    }
    state.output_bytes = bytes;
  };
}

export const name = 'qf-research-only-runner';
export const inject = ['agentDefaultModel','agents','sessions','tools','llm','headlessStartup','deepseekLlmApiExtensions'];

export async function runGuarded(ctx, config, io) {
  if (JSON.stringify(config.policy) !== JSON.stringify(POLICY)) fail('QF_POLICY_CHANGED');
  const identity = verifySources(config.anchor);
  if (identity.guard_sha256 !== config.identity.guard_sha256 || identity.pins_sha256 !== config.identity.pins_sha256)
    fail('QF_GUARD_CHANGED');
  const task = ctx.headlessStartup.task;
  if (hash(task) !== config.prompt_sha256) fail('QF_PROMPT_TRANSPORT_CHANGED');
  const req = createRequire(config.anchor);
  const {createUserMessage} = await import(pathToFileURL(req.resolve('@deepseek-ai/dsh-llm')));
  const {installModelSelection} = await import(pathToFileURL(req.resolve('@deepseek-ai/dsh-agent')));
  const previousSelection = ctx.agentDefaultModel.currentSelection();
  const selection = {...previousSelection, reasoningEffort:ADAPTER_EFFORT};
  const sessionId = `session-${randomUUID()}`;
  const state = {contract:POLICY.contract, input_sha256:config.input_sha256,
    prompt_sha256:config.prompt_sha256, nonce_sha256:config.nonce_sha256, identity,
    request_attempts:0, model_requests:0, completed:false, tool_schemas:0, policy:POLICY};
  Object.assign(state,{completion_policy:COMPLETION, selected_provider:selection.provider,
    completion_policy_sha256:hash(JSON.stringify(COMPLETION)),
    selected_model:selection.model, inherited_reasoning_effort:previousSelection.reasoningEffort ?? 'ADAPTER_DEFAULT',
    session_id:sessionId, wire_requests:0, wire_effort_fields:0});
  // Global call guard covers auxiliary calls too. No title/compaction/retry plugins mount.
  const stop = ctx.on('llm/stream',streamBoundary(state,sessionId));
  let stopFormat, stopEffort;
  try {
    stopEffort = ctx.deepseekLlmApiExtensions.register('reasoning_effort',{prepare(request) {
      const body = request.body;
      if (request.sessionId !== sessionId || body.model !== selection.model || body.max_tokens !== 8192 ||
          Object.hasOwn(body,'reasoning_effort') || body.thinking?.type !== COMPLETION.thinking ||
          (body.tools ?? []).length !== 0 || ++state.wire_effort_fields !== 1) fail('QF_WIRE_EFFORT_POLICY_MISMATCH');
      return {value:COMPLETION.reasoning_effort};
    }});
    stopFormat = ctx.deepseekLlmApiExtensions.register('response_format',{prepare(request) {
      const body = request.body;
      if (request.sessionId !== sessionId || body.model !== selection.model || body.max_tokens !== 8192 ||
          Object.hasOwn(body,'reasoning_effort') || body.thinking?.type !== COMPLETION.thinking ||
          (body.tools ?? []).length !== 0 || ++state.wire_requests !== 1) fail('QF_WIRE_POLICY_MISMATCH');
      state.wire_policy = {model:body.model,max_tokens:body.max_tokens,thinking:body.thinking.type,
        reasoning_effort:COMPLETION.reasoning_effort,response_format:COMPLETION.response_format};
      return {value:{type:COMPLETION.response_format}};
    }});
    const {agent} = await ctx.agents.create({sessionId, meta:{cwd:process.cwd()},
      agentOptions:{provider:selection.provider,model:selection.model,maxTokens:POLICY.max_tokens,
        reasoningEffort:ADAPTER_EFFORT},
      setup(agentCtx) {
        installModelSelection(agentCtx,{current:selection,assembled:undefined});
        agentCtx.tools.presentAs('native');
        agentCtx.tools.restrict({allow:[]});
        agentCtx.tools.guard(() => fail('QF_TOOL_DISPATCH_FORBIDDEN'));
      }});
    await agent.whenIdle();
    const firstSeq = agent.session.seq;
    agent.followup(createUserMessage({content:[{type:'text',text:task}],source:{kind:'user'}}));
    await agent.whenIdle();
    await ctx.sessions.flush(agent.session);
    let text = '', reason;
    for (let seq=firstSeq; seq<agent.session.seq; seq++) {
      const event = agent.session.eventAt(seq);
      if (event.type === 'assistant/message') {
        if (event.data.message.content.some(b=>!['text','reasoning'].includes(b.type))) fail('QF_NON_TEXT_RESPONSE');
        text = event.data.message.content.filter(b=>b.type==='text').map(b=>b.text).join('');
        state.assistant_event_seq = event.seq;
        state.assistant_message_id = event.data.message.id;
      }
      if (event.type === 'turn/end') reason = event.data.reason;
    }
    state.turn_end_kind = reason?.kind ?? 'MISSING';
    if (typeof reason?.error?.code === 'string' && /^[A-Z0-9_]{1,80}$/.test(reason.error.code))
      state.turn_error_code = reason.error.code;
    state.response_text_bytes = Buffer.byteLength(text);
    if (state.boundary_failure) fail(state.boundary_failure);
    if (state.finish_kind === 'max-tokens' || reason?.kind === 'max-tokens') fail('QF_TOKEN_LIMIT_REACHED');
    if (reason?.kind !== 'completed' || state.model_requests !== 1 || state.request_attempts !== 1 ||
        !Number.isSafeInteger(state.output_tokens) || state.finish_kind !== 'stop' || state.wire_requests !== 1 ||
        state.wire_effort_fields !== 1 || (state.usage?.reasoningTokens ?? 0) !== 0)
      fail('QF_TURN_NOT_COMPLETED');
    let parsed;
    try { parsed = JSON.parse(text); } catch { fail('QF_STRUCTURED_OUTPUT_INVALID'); }
    if (!object(parsed)) fail('QF_STRUCTURED_OUTPUT_INVALID');
    state.structured_output_valid = true;
    state.completed = true;
    state.response_sha256 = hash(text+'\n');
    io.stdout.write(text+'\n');
    return state;
  } catch(e) {
    state.failure = safeError(e);
    throw e;
  } finally {
    stopFormat?.();
    stopEffort?.();
    stop();
    fs.writeFileSync(path.join(config.root,'profile-proof.json'),JSON.stringify(state),{flag:'wx',mode:0o600});
  }
}

export function apply(ctx, config) {
  const exit = ctx.get('appExit');
  if (typeof exit !== 'function') fail('QF_EXIT_SERVICE_MISSING');
  Promise.resolve(ctx.get('loader')?.await()).then(()=>runGuarded(ctx,config,{stdout:process.stdout}))
    .then(()=>exit(0),e=>{process.stderr.write(safeError(e)+'\n');exit(1);});
}

if (process.argv[1] && path.resolve(process.argv[1])===SELF) {
  try {
    if (process.argv[2] !== 'prepare') fail('QF_COMMAND_INVALID');
    const raw = fs.readFileSync(0,'utf8');
    if (raw.length>16384) fail('QF_INPUT_LIMIT');
    process.stdout.write(JSON.stringify(await prepare(JSON.parse(raw)))+'\n');
  } catch(e) {
    process.stdout.write(JSON.stringify({status_ok:false,failure_reason:safeError(e),model_calls:0,
      ...(e.public_source_audit ? {public_source_audit:e.public_source_audit} : {})})+'\n');
    process.exitCode=2;
  }
}
