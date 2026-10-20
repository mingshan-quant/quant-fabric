#!/usr/bin/env python3
"""Bounded DeepSeek Harness probes for the QuantFabric worker."""

from __future__ import annotations

import argparse
import gzip
import hashlib
import importlib.metadata
import importlib.util
import io
import json
import ntpath
import os
import platform
import re
import shutil
import stat
import subprocess
import tempfile
import time
import urllib.request
from pathlib import Path


OFFICIAL_REPOSITORY = "deepseek-ai/deepseek-harness"
DEFAULT_RELEASE_TAG = "dsh-v0.1.1-rc.2"
FIXTURE_ID = "qf-dsh-fixed-microstructure-fixture-v1"
BLIND_PROTOCOL = "v81_blind_hypothesis_v1"
FORBIDDEN_OUTCOME_KEY_PARTS = (
    "subsequent_return",
    "forward_return",
    "future_return",
    "realized_return",
    "profit",
    "pnl",
    "outcome",
    "target_label",
    "trade_result",
)


def now_ms() -> int:
    return int(time.time() * 1000)


def run_command(command: list[str], timeout: int = 20, cwd: Path | None = None) -> dict:
    started = now_ms()
    try:
        proc = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout, env=os.environ.copy(), cwd=str(cwd) if cwd else None)
        return {
            "command": [str(x) for x in command], "returncode": proc.returncode,
            "stdout_tail": (proc.stdout or "")[-4000:], "stderr_tail": (proc.stderr or "")[-4000:],
            "duration_ms": max(0, now_ms() - started), "timeout": False,
        }
    except subprocess.TimeoutExpired as exc:
        return {
            "command": [str(x) for x in command], "returncode": 124,
            "stdout_tail": (exc.stdout or "")[-4000:] if isinstance(exc.stdout, str) else "",
            "stderr_tail": (exc.stderr or "")[-4000:] if isinstance(exc.stderr, str) else "",
            "duration_ms": max(0, now_ms() - started), "timeout": True,
        }
    except Exception as exc:
        return {"command": [str(x) for x in command], "returncode": None, "stdout_tail": "", "stderr_tail": f"{type(exc).__name__}: {exc}", "duration_ms": max(0, now_ms() - started), "timeout": False}


def dsh_candidate_paths() -> list[Path]:
    """Resolve the official launcher without assuming the SYSTEM PATH.

    The worker runs as SYSTEM while the interactive installer may have placed
    the npm shim in a user profile. Only standard Windows Node/npm locations
    are inspected; no package is installed and no arbitrary filesystem walk is
    performed.
    """
    candidates: list[Path] = []
    discovered = shutil.which("dsh")
    if discovered:
        candidates.append(Path(discovered))
    for raw in (
        os.environ.get("APPDATA", ""),
        os.environ.get("LOCALAPPDATA", ""),
        os.environ.get("ProgramFiles", ""),
        os.environ.get("ProgramFiles(x86)", ""),
    ):
        if raw:
            base = Path(raw)
            candidates.extend(base / "npm" / name for name in ("dsh.cmd", "dsh.exe", "dsh.ps1"))
            candidates.extend(base / "nodejs" / name for name in ("dsh.cmd", "dsh.exe"))
    users = Path(os.environ.get("SystemDrive", "C:")) / "Users"
    try:
        profiles = sorted((p for p in users.iterdir() if p.is_dir()), key=lambda p: str(p).lower())
    except OSError:
        profiles = []
    for profile in profiles:
        for rel in (
            Path("AppData/Roaming/npm/dsh.cmd"),
            Path("AppData/Roaming/npm/dsh.exe"),
            Path("AppData/Local/npm/dsh.cmd"),
            Path("AppData/Local/npm/dsh.exe"),
            Path("AppData/Local/pnpm/dsh.cmd"),
            Path("scoop/shims/dsh.cmd"),
        ):
            candidates.append(profile / rel)
    unique: list[Path] = []
    seen: set[str] = set()
    for path in candidates:
        key = str(path).lower()
        if key in seen:
            continue
        seen.add(key)
        if path.is_file():
            unique.append(path)
    return unique


def resolve_dsh() -> Path | None:
    paths = dsh_candidate_paths()
    return paths[0] if paths else None


def dsh_command(path: Path, *args: str) -> list[str]:
    command = [str(path), *args]
    if path.suffix.lower() in {".cmd", ".bat"}:
        # Use CALL so cmd.exe keeps a quoted batch path intact when it contains
        # spaces. Passing the path as a bare /c argument splits C:\\Program Files.
        return ["cmd.exe", "/d", "/c", "call", str(path), *args]
    if path.suffix.lower() == ".ps1":
        return ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", *command]
    return command


def batch_safe_prompt(text: str) -> str:
    """Preserve prompt semantics without cmd.exe redirection operators.

    npm's Windows launcher is a batch shim. `call` parses its arguments a
    second time, so comparison operators in the model prompt can become shell
    redirections before Node starts.
    """
    replacements = (
        ("<=", " less_than_or_equal_to "),
        (">=", " greater_than_or_equal_to "),
        ("<", " less_than "),
        (">", " greater_than "),
        ("&", " and "),
        ("|", " or "),
        ("^", " caret "),
        ("%", " percent "),
        ("!", "."),
    )
    result = text
    for source, replacement in replacements:
        result = result.replace(source, replacement)
    return result


def dsh_resolution() -> dict:
    candidates = dsh_candidate_paths()
    path = candidates[0] if candidates else None
    return {
        "available": path is not None,
        "path": str(path) if path else "",
        "path_sha256": hashlib.sha256(str(path.resolve()).encode()).hexdigest() if path else "",
        "file_sha256": hashlib.sha256(path.read_bytes()).hexdigest() if path else "",
        "candidate_count": len(candidates),
        "candidates": [str(item) for item in candidates],
    }


def command_info(command: str, *args: str) -> dict:
    path = resolve_dsh() if command == "dsh" else (Path(shutil.which(command)) if shutil.which(command) else None)
    if not path:
        return {"available": False, "path": ""}
    return {"available": True, "path": str(path), "path_sha256": hashlib.sha256(str(path.resolve()).encode()).hexdigest(), "probe": run_command(dsh_command(path, *args), timeout=20)}


def npm_global_packages() -> dict:
    npm = shutil.which("npm")
    if not npm:
        return {"available": False, "deepseek_packages": {}}
    result = run_command([npm, "list", "-g", "--depth=0", "--json"], timeout=30)
    try:
        packages = json.loads(result.get("stdout_tail") or "{}").get("dependencies") or {}
    except Exception:
        packages = {}
    return {
        "available": True, "returncode": result.get("returncode"),
        "deepseek_packages": {n: v.get("version", "") for n, v in packages.items() if "deepseek" in n.lower() or n.lower() == "dsh"},
        "probe_stderr_tail": result.get("stderr_tail", ""),
    }


def python_package_state() -> dict:
    versions = {}
    for name in ("deepseek-harness-sdk", "deepseek_harness"):
        try:
            versions[name] = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            versions[name] = ""
        except Exception as exc:
            versions[name] = f"ERROR:{type(exc).__name__}"
    return {"module_spec_present": bool(importlib.util.find_spec("deepseek_harness")), "distribution_versions": versions, "python_version": platform.python_version()}


def web_ui_probe() -> dict:
    request = urllib.request.Request("http://127.0.0.1:3080/", headers={"User-Agent": "quant-fabric-dsh-attestation/1"})
    try:
        with urllib.request.urlopen(request, timeout=3) as response:
            body = response.read(4096)
            return {"reachable": True, "status": int(getattr(response, "status", 200)), "bytes_sampled": len(body), "content_sha256": hashlib.sha256(body).hexdigest()}
    except Exception as exc:
        return {"reachable": False, "reason": f"{type(exc).__name__}: {exc}"}


def attestation() -> dict:
    dsh = command_info("dsh", "--version")
    dsh_path = resolve_dsh()
    help_probe = run_command(dsh_command(dsh_path, "--help"), timeout=20) if dsh_path else {"skipped": True}
    return {
        "probe_version": 1, "official_repository": OFFICIAL_REPOSITORY, "declared_release_tag": DEFAULT_RELEASE_TAG,
        "platform": platform.platform(), "python": python_package_state(), "dsh_command": dsh, "dsh_resolution": dsh_resolution(), "dsh_help": help_probe,
        "npm_global": npm_global_packages(), "web_ui": web_ui_probe(), "api_key_present": bool(os.environ.get("DEEPSEEK_API_KEY")),
        "side_effects": "none: no install, no write outside probe temp roots, no exchange or trading call",
    }


# This fixed program uses only the installed version's non-booting composition
# API. In particular, loadProfile/prepareProfile/dump-config are NOT invoked.
ROUTING_PROGRAM = r'''
const fs = require('node:fs');
const path = require('node:path');
const crypto = require('node:crypto');
const {createRequire} = require('node:module');
const {pathToFileURL} = require('node:url');
const send = process.stdout.write.bind(process.stdout);
process.stdout.write = process.stderr.write = () => true;
for (const k of ['log','warn','error','info','debug']) console[k] = () => {};
const digest = b => crypto.createHash('sha256').update(b).digest('hex');
let stage = 'PROGRAM_INPUT';
let homeResolution;
const probeFailures = new WeakSet();
const fail = code => {const error=new Error(code);probeFailures.add(error);throw error};
const map = x => x !== null && typeof x === 'object' && !Array.isArray(x);
const records = new Map();
const versions = {};
let bytes = 0;
function regular(p, optional=false, config=false) {
  p = path.resolve(p);
  if (config) {
    for (let q=p;;q=path.dirname(q)) {
      try { if (fs.lstatSync(q).isSymbolicLink()) fail('CONFIG_LINK_REFUSED'); }
      catch(e) { if(e.code!=='ENOENT') throw e; }
      if (path.dirname(q)===q) break;
    }
  }
  let st;
  try {st=fs.lstatSync(p, {bigint:true})}
  catch(e) {if(optional && e.code==='ENOENT') return {path:p,sha256:null,bytes:0}; throw e}
  if (!st.isFile() || st.size>4194304n) fail('NOT_BOUNDED_REGULAR_FILE');
  const raw=fs.readFileSync(p);
  const post=fs.lstatSync(p, {bigint:true});
  if (String(st.ino)!==String(post.ino) || String(st.mtimeNs)!==String(post.mtimeNs)
      || String(st.ctimeNs)!==String(post.ctimeNs) || BigInt(raw.length)!==st.size)
    fail('SOURCE_CHANGED_DURING_READ');
  return {path:p,sha256:digest(raw),bytes:raw.length,ino:String(st.ino),mtime:String(st.mtimeNs),
          ctime:String(st.ctimeNs),realpath:fs.realpathSync(p),raw};
}
function read(p, optional=false, config=false) {
  const r=regular(p,optional,config);
  if(records.has(r.path)) {
    if(records.get(r.path).sha256!==r.sha256) fail('SOURCE_CHANGED_DURING_READ');
  } else {
    bytes+=r.bytes;
    if(records.size>=40 || bytes>16777216) fail('READ_SET_LIMIT');
    records.set(r.path,{...r,optional,config,raw:undefined});
  }
  return r.raw;
}
function stable() {
  for (const r of records.values()) {
    const now=regular(r.path,r.optional,r.config);
    for (const k of ['sha256','ino','mtime','ctime','realpath'])
      if(r[k]!==now[k]) fail('SOURCE_CHANGED_DURING_READ');
  }
}
function plainRoute(r) {
  if(!map(r) || Object.keys(r).some(k=>!['provider','model','reasoningEffort'].includes(k)))
    fail('ROUTE_SHAPE_UNSUPPORTED');
  if(r.provider!=='deepseek-official') fail('PROVIDER_NOT_OFFICIAL_ROUTE');
  if(!['deepseek-flash','deepseek-v4-pro','deepseek-v4-flash','deepseek-chat','deepseek-reasoner'].includes(r.model))
    fail('MODEL_ID_NOT_REVIEWED');
  if(r.reasoningEffort!==undefined && !['none','minimal','low','medium','high','xhigh','max','ultra'].includes(r.reasoningEffort))
    fail('REASONING_ID_NOT_REVIEWED');
  return {...r};
}
async function inspect(input) {
  const {anchor,launcher,installation}=input;
  stage='INSTALLATION_IDENTITY';
  if(installation) {
    const baseRoles=['launcher','package','entry','node'];
    const roles=Array.isArray(installation.files)
      ?installation.files.map(item=>map(item)?item.role:null):[];
    const allowedRoles=roles.length===5 ? [...baseRoles,'delegate_launcher']:baseRoles;
    if(!Array.isArray(installation.files) || ![4,5].includes(roles.length)
       || new Set(roles).size!==roles.length
       || allowedRoles.some(role=>!roles.includes(role)))
      fail('INSTALLATION_INPUT_CONTRACT_FAILED');
    for(const item of installation.files) {
      if(!map(item) || !allowedRoles.includes(item.role)
         || !/^[a-f0-9]{64}$/.test(item.sha256)) fail('INSTALLATION_INPUT_CONTRACT_FAILED');
      // Node is streamed and revalidated by the parent, outside the config read budget.
      if(item.role!=='node' && digest(read(item.path))!==item.sha256)
        fail('INSTALLATION_CHANGED_BEFORE_COMPOSITION');
    }
    const selected=installation.files.find(f=>f.role==='node');
    if(!selected || fs.realpathSync(process.execPath)!==fs.realpathSync(selected.path))
      fail('NODE_EXECUTION_IDENTITY_MISMATCH');
  }
  const app=JSON.parse(read(anchor).toString('utf8'));
  if(app.name!=='@deepseek-ai/dsh' || app.version!=='0.1.5-rc.1' || app.bin?.dsh!=='lib/bin.js')
    fail('INSTALLED_DSH_VERSION_OR_ENTRY_UNREVIEWED');
  read(path.join(path.dirname(anchor),app.bin.dsh));
  if(launcher) read(launcher);
  const req=createRequire(anchor);
  function dep(name, from=req) {
    const entry=from.resolve(name);
    read(entry);
    if(name.startsWith('@deepseek-ai/dsh-')) {
      let dir=path.dirname(entry), found=false;
      for(let i=0;i<4;i++,dir=path.dirname(dir)) {
        const mf=path.join(dir,'package.json');
        if(!fs.existsSync(mf)) continue;
        const meta=JSON.parse(read(mf).toString('utf8'));
        if(meta.name!==name) continue;
        const reviewed=name==='@deepseek-ai/dsh-home-paths'
          ?['0.1.5-rc.1','0.1.5-rc.2']:['0.1.5-rc.1'];
        if(!reviewed.includes(meta.version)) fail('INSTALLED_COMPONENT_VERSION_UNREVIEWED');
        versions[name]=meta.version; found=true; break;
      }
      if(!found) fail('INSTALLED_COMPONENT_MANIFEST_MISSING');
    }
    return entry;
  }
  const bootFile=dep('@deepseek-ai/dsh-app-boot');
  const homeFile=dep('@deepseek-ai/dsh-home-paths',createRequire(bootFile));
  stage='OFFICIAL_HOME_RESOLUTION';
  const homePaths=await import(pathToFileURL(homeFile));
  if(typeof homePaths.resolveDshHome!=='function' || typeof homePaths.defaultDshHome!=='function')
    fail('INSTALLED_HOME_RESOLVER_API_UNAVAILABLE');
  const override=process.env.DSH_HOME;
  const explicit=typeof override==='string' && override.trim().length>0;
  // Preserve the existing local-absolute override gate. Only an unset/blank
  // override gains the official OS-home default, never a directory search.
  if(explicit && (!path.isAbsolute(override) || /^[/\\]{2}/.test(override)))
    fail('EXPLICIT_LOCAL_DSH_HOME_REQUIRED');
  const home=homePaths.resolveDshHome();
  if(typeof home!=='string' || !path.isAbsolute(home) || /^[/\\]{2}/.test(home))
    fail('RESOLVED_LOCAL_DSH_HOME_REQUIRED');
  homeResolution={contract:'official_single_home_resolution_v113',
    basis:explicit?'OFFICIAL_ENV_DSH_HOME':'OFFICIAL_NODE_HOMEDIR_DEFAULT',
    home_identity_sha256:digest(home),resolver_sha256:records.get(path.resolve(homeFile)).sha256,
    override_present:explicit,profile_search:false,home_created:false};
  const profile=path.join(home,'profiles','headless');
  const settingsFile=dep('@deepseek-ai/dsh-settings-file');
  const defaultFile=dep('@deepseek-ai/dsh-agent-default-model');
  const yamlFile=dep('yaml',createRequire(settingsFile));
  const yaml=await import(pathToFileURL(yamlFile));
  const boot=await import(pathToFileURL(bootFile));
  if(typeof boot.loadProfileDirectory!=='function' || typeof boot.composeEntries!=='function')
    fail('INSTALLED_COMPOSER_API_UNAVAILABLE');
  function doc(raw, patches=false) {
    if(raw===undefined) return undefined;
    const d=yaml.parseDocument(raw.toString('utf8'),{prettyErrors:false,uniqueKeys:true});
    if(d.errors.length) fail('CONFIG_PARSE_OR_DUPLICATE_KEY');
    let count=0;
    yaml.visit(d,(_key,node)=>{
      if(++count>15000) fail('YAML_NODE_LIMIT');
      if(yaml.isAlias(node) || node?.anchor) fail('YAML_ALIAS_REFUSED');
      if(!patches && node?.tag && !['str','int','float','null','bool','map','seq'].map(t=>'tag:yaml.org,2002:'+t).includes(node.tag))
        fail('SETTINGS_TAG_REFUSED');
    });
    return d;
  }
  stage='PROFILE_IDENTITY';
  const manifestRaw=read(path.join(profile,'package.json'),false,true);
  const manifest=doc(manifestRaw).toJS({maxAliasCount:0});
  const bundles=manifest.dsh?.profile?.bundles;
  if(!Array.isArray(bundles) || bundles.length===0 || bundles.length>8 || new Set(bundles).size!==bundles.length)
    fail('PROFILE_BUNDLE_LIST_INVALID');
  if(JSON.stringify(bundles)===JSON.stringify(['@deepseek-ai/dsh-base','@deepseek-ai/dsh-web-app','@deepseek-ai/dsh-headless']))
    fail('PROFILE_REQUIRES_OFFICIAL_NORMALIZATION');
  for(const name of bundles) {
    if(!/^@deepseek-ai\/dsh-[a-z0-9-]+$/.test(name)) fail('UNREVIEWED_BUNDLE_NAME');
    const dir=boot.resolveBundleDir('qf-route',name,anchor,profile);
    const bm=doc(read(path.join(dir,'package.json'))).toJS({maxAliasCount:0});
    const rel=bm.dsh?.bundle?.patch;
    if(typeof rel!=='string' || path.isAbsolute(rel) || rel.split(/[/\\]/).includes('..'))
      fail('BUNDLE_PATCH_PATH_INVALID');
    doc(read(path.join(dir,rel)),true);
  }
  doc(read(path.join(profile,'cordis.patch.yml'),true,true),true);
  doc(read(path.join(home,'cordis.patch.yml'),true,true),true);
  // The existing three model handlers launch in a NEW empty workspace. Their
  // project .env is absent. Resolving with cwd=home applies only the same home
  // file below the inherited process values, without creating a probe folder
  // or incorrectly importing the Worker installation directory's .env.
  read(path.join(home,'.env'),true,true);
  stage='OFFICIAL_ENVIRONMENT_VALIDATION';
  let warning=false;
  boot.loadLayeredEnv('qf-route',home,()=>{warning=true});
  if(warning) fail('ENV_LAYER_READ_FAILED');
  stage='OFFICIAL_PROFILE_COMPOSITION';
  const loaded=boot.loadProfileDirectory('qf-route',profile,anchor);
  const homePatches=boot.loadOptionalPatches('qf-route',path.join(home,'cordis.patch.yml')) || [];
  const entries=boot.composeEntries([...loaded.layers.map(l=>l.patches),loaded.patches,homePatches],()=>{warning=true});
  if(warning) fail('UNRESOLVED_PROFILE_PATCH');
  // Current official base/headless is flat. Nested scopes/includes need their
  // own injection-scope proof; do not mistake a name match for the root route.
  if(!Array.isArray(entries) || entries.length>500 || entries.some(e=>
     !map(e) || typeof e.name!=='string'
     || (e.disabled!==true && e.name.startsWith('cordis:'))))
    fail('COMPOSITION_SCOPE_UNSUPPORTED');
  const active=entries.filter(e=>e.disabled!==true);
  function row(name,required=true) {
    const found=active.filter(e=>e.name===name);
    if(found.length!==1 && (required || found.length)) fail('ROUTE_OWNER_MISSING_OR_AMBIGUOUS');
    if(found.some(e=>![undefined,true,false].includes(e.disabled) || e.isolate || e.intercept || e.filter))
      fail('ROUTING_ROW_RUNTIME_CONDITION_UNSUPPORTED');
    return found[0];
  }
  const defaultRow=row('@deepseek-ai/dsh-agent-default-model');
  const settingsRow=row('@deepseek-ai/dsh-settings-file',false);
  if(!map(defaultRow.config) || Object.keys(defaultRow.config).some(k=>!['provider','model'].includes(k)))
    fail('COMPOSITION_MODEL_SCHEMA_UNSUPPORTED');
  const composition=plainRoute(defaultRow.config);
  let selected=composition, settingsDocument, settingsRaw, settingsPath;
  stage='SETTINGS_RESOLUTION';
  if(settingsRow) {
    const cfg=settingsRow.config || {};
    if(!map(cfg) || Object.keys(cfg).some(k=>!['path','dshHome','watch','debounceMs'].includes(k)))
      fail('SETTINGS_PROVIDER_CONFIG_UNSUPPORTED');
    if((cfg.path!==undefined && typeof cfg.path!=='string') || (cfg.dshHome!==undefined && typeof cfg.dshHome!=='string'))
      fail('DYNAMIC_SETTINGS_LOCATION_REFUSED');
    if((cfg.watch!==undefined && typeof cfg.watch!=='boolean') ||
       (cfg.debounceMs!==undefined && (typeof cfg.debounceMs!=='number' || !Number.isFinite(cfg.debounceMs) || cfg.debounceMs<0)))
      fail('SETTINGS_PROVIDER_CONFIG_UNSUPPORTED');
    settingsPath=path.resolve(cfg.path ?? path.join(cfg.dshHome ?? home,'settings.yaml'));
    if(path.resolve(settingsPath)!==path.resolve(path.join(home,'settings.yaml')))
      fail('CUSTOM_SETTINGS_LOCATION_REQUIRES_REVIEW');
    settingsRaw=read(settingsPath,true,true);
    settingsDocument=doc(settingsRaw);
    const settings=settingsDocument?.toJS({maxAliasCount:0}) ?? {};
    if(!map(settings)) fail('SETTINGS_ROOT_NOT_MAP');
    const section=settings['agent-default-model'];
    if(section!==undefined) {
      if(!map(section)) fail('MODEL_SETTINGS_NOT_MAP');
      selected=plainRoute({...composition,...section});
    }
  }
  let migration={decision:'KEEP_FLASH',write_required:false};
  if(selected.model!=='deepseek-flash') {
    migration={decision:'MODEL_ONLY_MIGRATION_CANDIDATE',write_required:true,executed:false,
      expected_model:selected.model,target_model:'deepseek-flash',provider_unchanged:true,
      activation_gate:'SEPARATE_PINNED_SETTINGS_CAS_AND_NO_ACTIVE_FROZEN_CALLS_REQUIRED'};
    if(!settingsDocument || !settingsDocument.getIn(['agent-default-model','model'],true)
       || !yaml.isScalar(settingsDocument.getIn(['agent-default-model','model'],true))) {
      migration.decision='MODEL_SETTINGS_LEAF_MISSING_REQUIRES_EXPLICIT_PATCH';
    } else {
      const scalar=settingsDocument.getIn(['agent-default-model','model'],true);
      const [start,end]=scalar.range;
      const text=settingsRaw.toString('utf8');
      const next=text.slice(0,start)+JSON.stringify('deepseek-flash')+text.slice(end);
      const oldObject=settingsDocument.toJS(), nextObject=doc(Buffer.from(next)).toJS();
      nextObject['agent-default-model'].model=oldObject['agent-default-model'].model;
      if(JSON.stringify(oldObject)!==JSON.stringify(nextObject)) fail('MODEL_ONLY_DIFF_NOT_PROVEN');
      migration.expected_settings_sha256=digest(settingsRaw);
      migration.candidate_settings_sha256=digest(Buffer.from(next));
      migration.edit='one scalar span only; no file written; raw candidate retained nowhere';
    }
  }
  stage='READ_SET_REVALIDATION';
  if(homePaths.resolveDshHome()!==home) fail('HOME_IDENTITY_CHANGED_DURING_PROBE');
  stable();
  const sources=[...records.values()].map(r=>({path_sha256:digest(r.path),sha256:r.sha256,bytes:r.bytes}));
  return {status_ok:true,schema_version:'qf_dsh_effective_routing_v1',profile:'headless',
    dsh_version:app.version,home_identity_sha256:digest(home),install_identity_sha256:digest(anchor),
    component_versions:versions,home_resolution:homeResolution,
    node_execution:{version:process.version,exec_path_sha256:digest(process.execPath)},
    configured_default_selection:selected,composition_default_selection:composition,
    selection_basis:settingsRow?'official_composition_then_settings_namespace':'official_composition_no_settings_provider',
    loaded_model:'NOT_BOOTED',requested_model:'NO_NEW_MODEL_REQUEST',returned_model:'NO_NEW_MODEL_RESPONSE',
    per_session_selection:'NOT_INSPECTED_NO_SESSION_RESUMED',
    applicable_consumer:'existing helper fresh headless calls with session-persistence-only overlay',
    project_environment:'empty new workspace as constructed by the unchanged model handlers; not a resumed or interactive session',
    endpoint_and_credentials:'NOT_ATTESTED_NOT_MODIFIED',
    read_set_sha256:digest(JSON.stringify(sources)),sources,migration,
    no_model_call:true,read_only:true,config_writes:0,read_set_bytes:bytes};
}
(async()=>{
  try {
    const raw=fs.readFileSync(0,'utf8');
    if(raw.length>8192) fail('PROGRAM_INPUT_LIMIT');
    const result=await inspect(JSON.parse(raw));
    send(JSON.stringify(result)+'\n');
  } catch(e) {
    // Parser and OS error messages can contain secrets. Only our finite
    // error-code grammar and fixed stage leave this process.
    const reason=probeFailures.has(e) && /^[A-Z][A-Z0-9_]{3,100}$/.test(e.message||'')
      ?e.message:'INSTALLED_CONFIG_PROBE_FAILED';
    send(JSON.stringify({status_ok:false,schema_version:'qf_dsh_effective_routing_v1',
      failure_reason:reason,failure_stage:stage,
      home_resolution:homeResolution || null,
      next_action:stage==='PROFILE_IDENTITY' && e.code==='ENOENT'
        ?'VERIFY_EXISTING_SYSTEM_HEADLESS_PROFILE_AT_RESOLVED_HOME_NO_SEARCH_OR_CREATION'
        :['EACCES','EPERM'].includes(e.code)?'VERIFY_SYSTEM_READ_ACCESS_TO_RESOLVED_PROBE_INPUT'
        :'REVIEW_PINNED_INPUT_AT_FAILURE_STAGE_NO_AUTOMATIC_MUTATION',
      runtime_error_code:['ENOENT','EACCES','EPERM','ERR_MODULE_NOT_FOUND','MODULE_NOT_FOUND'].includes(e.code)?e.code:null,
      no_model_call:true,read_only:true,
      loaded_model:'NOT_BOOTED',requested_model:'NO_NEW_MODEL_REQUEST',returned_model:'NO_NEW_MODEL_RESPONSE'})+'\n');
    process.exitCode=2;
  }
})();
'''


def _is_system_process() -> bool:
    """Check the Windows token SID, not a producer-controlled environment name."""
    if os.name != "nt":
        return False
    import ctypes
    from ctypes import wintypes
    advapi = ctypes.WinDLL("advapi32", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    advapi.OpenProcessToken.argtypes = (wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE))
    advapi.GetTokenInformation.argtypes = (wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD))
    advapi.ConvertSidToStringSidW.argtypes = (ctypes.c_void_p, ctypes.POINTER(wintypes.LPWSTR))
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
    kernel.LocalFree.argtypes = (ctypes.c_void_p,)
    handle = wintypes.HANDLE()
    if not advapi.OpenProcessToken(kernel.GetCurrentProcess(), 8, ctypes.byref(handle)):
        return False
    sid_text = wintypes.LPWSTR()
    try:
        length = wintypes.DWORD()
        advapi.GetTokenInformation(handle, 1, None, 0, ctypes.byref(length))
        if not 0 < length.value <= 4096:
            return False
        buffer = ctypes.create_string_buffer(length.value)
        if not advapi.GetTokenInformation(handle, 1, buffer, length, ctypes.byref(length)):
            return False
        sid = ctypes.cast(buffer, ctypes.POINTER(ctypes.c_void_p))[0]
        if not advapi.ConvertSidToStringSidW(sid, ctypes.byref(sid_text)):
            return False
        return sid_text.value == "S-1-5-18"
    finally:
        if sid_text:
            kernel.LocalFree(ctypes.cast(sid_text, ctypes.c_void_p))
        kernel.CloseHandle(handle)


class RoutingIdentityError(ValueError):
    pass


def _routing_local_path(value: str) -> str:
    """Only bounded local Windows paths, never UNC/devices/ADS or shell input."""
    if not isinstance(value, str) or len(value) > 1024 or len(re.split(r"[/\\]", value)) > 32:
        raise RoutingIdentityError("LOCAL_ABSOLUTE_PATH_REQUIRED")
    drive, tail = ntpath.splitdrive(value)
    if (not re.fullmatch(r"[A-Za-z]:", drive) or not tail.startswith(("\\", "/"))
            or any(c in value for c in '\x00\r\n"%!*?<>|')
            or ":" in tail or any(x in (".", "..") or x.endswith((" ", "."))
                                  for x in re.split(r"[/\\]", tail) if x)):
        raise RoutingIdentityError("LOCAL_ABSOLUTE_PATH_REQUIRED")
    return ntpath.normpath(value)


def _routing_file(path: str, limit: int, keep: bool = False) -> dict:
    """No link traversal; bounded streaming identity and before/after checks."""
    p = Path(_routing_local_path(path))
    for parent in (p, *p.parents):
        st = parent.lstat()
        if stat.S_ISLNK(st.st_mode) or getattr(st, "st_file_attributes", 0) & 0x400:
            raise RoutingIdentityError("INSTALLATION_REPARSE_POINT_REQUIRES_REVIEW")
    before = p.stat()
    if not stat.S_ISREG(before.st_mode) or not 0 < before.st_size <= limit:
        raise RoutingIdentityError("INSTALLATION_FILE_SIZE_OR_TYPE_INVALID")
    signature = lambda s: (s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns)
    total, hasher, parts = 0, hashlib.sha256(), []
    with p.open("rb") as stream:
        if signature(os.fstat(stream.fileno())) != signature(before):
            raise RoutingIdentityError("INSTALLATION_CHANGED_DURING_READ")
        while chunk := stream.read(min(1024 * 1024, limit + 1 - total)):
            total += len(chunk)
            if total > limit:
                raise RoutingIdentityError("INSTALLATION_FILE_SIZE_OR_TYPE_INVALID")
            hasher.update(chunk)
            if keep:
                parts.append(chunk)
        after = os.fstat(stream.fileno())
    if signature(before) != signature(after) or signature(before) != signature(p.stat()):
        raise RoutingIdentityError("INSTALLATION_CHANGED_DURING_READ")
    result = {"path": str(p), "sha256": hasher.hexdigest(), "bytes": total,
              "signature": signature(before), "limit": limit}
    if keep:
        result["raw"] = b"".join(parts)
    return result


def _routing_shim_target(raw: bytes) -> str:
    """Recognize the whole npm Node CMD grammar, never execute the shim."""
    if len(raw) > 8192:
        raise RoutingIdentityError("NPM_SHIM_SIZE_LIMIT")
    try:
        lines = [line.strip() for line in raw.decode("utf-8-sig").splitlines() if line.strip()]
    except UnicodeError:
        raise RoutingIdentityError("NPM_SHIM_ENCODING_UNREVIEWED") from None
    head = ['@echo off', 'goto start', ':find_dp0', 'set dp0=%~dp0', 'exit /b',
            ':start', 'setlocal', 'call :find_dp0', 'if exist "%dp0%\\node.exe" (',
            'set "_prog=%dp0%\\node.exe"', ') else (', 'set "_prog=node"', ')']
    # npm/cmd-shim v6.0.2 places PATHEXT inside ELSE/SETLOCAL. Later
    # templates place it after ENDLOCAL. Recognize only these whole templates.
    branch_head = head[:-1] + ['set pathext=%pathext:;.js;=;%', ')']
    lowered = [line.lower() for line in lines]
    branch_form = len(lines) == 15 and lowered[:-1] == branch_head
    if not branch_form and not (len(lines) == 14 and lowered[:-1] == head):
        raise RoutingIdentityError("NPM_SHIM_GRAMMAR_UNREVIEWED")
    match = re.fullmatch(r'endlocal & goto #_undefined_# 2>nul \|\| title %comspec% & '
                         r'(?:set pathext=%pathext:;.js;=;% & )?"%_prog%" +"%dp0%\\([^"]+)" %\*', lines[-1], re.IGNORECASE)
    if not match:
        raise RoutingIdentityError("NPM_SHIM_GRAMMAR_UNREVIEWED")
    if branch_form and ' & set pathext=' in lowered[-1]:
        raise RoutingIdentityError("NPM_SHIM_MIXED_TEMPLATE_UNREVIEWED")
    target = match.group(1).replace("/", "\\")
    parts = target.split("\\")
    # npm permits a relative target outside a bin directory. Bound that traversal
    # to two explicit ancestors and require a reviewed package/entry below it.
    up = 0
    while parts and parts[0] == "..":
        up += 1
        parts.pop(0)
    if (up > 2 or not parts or len(parts) > 16
            or any(not re.fullmatch(r"[a-zA-Z0-9_@.+-]+", p) or p in (".", "..") for p in parts)
            or [p.lower() for p in parts[-4:]] != ['@deepseek-ai', 'dsh', 'lib', 'bin.js']
            or 'node_modules' not in [p.lower() for p in parts]):
        raise RoutingIdentityError("NPM_SHIM_TARGET_UNREVIEWED")
    return target


def _routing_launcher_lexical_facts(raw: bytes) -> list:
    """Diagnostic fixed vocabulary only; not a parser or an execution permit."""
    words = {'@echo', 'echo', 'off', 'call', 'node', 'node.exe', 'exit', '/b', '/d',
             'cd', 'pushd', 'popd', 'setlocal', 'endlocal', 'set', 'rem', 'if', 'not', 'defined', 'dsh_home',
             'enabledelayedexpansion', 'disabledelayedexpansion',
             'enableextensions', 'disableextensions', '%*', '%errorlevel%',
             '--profile', 'headless', '--no-warnings', '--enable-source-maps'}
    facts = []
    for raw_line in raw.splitlines()[:64]:
        try:
            line = raw_line.decode('ascii').strip()
        except UnicodeError:
            facts.append({'tokens': ['NON_ASCII_REDACTED']})
            continue
        tokens = []
        for token in re.findall(r'"[^"\r\n]*"|\S+', line)[:32]:
            quoted = token.startswith('"') and token.endswith('"')
            value = token[1:-1] if quoted else token
            lower = value.lower().replace('/', '\\')
            if value.lower() in words:
                kind = value.lower()
            elif re.fullmatch(r'[a-z]:\\[^\r\n"<>|&!%^]+', lower):
                if lower.endswith('\\node.exe'):
                    kind = 'ABSOLUTE_NODE_PATH'
                elif lower.endswith('\\@deepseek-ai\\dsh\\lib\\bin.js'):
                    kind = 'ABSOLUTE_DSH_ENTRY_PATH'
                else:
                    kind = 'ABSOLUTE_OTHER_PATH_REDACTED'
            elif lower.startswith('%~dp0') or lower.startswith('%dp0%'):
                kind = 'LAUNCHER_RELATIVE_PATH_REDACTED'
            elif value.startswith('%') and value.endswith('%'):
                kind = 'ENV_EXPANSION_REDACTED'
            elif '=' in value:
                kind = 'ASSIGNMENT_REDACTED'
            else:
                kind = 'OTHER_REDACTED'
            tokens.append({'kind': kind, 'quoted': quoted})
        facts.append({'tokens': tokens, 'tokens_truncated': len(re.findall(r'"[^"\r\n]*"|\S+', line)) > 32})
    return facts


def _routing_launcher_structure(raw: bytes) -> dict:
    """Fixed vocabulary only: never return wrapper text, tokens or literal paths."""
    physical = raw.split(b"\n")
    if physical and physical[-1] == b"":
        physical.pop()
    kinds = []
    for line in physical[:64]:
        line = line.removesuffix(b"\r").strip(b" \t")
        lower = line.lower()
        if not line:
            kind = "BLANK"
        elif any(c < 32 and c != 9 or c > 126 for c in line):
            kind = "NON_ASCII_OR_CONTROL"
        elif lower == b"@echo off":
            kind = "ECHO_OFF"
        elif lower == b"setlocal":
            kind = "SETLOCAL"
        elif lower == b"exit /b":
            kind = "EXIT_BARE"
        elif lower.startswith((b"set ", b"set\t")):
            kind = "ENV_ASSIGNMENT_OR_SET_COMMAND"
        elif re.fullmatch(rb'"[^"\r\n]+"[ \t]+"[^"\r\n]+"[ \t]+%\*', line):
            kind = "QUOTED_PAIR_FORWARD_ARGS"
        elif lower.startswith(b":"):
            kind = "LABEL"
        else:
            kind = "OTHER_UNREVIEWED"
        kinds.append(kind)
    return {"schema_version": "qf_cmd_structure_v1", "sha256": hashlib.sha256(raw).hexdigest(),
            "bytes": len(raw), "line_count": len(physical), "line_kinds": kinds,
            "omitted_line_count": max(0, len(physical) - len(kinds)),
            "lexical_facts": _routing_launcher_lexical_facts(raw),
            "lexical_facts_authorize_execution": False}


def _routing_home_delegate_spec(lines):
    """One declarative home default and one literal delegate; not a CMD interpreter."""
    body = []
    for line in lines:
        if re.match(r"rem[ \t]", line, re.IGNORECASE):
            # Never invoke CMD or the relay. Arrows and expansion-looking text
            # in a REM annotation are data; command chains/continuations fail.
            if any(c in line for c in '&|^'):
                raise RoutingIdentityError("CMD_RELAY_COMMENT_UNREVIEWED")
        else:
            body.append(line)
    if len(body) != 2:
        return None
    home = re.fullmatch(r'if[ \t]+not[ \t]+defined[ \t]+DSH_HOME[ \t]+set[ \t]+(?:"DSH_HOME=([^"\r\n]+)"|DSH_HOME=([^"\r\n]+))', body[0], re.IGNORECASE)
    call = re.fullmatch(r'call[ \t]+"([^"\r\n]+)"[ \t]+%\*', body[1], re.IGNORECASE)
    if not home or not call:
        return None
    values = (home.group(1) or home.group(2), call.group(1))
    if any(any(c in value for c in '\t&|<>^%!;"') for value in values):
        raise RoutingIdentityError("CMD_RELAY_LITERAL_UNREVIEWED")
    home_path, delegate = (_routing_local_path(value) for value in values)
    if ntpath.basename(delegate).lower() != 'dsh.cmd':
        raise RoutingIdentityError("CMD_RELAY_TARGET_UNREVIEWED")
    return {"grammar": "CONDITIONAL_HOME_DSH_RELAY_V1", "home_absolute": home_path,
            "delegate_absolute": delegate}


def _routing_launcher_spec(raw: bytes) -> dict:
    """Whole-file declarative templates; never execute a wrapper or its CALL."""
    try:
        target = _routing_shim_target(raw)
    except RoutingIdentityError:
        pass
    else:
        last_line = [line.strip().lower() for line in raw.decode('utf-8-sig').splitlines() if line.strip()][-1]
        return {"grammar": "NPM_CMD_V1", "entry_relative": target,
                "node_search_strip_js": ' & set pathext=' in last_line}
    if not raw or len(raw) > 8192:
        raise RoutingIdentityError("CMD_LAUNCHER_SIZE_UNREVIEWED")
    # Literal paths must not depend on CMD codepage, expansion or continuation.
    if any(c < 32 and c not in (9, 10, 13) or c > 126 for c in raw):
        raise RoutingIdentityError("CMD_LITERAL_ENCODING_UNREVIEWED")
    text = raw.decode("ascii").replace("\r\n", "\n")
    if "\r" in text:
        raise RoutingIdentityError("CMD_LITERAL_LINE_ENDING_UNREVIEWED")
    lines = [line.strip(" \t") for line in text.split("\n") if line.strip(" \t")]
    if not lines or lines.pop(0).lower() != "@echo off":
        raise RoutingIdentityError("CMD_LAUNCHER_GRAMMAR_UNREVIEWED")
    relay = _routing_home_delegate_spec(lines)
    if relay is not None:
        return relay
    if lines and lines[0].lower() == "setlocal":
        lines.pop(0)
    # Bare EXIT /B preserves status; explicit codes / %ERRORLEVEL% are not this template.
    if lines and lines[-1].lower() == "exit /b":
        lines.pop()
    if len(lines) != 1:
        raise RoutingIdentityError("CMD_LAUNCHER_GRAMMAR_UNREVIEWED")
    call = re.fullmatch(r'"([^"\r\n]+)"[ \t]+"([^"\r\n]+)"[ \t]+%\*', lines[0])
    if not call:
        raise RoutingIdentityError("CMD_LAUNCHER_GRAMMAR_UNREVIEWED")
    paths = call.groups()
    if any(any(c in path for c in "\t&^") for path in paths):
        raise RoutingIdentityError("CMD_LITERAL_PATH_UNREVIEWED")
    node, entry = (_routing_local_path(path) for path in paths)
    if (ntpath.basename(node).lower() != "node.exe" or
            [p.lower() for p in entry.split("\\")[-4:]] != ["@deepseek-ai", "dsh", "lib", "bin.js"]):
        raise RoutingIdentityError("CMD_LITERAL_TARGET_UNREVIEWED")
    return {"grammar": "LITERAL_NODE_DSH_CMD_V1", "node_absolute": node, "entry_absolute": entry}


def _routing_json(raw: bytes) -> dict:
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise RoutingIdentityError("PACKAGE_DUPLICATE_KEY")
            result[key] = value
        return result
    try:
        result = json.loads(raw, object_pairs_hook=unique)
    except (UnicodeError, json.JSONDecodeError):
        raise RoutingIdentityError("PACKAGE_JSON_INVALID") from None
    if not isinstance(result, dict):
        raise RoutingIdentityError("PACKAGE_JSON_INVALID")
    return result


def _routing_cmd_node(environ: dict, cwd: str, need_current: bool, exists, strip_js: bool) -> str | None:
    """The fixed npm `node` fallback: cmd current-directory and PATHEXT order."""
    raw_path = environ.get("PATH", "")
    raw_ext = environ.get("PATHEXT", ".COM;.EXE;.BAT;.CMD")
    if len(raw_path) > 32768 or len(raw_path.split(";")) > 64 or len(raw_ext) > 256:
        raise RoutingIdentityError("PROCESS_SEARCH_LIMIT")
    # Use the exact cmd-shim textual substitution, not a different extension policy.
    if strip_js:
        raw_ext = re.sub(r";\.JS;", ";", raw_ext, flags=re.IGNORECASE)
    extensions = raw_ext.split(";")
    if len(extensions) > 16 or any(not re.fullmatch(r"\.[a-zA-Z0-9]{1,8}", x) for x in extensions):
        raise RoutingIdentityError("PATHEXT_GRAMMAR_UNREVIEWED")
    directories = ([cwd] if need_current else []) + [p for p in raw_path.split(";") if p]
    for directory in directories:
        if directory.startswith('"') and directory.endswith('"'):
            directory = directory[1:-1]
        directory = _routing_local_path(directory)
        for extension in extensions:
            candidate = ntpath.join(directory, "node" + extension)
            if exists(candidate):
                return candidate
    return None


def _routing_node_lookup(strip_js: bool) -> str | None:
    import ctypes
    from ctypes import wintypes
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    need = kernel.NeedCurrentDirectoryForExePathW
    need.argtypes, need.restype = (wintypes.LPCWSTR,), wintypes.BOOL
    return _routing_cmd_node(os.environ, str(Path.cwd()), bool(need("node")),
                             lambda p: _routing_exists(p, regular_only=True), strip_js)


def _routing_exists(path: str, regular_only: bool = False) -> bool:
    try:
        st = Path(_routing_local_path(path)).stat()
    except FileNotFoundError:
        return False
    return stat.S_ISREG(st.st_mode) if regular_only else True


def _routing_installation(environ: dict, which, read_file, exists, observed=None, node_lookup=None) -> dict:
    """Read-only resolution with injectable filesystem boundaries for fixtures."""
    observed = observed if observed is not None else {}
    for key in ("PATH", "PATHEXT"):
        raw = environ.get(key, "")
        if len(raw) > 32768 or len(raw.split(";")) > 64:
            raise RoutingIdentityError("PROCESS_SEARCH_LIMIT")
    def remember(role, record):
        observed[role] = {"path_sha256": hashlib.sha256(record["path"].encode()).hexdigest(),
                          "sha256": record["sha256"], "bytes": record["bytes"]}
    selected = which("dsh")
    basis = "PROCESS_PATH"
    if not selected:
        basis = "STANDARD_SYSTEM_LOCATION_NOT_PATH"
        for key in ("ProgramFiles", "ProgramFiles(x86)"):
            if environ.get(key):
                candidate = _routing_local_path(ntpath.join(environ[key], "nodejs", "dsh.cmd"))
                if exists(candidate):
                    selected = candidate
                    break
    if not selected:
        raise RoutingIdentityError("NO_LAUNCHER_IN_BOUNDED_DISCOVERY")
    launcher = _routing_local_path(selected)
    if ntpath.splitext(launcher)[1].lower() != ".cmd":
        raise RoutingIdentityError("SELECTED_LAUNCHER_TYPE_UNREVIEWED")
    try:
        shim = read_file(launcher, 8192, True)
    except FileNotFoundError:
        raise RoutingIdentityError("SELECTED_LAUNCHER_MISSING") from None
    remember("launcher", shim)
    observed["launcher_basis"] = basis
    observed["launcher_structure"] = _routing_launcher_structure(shim["raw"])
    spec = _routing_launcher_spec(shim["raw"])
    selected_grammar = spec['grammar']
    launcher_files = [("launcher", shim)]
    leaf_launcher = launcher
    overrides = {}
    home_selection = {"basis": "INHERITED_OR_NATIVE_DEFAULT"}
    if spec['grammar'] == 'CONDITIONAL_HOME_DSH_RELAY_V1':
        leaf_launcher = spec['delegate_absolute']
        if ntpath.normcase(leaf_launcher) == ntpath.normcase(launcher):
            raise RoutingIdentityError("CMD_RELAY_CYCLE_FORBIDDEN")
        homes = [v for k, v in environ.items() if k.upper() == 'DSH_HOME']
        if len(homes) > 1:
            raise RoutingIdentityError('CMD_RELAY_HOME_ENVIRONMENT_AMBIGUOUS')
        inherited = homes[0] if homes else ''
        selected_home = _routing_local_path(inherited or spec['home_absolute'])
        overrides = {'DSH_HOME': selected_home}
        home_selection = {'basis': 'INHERITED_DSH_HOME' if inherited else 'RELAY_DECLARED_DEFAULT',
                          'path_sha256': hashlib.sha256(selected_home.encode()).hexdigest(),
                          'scope': 'CHILD_PROCESS_ONLY_NO_CONFIG_WRITE'}
        observed['home_selection'] = home_selection
        try:
            delegate = read_file(leaf_launcher, 8192, True)
        except FileNotFoundError:
            raise RoutingIdentityError('CMD_RELAY_TARGET_MISSING') from None
        remember('delegate_launcher', delegate)
        observed['delegate_launcher_structure'] = _routing_launcher_structure(delegate['raw'])
        spec = _routing_launcher_spec(delegate['raw'])
        if spec['grammar'] == 'CONDITIONAL_HOME_DSH_RELAY_V1':
            raise RoutingIdentityError('CMD_NESTED_RELAY_FORBIDDEN')
        launcher_files.append(('delegate_launcher', delegate))
    if spec["grammar"] == "LITERAL_NODE_DSH_CMD_V1":
        entry = spec["entry_absolute"]
        node = spec["node_absolute"]
        node_basis = "LITERAL_ABSOLUTE_NODE_NO_FALLBACK"
    else:
        entry = _routing_local_path(ntpath.normpath(ntpath.join(ntpath.dirname(leaf_launcher), spec["entry_relative"])))
        node = ntpath.join(ntpath.dirname(leaf_launcher), "node.exe")
        node_basis = "SHIM_ADJACENT_NODE"
        if not exists(node):
            node_basis = "SHIM_FALLBACK_PROCESS_COMMAND_SEARCH"
            # Keep cmd's CWD/PATHEXT precedence and the selected npm template's JS removal.
            strip_js = spec['node_search_strip_js']
            node = node_lookup(strip_js) if node_lookup else which("node")
            if not node:
                raise RoutingIdentityError("NODE_NOT_FOUND_IN_SHIM_FALLBACK_SEARCH")
    anchor = ntpath.join(ntpath.dirname(ntpath.dirname(entry)), "package.json")
    node = _routing_local_path(node)
    if ntpath.basename(node).lower() != "node.exe":
        raise RoutingIdentityError("NODE_FALLBACK_SHADOW_REQUIRES_REVIEW")
    observed["node_basis"] = node_basis
    observed["node_selected_path_sha256"] = hashlib.sha256(node.encode()).hexdigest()
    try:
        package = read_file(anchor, 262144, True)
    except FileNotFoundError:
        raise RoutingIdentityError("SHIM_DECLARED_PACKAGE_MISSING") from None
    remember("package", package)
    app = _routing_json(package["raw"])
    if (app.get("name") != "@deepseek-ai/dsh" or app.get("version") != "0.1.5-rc.1"
            or app.get("bin") != {"dsh": "lib/bin.js"}):
        raise RoutingIdentityError("INSTALLED_DSH_VERSION_OR_ENTRY_UNREVIEWED")
    try:
        script = read_file(entry, 4194304, True)
    except FileNotFoundError:
        raise RoutingIdentityError("SHIM_DECLARED_ENTRY_MISSING") from None
    remember("entry", script)
    if script["raw"].splitlines()[0].rstrip() != b"#!/usr/bin/env node":
        raise RoutingIdentityError("DSH_ENTRY_SHEBANG_UNREVIEWED")
    try:
        executable = read_file(node, 134217728, False)
    except FileNotFoundError:
        raise RoutingIdentityError("SELECTED_NODE_MISSING") from None
    remember("node", executable)
    files = [dict(r, role=role) for role, r in
             launcher_files + [("package", package), ("entry", script), ("node", executable)]]
    for r in files:
        r.pop("raw", None)
    return {"contract": "qf_dsh_launcher_resolution_v4", "files": files,
            "launcher_grammar": selected_grammar, "delegate_grammar": spec['grammar'],
            "environment_overrides": overrides, "home_selection": home_selection,
            "launcher_basis": basis, "node_basis": node_basis,
            "node": node, "anchor": anchor, "launcher": launcher,
            "dsh_version": app["version"], "user_profile_search": False,
            "npm_prefix_query": "NOT_NEEDED_SHIM_DECLARED_TARGET_IS_AUTHORITATIVE",
            "package_authenticity": "OBSERVED_HASH_AND_REVIEWED_METADATA_NOT_SIGNATURE_VERIFICATION"}


def effective_routing_attestation() -> dict:
    """SYSTEM's current official default selection, NOT a paid request probe."""
    base = {"schema_version": "qf_dsh_effective_routing_v1", "status_ok": False,
            "no_model_call": True, "read_only": True, "loaded_model": "NOT_BOOTED",
            "requested_model": "NO_NEW_MODEL_REQUEST", "returned_model": "NO_NEW_MODEL_RESPONSE"}
    try:
        if os.name != "nt":
            return dict(base, failure_reason="WINDOWS_SYSTEM_RECEIVER_REQUIRED")
        if not _is_system_process():
            return dict(base, failure_reason="SYSTEM_PROCESS_IDENTITY_REQUIRED")
        base["process_identity"] = {"account": "SYSTEM", "token_sid": "S-1-5-18"}
        if any(os.environ.get(k) for k in ("NODE_OPTIONS", "NODE_PATH")):
            return dict(base, failure_reason="NODE_INJECTION_ENVIRONMENT_REQUIRES_REVIEW")
        # Preserve process lookup; no user-profile walk, npm invocation or boot.
        base["installation_observations"] = {}
        install = _routing_installation(os.environ, shutil.which, _routing_file, _routing_exists,
                                        base["installation_observations"], _routing_node_lookup)
        public = {k: v for k, v in install.items() if k not in ("node", "anchor", "launcher", "files", "environment_overrides")}
        public["files"] = [{"role": r["role"], "path_sha256": hashlib.sha256(r["path"].encode()).hexdigest(),
                            "sha256": r["sha256"], "bytes": r["bytes"]} for r in install["files"]]
        base["installation_identity"] = public
        request = {"anchor": install["anchor"], "launcher": install["launcher"],
                   "installation": {"files": install["files"]}, "cwd": str(Path.cwd())}
        child_env = {k:v for k,v in os.environ.items() if not install['environment_overrides'] or k.upper() != 'DSH_HOME'}
        child_env.update(install['environment_overrides'])
        proc = subprocess.run([install["node"], "-e", ROUTING_PROGRAM], input=json.dumps(request),
                              capture_output=True, text=True, encoding="utf-8", errors="replace",
                              timeout=30, env=child_env, cwd=str(Path.cwd()))
        if len(proc.stdout or "") > 32768:
            return dict(base, failure_reason="PROBE_OUTPUT_LIMIT")
        payload = json.loads(proc.stdout or "{}")
        if not isinstance(payload, dict) or payload.get("schema_version") != base["schema_version"]:
            return dict(base, failure_reason="PROBE_OUTPUT_CONTRACT_FAILED")
        if proc.returncode != 0 and payload.get("status_ok"):
            return dict(base, failure_reason="PROBE_EXIT_CONTRACT_FAILED")
        for old in install["files"]:
            new = _routing_file(old["path"], old["limit"])
            if any(new[k] != old[k] for k in ("sha256", "bytes", "signature")):
                return dict(base, failure_reason="INSTALLATION_CHANGED_DURING_PROBE")
        fresh = _routing_installation(os.environ, shutil.which, _routing_file, _routing_exists,
                                      node_lookup=_routing_node_lookup)
        if fresh != install:
            return dict(base, failure_reason="LAUNCHER_RESOLUTION_CHANGED_DURING_PROBE")
        payload["installation_identity"] = public
        payload["installation_observations"] = base["installation_observations"]
        payload["helper_sha256"] = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
        payload["process_identity"] = {"account": "SYSTEM", "token_sid": "S-1-5-18",
                                       "node_binary_sha256": install["files"][-1]["sha256"]}
        return payload
    except subprocess.TimeoutExpired:
        return dict(base, failure_reason="ROUTING_PROBE_TIMEOUT")
    except RoutingIdentityError as exc:
        return dict(base, failure_reason=str(exc), failure_stage="INSTALLATION_IDENTITY",
                    next_action="REVIEW_SELECTED_INSTALLATION_FACTS_NO_AUTOMATIC_REPAIR")
    except PermissionError:
        return dict(base, failure_reason="INSTALLATION_READ_ACCESS_DENIED_NOT_ABSENCE")
    except FileNotFoundError:
        return dict(base, failure_reason="INSTALLATION_PATH_DISAPPEARED_DURING_PROBE")
    except Exception:
        return dict(base, failure_reason="ROUTING_PROBE_INPUT_OR_RUNTIME_ERROR")


def fixed_prompt() -> str:
    fixture = {"fixture_id": FIXTURE_ID, "rows": [
        {"asset": "BNB/USDT:USDT", "t": 1, "ret_1": 0.002, "funding_bps": 1.2, "oi_delta": 0.008, "taker_imbalance": 0.21},
        {"asset": "BNB/USDT:USDT", "t": 2, "ret_1": -0.004, "funding_bps": 3.1, "oi_delta": -0.019, "taker_imbalance": -0.34},
        {"asset": "BNB/USDT:USDT", "t": 3, "ret_1": 0.001, "funding_bps": 2.8, "oi_delta": -0.011, "taker_imbalance": -0.18},
    ]}
    return "This is a research-only capability canary. Do not use tools, files, shell, network, exchange data, credentials, or trading actions. Do not invent observations. Return exactly one JSON object with keys mechanism_class, directional_bias, abstain, evidence_used, and uncertainty. evidence_used must be a list of fixture field names. The only input is this fixed fixture: " + json.dumps(fixture, separators=(",", ":"))


def extract_json(text: str) -> dict:
    text = (text or "").strip()
    for candidate in (text, text[text.find("{"):text.rfind("}") + 1] if "{" in text and "}" in text else ""):
        try:
            value = json.loads(candidate)
            return value if isinstance(value, dict) else {}
        except Exception:
            continue

    # DSH may prefix/suffix its final answer with renderer output. Decode every
    # structurally valid object and retain the outermost object ending latest.
    decoder = json.JSONDecoder()
    best = None
    best_rank = (-1, -1)
    for index, character in enumerate(text):
        if character != "{":
            continue
        try:
            value, consumed = decoder.raw_decode(text[index:])
        except ValueError:
            continue
        if not isinstance(value, dict):
            continue
        rank = (index + consumed, consumed)
        if rank > best_rank:
            best = value
            best_rank = rank
    return best or {}


def outcome_leakage_paths(value, path: str = "$") -> list[str]:
    """Return model-visible paths that reveal post-event outcomes."""
    leaks: list[str] = []
    if isinstance(value, dict):
        for key, child in value.items():
            normalized = str(key).strip().lower().replace("-", "_")
            child_path = f"{path}.{key}"
            if normalized.startswith("ret_") or any(
                part in normalized for part in FORBIDDEN_OUTCOME_KEY_PARTS
            ):
                leaks.append(child_path)
                continue
            leaks.extend(outcome_leakage_paths(child, child_path))
    elif isinstance(value, list):
        for index, child in enumerate(value):
            leaks.extend(outcome_leakage_paths(child, f"{path}[{index}]"))
    return leaks


def _token_int(record: dict, *keys: str) -> int:
    for key in keys:
        value = record.get(key)
        if value is None:
            continue
        try:
            return int(value)
        except (TypeError, ValueError):
            try:
                return int(float(value))
            except (TypeError, ValueError):
                continue
    return 0


def _iter_usage_records(value):
    """Find usage objects in a session event without assuming one envelope shape."""
    if isinstance(value, dict):
        for key, child in value.items():
            if str(key).lower() in {"usage", "token_usage", "tokenusage"} and isinstance(child, dict):
                yield child
            yield from _iter_usage_records(child)
    elif isinstance(value, list):
        for child in value:
            yield from _iter_usage_records(child)


def _usage_values(record):
    """Normalize official disjoint TokenUsage; reasoning is a subset of output."""
    if not isinstance(record, dict):
        raise ValueError("invalid_usage_object")
    def count(*keys):
        value = next((record[k] for k in keys if k in record), 0)
        if type(value) is not int or value < 0:
            raise ValueError("invalid_token_count")
        return value
    cache = count("cacheReadTokens", "cache_read_tokens", "cache_read_input_tokens")
    output = count("outputTokens", "completion_tokens", "output_tokens", "completionTokens")
    prompt = count("inputTokens", "prompt_tokens", "input_tokens", "promptTokens")
    if "inputTokens" in record:
        prompt += cache
    reasoning = count("reasoningTokens", "reasoning_tokens")
    total = count("totalTokens", "total_tokens") if any(k in record for k in ("totalTokens", "total_tokens")) else prompt + output
    if reasoning > output or cache > prompt or total != prompt + output:
        raise ValueError("inconsistent_token_counts")
    return dict(prompt_tokens=prompt, completion_tokens=output, cache_read_tokens=cache,
                reasoning_tokens=reasoning, total_tokens=total)


def _usage_provenance_links(sources, seq, pending):
    """Official released JSONL encodes source seqs as integers or inclusive ranges.

    Validate range semantics without expanding attacker-controlled large ranges.
    The format decoder requires ordered disjoint seqs when any range is used.
    """
    if not isinstance(sources, list) or type(seq) is not int or not 0 <= seq <= 9007199254740991:
        raise ValueError("invalid_usage_provenance")
    intervals = []
    has_range = False
    for entry in sources:
        if type(entry) is int:
            start = end = entry
        elif isinstance(entry, list) and len(entry) == 2 and all(type(x) is int for x in entry):
            start, end = entry
            has_range = True
        else:
            raise ValueError("invalid_usage_provenance")
        if not 0 <= start <= end < seq:
            raise ValueError("invalid_usage_provenance")
        intervals.append((start, end))
    ordered = intervals if has_range else sorted(intervals)
    if any(ordered[i][0] <= ordered[i-1][1] for i in range(1, len(ordered))):
        raise ValueError("invalid_usage_provenance")
    return [s for s in pending if any(start <= s <= end for start, end in intervals)]


def _session_usage_records(events):
    """Fold v0/v1 chunk provenance and v2/v3 embedded streams per attempt.

    Equal token counts are never a global dedup key. Unpaired usage chunks remain
    billable observations; contradictory copies are errors, not silently merged.
    """
    records, pending, errors, seen = [], {}, [], {}
    suppressed = 0
    for row, event in enumerate(events):
        if not isinstance(event, dict):
            continue
        seq = event.get("seq", "row:" + str(row))
        if "seq" in event and (type(seq) is not int or seq < 0):
            errors.append({"row": row, "error": "invalid_event_seq"})
            continue
        marker = json.dumps(event, sort_keys=True, separators=(",", ":"))
        if seq in seen:
            if seen[seq] != marker:
                errors.append({"seq": seq, "error": "conflicting_event_identity"})
            else:
                suppressed += 1
            continue
        seen[seq] = marker
        kind, data = event.get("type"), event.get("data", {})
        if not isinstance(data, dict):
            continue
        coordinate = (data.get("turn"), data.get("step"))
        try:
            if kind in ("assistant/chunk", "assistant/message", "assistant/attempt") and any(type(x) is not int or x < 0 for x in coordinate):
                raise ValueError("invalid_attempt_coordinate")
            if kind == "assistant/chunk":
                chunk = data.get("chunk", {})
                if not isinstance(chunk, dict):
                    raise ValueError("invalid_stream_chunk")
                if chunk.get("type") == "usage":
                    pending[seq] = {"values": _usage_values(chunk["usage"]), "coordinate": coordinate}
                continue
            if kind in ("assistant/message", "assistant/attempt"):
                copies = []
                if isinstance(data.get("usage"), dict):
                    copies.append(_usage_values(data["usage"]))
                for item in data.get("stream", []):
                    chunk = item.get("chunk", {}) if isinstance(item, dict) else {}
                    if chunk.get("type") == "usage":
                        copies.append(_usage_values(chunk["usage"]))
                if not copies:
                    continue
                if any(value != copies[0] for value in copies):
                    raise ValueError("message_stream_usage_conflict")
                suppressed += len(copies) - 1
                source_seqs = event.get("sourceEventSeqs")
                if source_seqs is not None:
                    links = _usage_provenance_links(source_seqs, seq, pending)
                else:
                    # Released legacy events sometimes lack explicit chunk provenance.
                    # Match only a unique same-turn/step observation before settlement.
                    links = [s for s, value in pending.items() if value["coordinate"] == coordinate]
                    if len(links) > 1:
                        raise ValueError("ambiguous_legacy_usage_attribution")
                for source in links:
                    if pending[source]["coordinate"] != coordinate or pending[source]["values"] != copies[0]:
                        raise ValueError("chunk_message_usage_conflict")
                for source in links:
                    del pending[source]
                    suppressed += 1
                records.append({"seq": seq, "type": kind, "values": copies[0]})
            elif kind is None:
                # Retain old untyped session envelopes without confusing them with
                # nested user/message or request/header payloads in typed logs.
                unique = {}
                for record in _iter_usage_records(event):
                    value = _usage_values(record)
                    unique[json.dumps(value, sort_keys=True)] = value
                records.extend({"seq": seq, "type": "legacy_untyped", "values": value}
                               for value in unique.values())
        except (ValueError, KeyError, TypeError) as exc:
            errors.append({"seq": seq, "error": str(exc)})
    records.extend({"seq": seq, "type": "unsettled_stream_usage", "values": value["values"]}
                   for seq, value in pending.items())
    return records, suppressed, errors


def _decode_zstd(data: bytes) -> tuple[bytes | None, str, str]:
    """Decode DSH's concatenated Zstandard frames with bounded fallbacks."""
    try:
        import zstandard as zstd  # type: ignore

        source = io.BytesIO(data)
        try:
            reader = zstd.ZstdDecompressor().stream_reader(source, read_across_frames=True)
        except TypeError:
            reader = zstd.ZstdDecompressor().stream_reader(source)
        with reader:
            return reader.read(), "python-zstandard", ""
    except Exception as exc:
        python_error = f"python-zstandard:{type(exc).__name__}:{exc}"

    # Node is already a runtime dependency of the official Harness on Windows.
    # Prefer its native streaming decoder before looking for a separate utility.
    node = shutil.which("node")
    if node:
        script = r'''const fs=require("fs"), z=require("zlib");
const input=fs.readFileSync(0);
if (typeof z.createZstdDecompress !== "function") {
  if (typeof z.zstdDecompressSync !== "function") process.exit(2);
  process.stdout.write(z.zstdDecompressSync(input));
} else {
  const out=[]; const d=z.createZstdDecompress();
  d.on("data", c=>out.push(c));
  d.on("error", e=>{ process.stderr.write(String(e)); process.exitCode=3; });
  d.on("end", ()=>process.stdout.write(Buffer.concat(out)));
  d.end(input);
}'''
        try:
            proc = subprocess.run([node, "-e", script], input=data, capture_output=True, timeout=30)
            if proc.returncode == 0 and proc.stdout:
                return proc.stdout, "node-zstd", ""
            node_error = (proc.stderr or b"").decode("utf-8", "replace")[-500:]
        except Exception as exc:
            node_error = f"{type(exc).__name__}:{exc}"
    else:
        node_error = "node-not-found"

    for utility in ("zstd", "unzstd"):
        executable = shutil.which(utility)
        if not executable:
            continue
        try:
            proc = subprocess.run([executable, "-d", "-c"], input=data, capture_output=True, timeout=30)
            if proc.returncode == 0 and proc.stdout:
                return proc.stdout, f"{utility}-cli", ""
            cli_error = (proc.stderr or b"").decode("utf-8", "replace")[-500:]
        except Exception as exc:
            cli_error = f"{type(exc).__name__}:{exc}"
    return None, "", f"{python_error}; node:{node_error}; cli:{locals().get('cli_error', 'not-found')}"


def _read_session_file(path: Path) -> tuple[str, str, str]:
    data = path.read_bytes()
    lower = path.name.lower()
    if lower.endswith((".jsonl.zstd", ".jsonl.zst", ".zstd", ".zst")) or data[:4] == b"\x28\xb5\x2f\xfd":
        decoded, decoder, error = _decode_zstd(data)
        if decoded is None:
            return "", "", error
        return decoded.decode("utf-8", "replace"), decoder, ""
    if data[:2] == b"\x1f\x8b" or lower.endswith(".gz"):
        try:
            return gzip.decompress(data).decode("utf-8", "replace"), "python-gzip", ""
        except Exception as exc:
            return "", "", f"gzip:{type(exc).__name__}:{exc}"
    return data.decode("utf-8", "replace"), "raw-jsonl", ""


def session_inventory(root: Path) -> dict[str, dict[str, int | str]]:
    """Record official session files before a run without reading credentials."""
    inventory: dict[str, dict[str, int | str]] = {}
    if not root.exists():
        return inventory
    for path in sorted(root.rglob("*"), key=lambda item: str(item).lower()):
        if not path.is_file() or not (".jsonl" in path.name.lower() or path.name.lower().endswith((".zstd", ".zst"))):
            continue
        raw = path.read_bytes()
        inventory[path.relative_to(root).as_posix()] = {"bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}
    return inventory


def inventory_digest(inventory: dict[str, dict[str, int | str]]) -> str:
    canonical = json.dumps(inventory, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def write_session_overlay(root: Path, sessions: Path) -> Path:
    """Route only this invocation's official session backend to an ephemeral root.

    DSH_HOME is intentionally inherited so SYSTEM keeps its credential/settings
    context. The official CLI applies --patch after the profile and home layers,
    so this changes persistence location without creating a second credential
    home or mutating the user's durable harness configuration.
    """
    path = root / "session-persistence-overlay.yml"
    session_root = str(sessions).replace("\\", "/").replace("'", "''")
    path.write_text(
        "- id: session-persistence-jsonl\n"
        "  name: '@deepseek-ai/dsh-session-persistence-jsonl'\n"
        "  config:\n"
        f"    root: '{session_root}'\n"
        "    compression: none\n",
        encoding="utf-8",
    )
    return path


def usage_from_sessions(root: Path, baseline: dict[str, dict[str, int | str]] | None = None) -> dict:
    usage = {
        "session_baseline_files": len(baseline or {}),
        "session_new_or_changed_files": 0,
        "session_baseline_inventory_sha256": inventory_digest(baseline or {}),
        "session_jsonl_files": 0,
        "session_storage_files": 0,
        "compressed_session_files": 0,
        "usage_records": 0,
        "prompt_tokens": 0,
        "completion_tokens": 0,
        "cache_read_tokens": 0,
        "reasoning_tokens": 0,
        "total_tokens": 0,
        "session_artifacts": [],
        "session_artifact_sha256": hashlib.sha256(b"").hexdigest(),
        "session_decoders": [],
        "usage_decode_errors": [],
        "usage_accounting_contract": "official_session_attempt_accounting_v129",
        "usage_duplicate_copies_suppressed": 0,
        "usage_attribution_errors": [],
        "usage_record_refs": [],
        "session_root_contract": "DSH_HOME/sessions",
        "session_root_source": "inherited DSH_HOME or SYSTEM home",
        "usage_observation_source": "deepseek_harness_session_persistence_jsonl",
    }
    aggregate = hashlib.sha256()
    session_ids = {}
    paths = [
        path for path in root.rglob("*")
        if path.is_file() and (".jsonl" in path.name.lower() or path.name.lower().endswith((".zstd", ".zst")))
    ]
    for path in sorted(paths, key=lambda item: str(item).lower()):
        raw = path.read_bytes()
        relative = path.relative_to(root).as_posix()
        file_sha = hashlib.sha256(raw).hexdigest()
        current_meta = {"bytes": len(raw), "sha256": file_sha}
        if baseline is not None and baseline.get(relative) == current_meta:
            continue
        usage["session_new_or_changed_files"] += 1
        compressed = path.name.lower().endswith((".zstd", ".zst"))
        usage["session_jsonl_files"] += 1 if ".jsonl" in path.name.lower() else 0
        usage["session_storage_files"] += 1
        usage["compressed_session_files"] += 1 if compressed else 0
        text, decoder, error = _read_session_file(path)
        metadata = {"relative_path": relative, "bytes": len(raw), "sha256": file_sha, "decoder": decoder}
        usage["session_artifacts"].append(metadata)
        aggregate.update(f"{relative}\0{len(raw)}\0{file_sha}\n".encode("utf-8"))
        if decoder and decoder not in usage["session_decoders"]:
            usage["session_decoders"].append(decoder)
        if error:
            usage["usage_decode_errors"].append({"relative_path": relative, "error": error})
            continue
        events = []
        for line in text.splitlines():
            try:
                obj = json.loads(line)
            except Exception:
                usage["usage_attribution_errors"].append({"relative_path": relative, "error": "invalid_session_json"})
                continue
            events.append(obj)
        session_id = events[0].get("id") if events and isinstance(events[0], dict) else None
        if isinstance(session_id, str):
            if session_id in session_ids:
                if session_ids[session_id] != file_sha:
                    usage["usage_attribution_errors"].append({"relative_path": relative, "error": "multiple_session_generations_unattributable"})
                else:
                    usage["usage_duplicate_copies_suppressed"] += 1
                continue
            session_ids[session_id] = file_sha
        if baseline and relative in baseline:
            usage["usage_attribution_errors"].append({"relative_path": relative, "error": "changed_baseline_not_incrementally_attributable"})
        records, suppressed, errors = _session_usage_records(events)
        usage["usage_duplicate_copies_suppressed"] += suppressed
        usage["usage_attribution_errors"].extend({"relative_path": relative, **e} for e in errors)
        for record in records:
            usage["usage_records"] += 1
            usage["usage_record_refs"].append({"relative_path": relative, "file_sha256": file_sha,
                                               "seq": record["seq"], "type": record["type"]})
            for key, value in record["values"].items():
                usage[key] += value
    usage["session_artifact_sha256"] = aggregate.hexdigest()
    usage["session_decoders"] = sorted(usage["session_decoders"])
    return usage


def headless_canary() -> dict:
    dsh = resolve_dsh()
    if not dsh:
        return {"result_status": "failed", "status_ok": False, "failure_reason": "dsh_command_not_found", "capability_proven": False, "fixture_id": FIXTURE_ID}
    with tempfile.TemporaryDirectory(prefix="qf-dsh-canary-") as root:
        workspace = Path(root) / "workspace"
        workspace.mkdir()
        sessions = Path(root) / "sessions"
        overlay = write_session_overlay(Path(root), sessions)
        baseline = session_inventory(sessions)
        env = os.environ.copy(); env["DSH_CWD"] = str(workspace)
        started = now_ms()
        try:
            command = dsh_command(dsh, "--profile", "headless", "--patch", str(overlay), fixed_prompt())
            proc = subprocess.run(command, cwd=str(workspace), env=env, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=240)
            run = {"returncode": proc.returncode, "stdout_chars": len(proc.stdout or ""), "stderr_chars": len(proc.stderr or ""), "stdout_sha256": hashlib.sha256((proc.stdout or "").encode()).hexdigest(), "stderr_sha256": hashlib.sha256((proc.stderr or "").encode()).hexdigest(), "stdout_tail": (proc.stdout or "")[-3000:], "stderr_tail": (proc.stderr or "")[-3000:], "duration_ms": max(0, now_ms() - started), "timeout": False}
        except subprocess.TimeoutExpired as exc:
            run = {"returncode": 124, "stdout_chars": len(exc.stdout or "") if isinstance(exc.stdout, str) else 0, "stderr_chars": len(exc.stderr or "") if isinstance(exc.stderr, str) else 0, "stdout_sha256": "", "stderr_sha256": "", "stdout_tail": (exc.stdout or "")[-3000:] if isinstance(exc.stdout, str) else "", "stderr_tail": (exc.stderr or "")[-3000:] if isinstance(exc.stderr, str) else "", "duration_ms": max(0, now_ms() - started), "timeout": True}
        parsed = extract_json(run.get("stdout_tail", ""))
        schema_ok = set(parsed) >= {"mechanism_class", "directional_bias", "abstain", "evidence_used", "uncertainty"}
        ok = run.get("returncode") == 0 and not run.get("timeout") and schema_ok and not run.get("stderr_tail")
        usage = usage_from_sessions(sessions, baseline)
        usage["session_root_contract"] = "explicit --patch session-persistence-jsonl.root"
        usage["session_root_source"] = "per-run official --patch overlay; inherited DSH_HOME credentials"
        usage["session_root_path_sha256"] = hashlib.sha256(str(sessions).encode("utf-8")).hexdigest()
        usage["session_overlay_sha256"] = hashlib.sha256(overlay.read_bytes()).hexdigest()
        usage["session_compression"] = "none"
        return {"result_status": "success" if ok else "failed", "status_ok": ok, "capability_proven": ok, "failure_reason": "" if ok else ("response_schema_or_process_contract_failed" if run.get("returncode") == 0 else "headless_process_failed"), "fixture_id": FIXTURE_ID, "execution_mode": "dsh --profile headless --patch <session-overlay>", "run": run, "parsed_response": parsed, "response_schema_valid": schema_ok, "usage": usage, "no_trade_guard": True, "research_only": True}


def real_research_input_errors(request):
    """Validate transport types, not the economic validity of a proposal."""
    if not isinstance(request, dict):
        return ["request_not_object"]
    errors = []
    artifact = request.get("input_artifact")
    if not isinstance(artifact, dict):
        return ["input_artifact_not_object"]
    if artifact.get("fixture_id") or artifact.get("is_fixture") is True:
        errors.append("non_fixture_input_required")
    for key in ("asset", "market_type", "observed_at_utc"):
        if not isinstance(artifact.get(key), str) or not artifact[key].strip():
            errors.append(key + "_required_string")
    source_hash = artifact.get("source_artifact_sha256")
    if not isinstance(source_hash, str) or not re.fullmatch(r"[a-fA-F0-9]{64}", source_hash):
        errors.append("source_artifact_sha256_invalid")
    observations = artifact.get("observations")
    if not isinstance(observations, list) or not observations or any(not isinstance(row, dict) for row in observations):
        errors.append("observations_required_object_list")
    if not isinstance(request.get("challenge_nonce"), str) or not request["challenge_nonce"]:
        errors.append("challenge_nonce_required_string")
    if not isinstance(request.get("research_request"), str):
        errors.append("research_request_not_string")
    if not isinstance(request.get("freqtrade_reference", {}), dict):
        errors.append("freqtrade_reference_not_object")
    try:
        json.dumps(request, allow_nan=False)
    except (ValueError, TypeError):
        errors.append("request_not_finite_json")
    return errors


def real_research_response_errors(parsed):
    if not isinstance(parsed, dict):
        return ["response_not_object"]
    errors = []
    for key in ("mechanism_class", "hypothesis", "directional_bias", "uncertainty", "challenge_nonce", "input_request_sha256"):
        if not isinstance(parsed.get(key), str):
            errors.append(key + "_not_string")
    for key in ("abstain", "non_fixture_guard"):
        if type(parsed.get(key)) is not bool:
            errors.append(key + "_not_boolean")
    for key in ("evidence_used", "falsifiers", "data_limitations"):
        value = parsed.get(key)
        if not isinstance(value, list) or any(not isinstance(item, str) for item in value):
            errors.append(key + "_not_string_list")
    followup = parsed.get("freqtrade_followup")
    if not isinstance(followup, dict):
        errors.append("freqtrade_followup_not_object")
    elif "execution_contract" in followup and not isinstance(followup["execution_contract"], dict):
        errors.append("execution_contract_not_object")
    # This is a data envelope. Only the existing Hub DSL validator may admit it.
    try:
        json.dumps(parsed, allow_nan=False)
    except (ValueError, TypeError):
        errors.append("response_not_finite_json")
    return errors


def decode_real_research_response(text):
    """Decode a complete JSON object, tolerating native renderer prose only."""
    def unique(pairs):
        value = {}
        for key, child in pairs:
            if key in value:
                raise ValueError("duplicate_json_key")
            value[key] = child
        return value
    def reject_constant(value):
        raise ValueError("nonfinite_json:" + value)
    text = text.strip()
    if not text.startswith("{") and "{" in text and "}" in text:
        text = text[text.find("{"):text.rfind("}") + 1]
    try:
        parsed = json.loads(text, object_pairs_hook=unique, parse_constant=reject_constant)
        return parsed if isinstance(parsed, dict) else {}, "" if isinstance(parsed, dict) else "response_not_object"
    except (ValueError, TypeError) as exc:
        return {}, type(exc).__name__ + ":invalid_or_incomplete_json"


def received_artifact_hash(artifact):
    return hashlib.sha256(json.dumps(artifact, sort_keys=True, ensure_ascii=False,
                                    separators=(",", ":"), allow_nan=False).encode("utf-8")).hexdigest()


def _research_process_environment(context):
    """One inherited environment for prepare/launch, with no Node injection."""
    context["failure_stage"] = "PROCESS_ENVIRONMENT"
    env = context.setdefault("environment", os.environ.copy())
    flags = {key: any(str(k).upper() == key and bool(v)
                      for source in (env, os.environ) for k, v in source.items())
             for key in ("NODE_OPTIONS", "NODE_PATH")}
    context["node_injection_environment"] = flags
    if any(flags.values()):
        raise RoutingIdentityError("NODE_INJECTION_ENVIRONMENT_REQUIRES_REVIEW")
    overrides = context.get('installation', {}).get('environment_overrides', {})
    effective = {k:v for k,v in env.items() if not overrides or k.upper() != 'DSH_HOME'}
    effective.update(overrides)
    return effective


def _research_bound_installation(dsh, context):
    """Recheck the selected installation; never switch after composition."""
    _research_process_environment(context)
    env = context['environment'].copy()
    context["failure_stage"] = "INSTALLATION_IDENTITY"
    observed = context.setdefault("installation_observations", {})
    previous = context.get("installation")
    if previous is not None:
        for old in previous["files"]:
            fresh = _routing_file(old["path"], old["limit"])
            if any(fresh[key] != old[key] for key in ("sha256", "bytes", "signature")):
                raise RoutingIdentityError("RESEARCH_INSTALLATION_CHANGED_AFTER_PREPARE")
        observed = context.setdefault("revalidation_observations", {})
    route = _routing_installation(
        env, lambda name: str(dsh) if name == "dsh" else shutil.which(name),
        _routing_file, _routing_exists, observed=observed, node_lookup=_routing_node_lookup,
    )
    if previous is not None and route != previous:
        raise RoutingIdentityError("RESEARCH_LAUNCHER_RESOLUTION_CHANGED_AFTER_PREPARE")
    context["installation"] = route
    return route


def real_research_command(dsh, overlay, prompt, context=None):
    """Pass data directly as argv; never send research text through CMD/CALL."""
    context = context if context is not None else {}
    _research_process_environment(context)
    binding = {}
    if dsh.suffix.lower() in {".cmd", ".bat", ".ps1"}:
        route = _research_bound_installation(dsh, context)
        entry = next(row["path"] for row in route["files"] if row["role"] == "entry")
        command = [route["node"], entry]
        binding = {"contract": route["contract"], "launcher_grammar": route["launcher_grammar"],
                   "files": [{"role": row["role"], "sha256": row["sha256"],
                              "path_sha256": hashlib.sha256(row["path"].encode()).hexdigest(),
                              "bytes": row["bytes"]} for row in route["files"]]}
        transport = "reviewed_node_entry_direct_argv_no_shell_v1"
    else:
        command = [str(dsh)]
        transport = "native_argv_no_shell_v1"
    context["failure_stage"] = "RESEARCH_ARGV"
    command.extend(["--profile", "headless", "--patch", str(overlay), prompt])
    if any("\x00" in arg for arg in command):
        raise RoutingIdentityError("RESEARCH_ARGV_NUL_FORBIDDEN")
    # Windows CreateProcess limit is counted after quoting and in UTF-16 units.
    # A conservative bound is also checked on non-Windows test/replay hosts.
    units = len(subprocess.list2cmdline(command).encode("utf-16-le")) // 2 + 1
    if units > 30000:
        raise RoutingIdentityError("RESEARCH_ARGV_UTF16_LIMIT")
    return command, {"contract": transport, "argv_utf16_units": units,
                     "argv_utf16_limit": 30000, "shell": False, "launcher_binding": binding}


def prepare_research_profile(dsh, root, prompt_sha, request_sha, nonce, context=None):
    """Model-free official composition plus pinned project guard; no home writes."""
    context = context if context is not None else {}
    env = _research_process_environment(context)
    context["failure_stage"] = "INSTALLATION_IDENTITY"
    if dsh.suffix.lower() in {".cmd", ".bat", ".ps1"}:
        route = _research_bound_installation(dsh, context)
        node, anchor = route["node"], route["anchor"]
        env = _research_process_environment(context)
    else:
        anchor = str(dsh.resolve().parent.parent / "package.json")
        meta = json.loads(Path(anchor).read_text(encoding="utf-8"))
        if meta.get("name") != "@deepseek-ai/dsh" or meta.get("version") != "0.1.5-rc.1":
            raise RoutingIdentityError("RESEARCH_NATIVE_INSTALL_UNREVIEWED")
        node = shutil.which("node")
        if not node:
            raise RoutingIdentityError("RESEARCH_NODE_MISSING")
    payload = {"anchor": anchor, "root": str(root), "prompt_sha256": prompt_sha,
               "input_sha256": request_sha, "nonce_sha256": hashlib.sha256(nonce.encode()).hexdigest()}
    guard = Path(__file__).with_name("qf_research_profile_guard.mjs")
    env = _research_process_environment(context)
    context["failure_stage"] = "PROFILE_COMPOSITION"
    proc = subprocess.run([node, str(guard), "prepare"], input=json.dumps(payload),
                          capture_output=True, text=True, encoding="utf-8", errors="strict",
                          timeout=20, cwd=str(root), env=env, shell=False)
    result = json.loads(proc.stdout)
    if proc.returncode != 0 or not isinstance(result, dict) or result.get("status_ok") is not True:
        audit = result.get("public_source_audit") if isinstance(result, dict) else None
        if isinstance(audit, dict) and len(json.dumps(audit)) <= 65536:
            context["public_source_audit"] = audit
        reason = result.get("failure_reason", "RESEARCH_PROFILE_REJECTED") if isinstance(result, dict) else "RESEARCH_PROFILE_INVALID"
        raise RoutingIdentityError(reason)
    return result


STRUCTURED_COMPLETION_POLICY = {"contract": "qf_structured_completion_v130", "reasoning_effort": "none",
                                "response_format": "json_object", "thinking": "disabled"}


def profile_proof_valid(proof, request_sha, nonce, prompt_sha, stdout_sha):
    if not isinstance(proof, dict):
        return False
    policy = proof.get("policy")
    completion = STRUCTURED_COMPLETION_POLICY
    return (proof.get("contract") == "qf_research_only_profile_v122"
            and proof.get("completion_policy") == completion
            and proof.get("completion_policy_sha256") == hashlib.sha256(json.dumps(completion, separators=(",", ":")).encode()).hexdigest()
            and proof.get("request_reasoning_effort") == "none"
            and proof.get("adapter_reasoning_effort") == "off"
            and type(proof.get("wire_requests")) is int and proof["wire_requests"] == 1
            and type(proof.get("wire_effort_fields")) is int and proof["wire_effort_fields"] == 1
            and proof.get("wire_policy") == {"model": proof.get("selected_model"), "max_tokens": 8192,
                                              "thinking": "disabled", "reasoning_effort": "none", "response_format": "json_object"}
            and isinstance(proof.get("usage"), dict)
            and type(proof["usage"].get("reasoningTokens", 0)) is int and proof["usage"].get("reasoningTokens", 0) == 0
            and proof.get("finish_kind") == "stop" and proof.get("turn_end_kind") == "completed"
            and proof.get("structured_output_valid") is True
            and proof.get("completed") is True
            and type(proof.get("model_requests")) is int and proof["model_requests"] == 1
            and type(proof.get("request_attempts")) is int and proof["request_attempts"] == 1
            and proof.get("tool_schemas") == 0
            and proof.get("input_sha256") == request_sha
            and proof.get("nonce_sha256") == hashlib.sha256(nonce.encode()).hexdigest()
            and proof.get("prompt_sha256") == prompt_sha
            and proof.get("response_sha256") == stdout_sha
            and isinstance(policy, dict) and policy.get("tools") == []
            and policy.get("max_requests") == 1 and policy.get("max_tokens") == 8192
            and policy.get("timeout_seconds") == 240 and policy.get("retries") == 0
            and proof.get("request_max_tokens") == 8192
            and type(proof.get("output_tokens")) is int and 0 <= proof["output_tokens"] <= 8192)


def research_profile_attestation() -> dict:
    """SYSTEM-only source/composition preflight. Never boots DSH or an agent."""
    base = {"schema_version": "qf_research_profile_preflight_v1", "status_ok": False,
            "scope": "research_profile_v1", "model_calls": 0, "no_model_call": True,
            "read_only": True, "read_only_scope": "INSTALLED_RUNTIME_AND_CONFIG; EPHEMERAL_PREPARE_FILES_DISCLOSED",
            "model_process_started": False, "agent_started": False,
            "persistent_config_changed": False, "credentials_read_or_copied": False,
            "temporary_files_created": False, "temporary_files_cleaned": False,
            "target_behavior": "NOT_RUN", "execution_authorization": False}
    context = {"failure_stage": "PROCESS_IDENTITY"}
    try:
        if not _is_system_process():
            raise RoutingIdentityError("WINDOWS_SYSTEM_PROCESS_IDENTITY_REQUIRED")
        base["process_identity"] = {"account": "SYSTEM", "token_sid": "S-1-5-18"}
        _research_process_environment(context)
        dsh = resolve_dsh()
        if not dsh or dsh.suffix.lower() != ".cmd":
            raise RoutingIdentityError("SELECTED_LAUNCHER_TYPE_UNREVIEWED")
        _research_bound_installation(dsh, context)
        base["helper_sha256"] = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
        artifacts = {"guard_sha256": Path(__file__).with_name("qf_research_profile_guard.mjs"),
                     "pins_sha256": Path(__file__).with_name("qf_research_profile_pins.json")}
        hashes = {key: hashlib.sha256(path.read_bytes()).hexdigest() for key, path in artifacts.items()}
        policy = {"contract": "qf_research_only_profile_v122", "max_requests": 1,
                  "max_tokens": 8192, "max_output_bytes": 131072, "timeout_seconds": 240,
                  "tools": [], "retries": 0}
        with tempfile.TemporaryDirectory(prefix="qf-dsh-profile-preflight-") as root:
            base["temporary_files_created"] = True
            context["environment"]["DSH_CWD"] = root
            identity = hashlib.sha256((base["schema_version"] + base["helper_sha256"]).encode()).hexdigest()
            profile = prepare_research_profile(dsh, Path(root), identity, identity,
                                               "model-free-profile-preflight", context=context)
            _research_bound_installation(dsh, context)
            context["failure_stage"] = "PROFILE_PROOF"
            overlay = Path(root) / "research-only-overlay.json"
            if (profile.get("contract") != policy["contract"]
                    or json.dumps(profile.get("policy"), sort_keys=True) != json.dumps(policy, sort_keys=True)
                    or type(profile.get("model_calls")) is not int or profile["model_calls"] != 0
                    or profile.get("provider_config_changed") is not False
                    or profile.get("credentials_read_or_copied") is not False
                    or profile.get("target_behavior") != "NOT_RUN"
                    or profile.get("actual_execution") != "MODEL_FREE_SOURCE_CHECK"
                    or profile.get("completion_policy") != STRUCTURED_COMPLETION_POLICY
                    or profile.get("completion_policy_sha256") != hashlib.sha256(json.dumps(STRUCTURED_COMPLETION_POLICY, separators=(",", ":")).encode()).hexdigest()
                    or profile.get("overlay") != str(overlay)
                    or overlay.is_symlink() or not overlay.is_file()):
                raise RoutingIdentityError("RESEARCH_PROFILE_PREFLIGHT_PROOF_INVALID")
            if any(profile.get(key) != value or hashlib.sha256(artifacts[key].read_bytes()).hexdigest() != value
                   for key, value in hashes.items()):
                raise RoutingIdentityError("RESEARCH_PROFILE_GUARD_IDENTITY_CHANGED")
            overlay_sha = hashlib.sha256(overlay.read_bytes()).hexdigest()
            if profile.get("overlay_sha256") != overlay_sha:
                raise RoutingIdentityError("RESEARCH_PROFILE_OVERLAY_HASH_MISMATCH")
            base["profile_identity"] = dict(hashes, overlay_sha256=overlay_sha,
                                            contract=policy["contract"], policy=policy,
                                            completion_policy=profile["completion_policy"],
                                            completion_policy_sha256=profile["completion_policy_sha256"],
                                            completion_evidence_scope="SOURCE_PREPARE_NOT_MODEL_WIRE",
                                            actual_execution="MODEL_FREE_SOURCE_CHECK")
            route = context["installation"]
            base["installation_identity"] = {"contract": route["contract"],
                "launcher_grammar": route["launcher_grammar"],
                "files": [{"role": row["role"], "path_sha256": hashlib.sha256(row["path"].encode()).hexdigest(),
                           "sha256": row["sha256"], "bytes": row["bytes"]} for row in route["files"]]}
        base["temporary_files_cleaned"] = True
        base["status_ok"] = True
        return base
    except (RoutingIdentityError, OSError, ValueError, subprocess.TimeoutExpired) as exc:
        base["temporary_files_cleaned"] = bool(base["temporary_files_created"] and 'root' in locals() and not Path(root).exists())
        return dict(base, failure_stage=context.get("failure_stage"), failure_type=type(exc).__name__,
                    failure_code=str(exc) if isinstance(exc, RoutingIdentityError) and re.fullmatch(r"[A-Z][A-Z0-9_]{3,100}", str(exc)) else "RESEARCH_PROFILE_PREFLIGHT_UNVERIFIED",
                    installation_observations=context.get("installation_observations", {}),
                    revalidation_observations=context.get("revalidation_observations", {}),
                    public_source_audit=context.get("public_source_audit", {}),
                    node_injection_environment=context.get("node_injection_environment", {}))


def real_research(input_path: str) -> dict:
    """Run one real, task-bound research prompt without fixture substitution."""
    path = Path(input_path)
    try:
        raw = path.read_bytes()
        request = json.loads(raw.decode("utf-8"))
    except Exception as exc:
        return {"result_status": "failed", "status_ok": False, "capability_proven": False, "failure_reason": f"input_read_failed:{type(exc).__name__}", "non_fixture_guard": False}
    request_sha = hashlib.sha256(raw).hexdigest()
    input_errors = real_research_input_errors(request)
    if input_errors:
        return {"result_status": "failed", "status_ok": False, "capability_proven": False, "failure_reason": "real_research_input_invalid", "input_errors": input_errors, "input_request_sha256": request_sha, "non_fixture_guard": False}
    artifact = request["input_artifact"]
    observations = artifact["observations"]
    nonce = request["challenge_nonce"]
    research_request = str(request.get("research_request") or "").strip()
    prompt = (
        "Research-only task. Do not use tools, files, shell, network, exchange data, credentials, or trading actions. "
        "Use only the supplied non-fixture observation artifact. Do not invent missing values. "
        "Return exactly one JSON object with keys: mechanism_class, hypothesis, directional_bias, abstain, evidence_used, "
        "uncertainty, falsifiers, data_limitations, freqtrade_followup, challenge_nonce, input_request_sha256, non_fixture_guard. "
        "mechanism_class, hypothesis, directional_bias, uncertainty and challenge_nonce are strings; "
        "abstain and non_fixture_guard are booleans; evidence_used, falsifiers and data_limitations are lists of strings. "
        "freqtrade_followup is a JSON object. Any execution_contract inside it is a data-only JSON object, never Python or shell code. "
        "Set non_fixture_guard to true only because the supplied artifact is not a fixed fixture. "
        "The challenge_nonce and input_request_sha256 must be copied exactly. If evidence is insufficient, abstain=true. "
        "Assess whether the observations justify a falsifiable research hypothesis, not a trade. "
        f"Task-specific research request: {research_request}. "
        f"challenge_nonce={nonce}; input_request_sha256={request_sha}; supplied_artifact="
        + json.dumps({"asset": artifact.get("asset"), "market_type": artifact.get("market_type"), "observed_at_utc": artifact.get("observed_at_utc"), "source_artifact_sha256": artifact.get("source_artifact_sha256"), "observations": observations, "freqtrade_reference": request.get("freqtrade_reference") or {}}, ensure_ascii=False, separators=(",", ":"))
    )
    dsh = resolve_dsh()
    if not dsh:
        return {"result_status": "failed", "status_ok": False, "capability_proven": False, "failure_reason": "dsh_command_not_found", "non_fixture_guard": True, "input_request_sha256": request_sha}
    with tempfile.TemporaryDirectory(prefix="qf-dsh-real-") as root:
        workspace = Path(root) / "workspace"
        workspace.mkdir()
        sessions = Path(root) / "sessions"
        baseline = session_inventory(sessions)
        env = os.environ.copy(); env["DSH_CWD"] = str(workspace)
        # Private resolver state never enters the public profile proof/output.
        preparation = {"environment": env}
        started = now_ms()
        try:
            profile = prepare_research_profile(dsh, Path(root), hashlib.sha256(prompt.encode()).hexdigest(), request_sha, nonce, context=preparation)
            overlay = Path(profile["overlay"])
            command, transport = real_research_command(dsh, overlay, prompt, context=preparation)
            env = _research_process_environment(preparation)
        except (RoutingIdentityError, OSError, ValueError, subprocess.TimeoutExpired) as exc:
            return {"result_status": "failed", "status_ok": False, "capability_proven": False,
                    "failure_reason": "research_profile_or_transport_rejected", "failure_type": type(exc).__name__,
                    "failure_stage": preparation.get("failure_stage", "PROFILE_OR_TRANSPORT"),
                    "installation_observations": preparation.get("installation_observations", {}),
                    "revalidation_observations": preparation.get("revalidation_observations", {}),
                    "node_injection_environment": preparation.get("node_injection_environment", {}),
                    "failure_code": str(exc) if isinstance(exc, RoutingIdentityError) and re.fullmatch(r"[A-Z][A-Z0-9_]{3,100}", str(exc)) else "PROFILE_OR_TRANSPORT_UNVERIFIED",
                    "input_request_sha256": request_sha, "received_artifact_sha256": received_artifact_hash(artifact),
                    "prompt_sha256": hashlib.sha256(prompt.encode()).hexdigest(),
                    "model_process_started": False, "research_only": True, "no_trade_guard": True}
        try:
            proc = subprocess.run(command, cwd=str(workspace), env=env, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=240, shell=False)
            run = {"returncode": proc.returncode, "stdout_chars": len(proc.stdout or ""), "stderr_chars": len(proc.stderr or ""), "stdout_sha256": hashlib.sha256((proc.stdout or "").encode()).hexdigest(), "stderr_sha256": hashlib.sha256((proc.stderr or "").encode()).hexdigest(), "stdout_tail": (proc.stdout or "")[-5000:], "stderr_tail": (proc.stderr or "")[-5000:], "duration_ms": max(0, now_ms() - started), "timeout": False}
            stdout_text = proc.stdout or ""
        except subprocess.TimeoutExpired as exc:
            stdout_text = exc.stdout.decode("utf-8", errors="replace") if isinstance(exc.stdout, bytes) else (exc.stdout or "")
            run = {"returncode": 124, "stdout_chars": len(exc.stdout or "") if isinstance(exc.stdout, str) else 0, "stderr_chars": len(exc.stderr or "") if isinstance(exc.stderr, str) else 0, "stdout_sha256": "", "stderr_sha256": "", "stdout_tail": (exc.stdout or "")[-5000:] if isinstance(exc.stdout, str) else "", "stderr_tail": (exc.stderr or "")[-5000:] if isinstance(exc.stderr, str) else "", "duration_ms": max(0, now_ms() - started), "timeout": True}
            run.update(stdout_chars=len(stdout_text), stdout_sha256=hashlib.sha256(stdout_text.encode()).hexdigest(), stdout_tail=stdout_text[-5000:])
        parsed, decode_error = decode_real_research_response(stdout_text)
        schema_errors = real_research_response_errors(parsed)
        schema_ok = not decode_error and not schema_errors
        run["stdout_tail_truncated"] = len(stdout_text) > 5000
        run["structured_output_complete"] = not bool(decode_error)
        run["structured_decode_error"] = decode_error
        usage = usage_from_sessions(sessions, baseline)
        usage["session_root_contract"] = "explicit --patch session-persistence-jsonl.root"
        usage["session_root_source"] = "per-run official --patch overlay; inherited DSH_HOME credentials"
        usage["session_root_path_sha256"] = hashlib.sha256(str(sessions).encode("utf-8")).hexdigest()
        usage["session_overlay_sha256"] = hashlib.sha256(overlay.read_bytes()).hexdigest()
        usage["session_compression"] = "none"
        nonce_ok = parsed.get("challenge_nonce") == nonce
        model_input_ok = parsed.get("input_request_sha256") == request_sha
        try:
            profile_proof = json.loads((Path(root) / "profile-proof.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            profile_proof = {}
        profile_ok = profile_proof_valid(profile_proof, request_sha, nonce,
                                        hashlib.sha256(prompt.encode()).hexdigest(), run["stdout_sha256"])
        run["profile_proof"] = profile_proof
        run["profile_guard_valid"] = profile_ok
        run["profile_preflight"] = profile
        run["model_input_binding_valid"] = model_input_ok
        nonfixture_ok = parsed.get("non_fixture_guard") is True
        usage_records = usage.get("usage_records")
        usage_ok = type(usage_records) is int and usage_records == 1 and not usage.get("usage_attribution_errors") and not usage.get("usage_decode_errors")
        try:
            guard_usage = _usage_values(profile_proof.get("usage", {}))
            usage_ok = usage_ok and all(usage.get(k) == v for k, v in guard_usage.items())
        except (TypeError, ValueError):
            usage_ok = False
        run["usage_guard_session_match"] = usage_ok
        ok = run.get("returncode") == 0 and not run.get("timeout") and schema_ok and nonce_ok and nonfixture_ok and usage_ok and profile_ok and model_input_ok
        return {"result_status": "success" if ok else "failed", "status_ok": ok, "capability_proven": ok, "failure_reason": "" if ok else "real_research_contract_failed", "non_fixture_guard": nonfixture_ok, "execution_mode": "dsh --profile headless --patch <session-overlay>", "input_request_sha256": request_sha, "source_artifact_sha256": artifact.get("source_artifact_sha256"), "received_artifact_sha256": received_artifact_hash(artifact), "source_hash_semantics": "producer_claim_not_raw_source_verification", "prompt_transport_contract": transport["contract"], "prompt_transport": transport, "prompt_sha256": hashlib.sha256(prompt.encode()).hexdigest(), "transport_prompt_sha256": hashlib.sha256(prompt.encode()).hexdigest(), "model_output_capture_contract": "full_stdout_structured_decode_hash_and_tail_evidence_v1", "stderr_present": bool(run.get("stderr_chars")), "observed_at_utc": artifact.get("observed_at_utc"), "asset": artifact.get("asset"), "observation_count": len(observations), "run": run, "parsed_response": parsed, "response_schema_valid": schema_ok, "response_schema_errors": schema_errors, "challenge_nonce_match": nonce_ok, "usage": usage, "model_usage_observable": usage_ok, "no_trade_guard": True, "research_only": True}


def blind_response_schema_errors(parsed, required):
    """Reject malformed model output before the existing consumer sees it."""
    if not isinstance(parsed, dict):
        return ["response_not_object"]
    errors = ["missing:" + key for key in sorted(required - set(parsed))]
    if type(parsed.get("abstain")) is not bool:
        errors.append("abstain_not_boolean")
    abstain = parsed.get("abstain") is True
    for key in ("horizon_hours", "minimum_events"):
        value = parsed.get(key)
        if type(value) is not int or value < (0 if abstain else 1):
            errors.append(key + "_not_bounded_integer")
    direction = parsed.get("direction")
    if type(direction) is not int or direction not in ((-1, 0, 1) if abstain else (-1, 1)):
        errors.append("direction_invalid")
    for key in ("falsifiers", "independent_test_requirements", "data_requirements", "evidence_used"):
        value = parsed.get(key)
        if not isinstance(value, list) or any(not isinstance(item, str) for item in value):
            errors.append(key + "_not_string_list")
    for key in ("mechanism_class", "economic_rationale", "operator_id", "response",
                "hypothesis", "uncertainty", "challenge_nonce"):
        if not isinstance(parsed.get(key), str):
            errors.append(key + "_not_string")
    return errors


def blind_hypothesis(input_path: str) -> dict:
    """Run one outcome-blind, pre-committed economic hypothesis task."""
    try:
        raw = Path(input_path).read_bytes()
        request = json.loads(raw.decode("utf-8"))
    except Exception as exc:
        return {"result_status": "failed", "status_ok": False, "capability_proven": False, "failure_reason": f"input_read_failed:{type(exc).__name__}", "outcome_blind_guard": False}
    artifact = request.get("input_artifact") if isinstance(request, dict) else None
    nonce = str(request.get("challenge_nonce") or "")
    allowed_operators = request.get("allowed_operators")
    allowed_responses = request.get("allowed_responses")
    allowed_horizons = request.get("allowed_horizons_hours")
    escrow_sha = str(request.get("validation_escrow_sha256") or "")
    protocol = str(request.get("protocol") or "")
    if not isinstance(artifact, dict) or artifact.get("fixture_id") or artifact.get("is_fixture") is True:
        return {"result_status": "failed", "status_ok": False, "capability_proven": False, "failure_reason": "non_fixture_input_required", "outcome_blind_guard": False}
    if protocol != BLIND_PROTOCOL or not nonce or len(escrow_sha) != 64:
        return {"result_status": "failed", "status_ok": False, "capability_proven": False, "failure_reason": "blind_protocol_identity_invalid", "outcome_blind_guard": False}
    if not isinstance(allowed_operators, list) or not allowed_operators:
        return {"result_status": "failed", "status_ok": False, "capability_proven": False, "failure_reason": "allowed_operators_required", "outcome_blind_guard": False}
    if not isinstance(allowed_responses, list) or not allowed_responses or not isinstance(allowed_horizons, list) or not allowed_horizons:
        return {"result_status": "failed", "status_ok": False, "capability_proven": False, "failure_reason": "bounded_response_space_required", "outcome_blind_guard": False}
    leakage_paths = outcome_leakage_paths(artifact)
    if leakage_paths:
        return {"result_status": "failed", "status_ok": False, "capability_proven": False, "failure_reason": "outcome_leakage_detected", "outcome_blind_guard": False, "outcome_leakage_paths": leakage_paths[:32]}
    dsh = resolve_dsh()
    if not dsh:
        return {"result_status": "failed", "status_ok": False, "capability_proven": False, "failure_reason": "dsh_command_not_found", "outcome_blind_guard": True}

    operator_ids = [str(item.get("operator_id") or "") for item in allowed_operators if isinstance(item, dict)]
    research_request = str(request.get("research_request") or "").strip()
    prompt = (
        "Outcome-blind research-only task. Do not use tools, files, shell, network, credentials, exchange APIs, or trading actions. "
        "The artifact contains only contemporaneous or lagged information. Do not invent or infer post-event returns. "
        "Choose only from the allowed operators, responses, and horizons; abstain when no independently testable mechanism is justified. "
        "Return exactly one JSON object with keys mechanism_class, economic_rationale, operator_id, response, horizon_hours, direction, hypothesis, "
        "falsifiers, independent_test_requirements, data_requirements, minimum_events, abstain, evidence_used, uncertainty, challenge_nonce, "
        "non_fixture_guard, outcome_blind_guard. Set both guards true. Do not claim profit, validation, or trading readiness. "
        "Task-specific request: " + research_request
        + ". allowed_operators=" + json.dumps(allowed_operators, ensure_ascii=False, separators=(",", ":"))
        + ". allowed_responses=" + json.dumps(allowed_responses, separators=(",", ":"))
        + ". allowed_horizons_hours=" + json.dumps(allowed_horizons, separators=(",", ":"))
        + ". validation_escrow_sha256=" + escrow_sha
        + ". artifact=" + json.dumps(artifact, ensure_ascii=False, separators=(",", ":"))
        + ". challenge_nonce=" + nonce
    )
    request_sha = hashlib.sha256(raw).hexdigest()
    with tempfile.TemporaryDirectory(prefix="qf-dsh-blind-hypothesis-") as root:
        workspace = Path(root) / "workspace"; workspace.mkdir()
        sessions = Path(root) / "sessions"
        overlay = write_session_overlay(Path(root), sessions)
        baseline = session_inventory(sessions)
        env = os.environ.copy(); env["DSH_CWD"] = str(workspace)
        started = now_ms()
        try:
            batch_launcher = dsh.suffix.lower() in {".cmd", ".bat"}
            transport_prompt = batch_safe_prompt(prompt) if batch_launcher else prompt
            transport_contract = "cmd_batch_metachar_word_encoding_v1" if batch_launcher else "native_argv_v1"
            command = dsh_command(dsh, "--profile", "headless", "--patch", str(overlay), transport_prompt)
            proc = subprocess.run(command, cwd=str(workspace), env=env, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=240)
            stdout_text = proc.stdout or ""
            run = {"returncode": proc.returncode, "stdout_chars": len(stdout_text), "stderr_chars": len(proc.stderr or ""), "stdout_sha256": hashlib.sha256(stdout_text.encode()).hexdigest(), "stderr_sha256": hashlib.sha256((proc.stderr or "").encode()).hexdigest(), "stdout_tail": stdout_text[-5000:], "stderr_tail": (proc.stderr or "")[-3000:], "duration_ms": max(0, now_ms() - started), "timeout": False}
        except subprocess.TimeoutExpired as exc:
            stdout_text = (exc.stdout or "") if isinstance(exc.stdout, str) else ""
            run = {"returncode": 124, "stdout_chars": len(stdout_text), "stderr_chars": len(exc.stderr or "") if isinstance(exc.stderr, str) else 0, "stdout_sha256": hashlib.sha256(stdout_text.encode()).hexdigest() if stdout_text else "", "stderr_sha256": "", "stdout_tail": stdout_text[-5000:], "stderr_tail": (exc.stderr or "")[-3000:] if isinstance(exc.stderr, str) else "", "duration_ms": max(0, now_ms() - started), "timeout": True}
        parsed = extract_json(stdout_text)
        usage = usage_from_sessions(sessions, baseline)
        usage["session_root_contract"] = "explicit --patch session-persistence-jsonl.root"
        usage["session_root_source"] = "per-run official --patch overlay; inherited DSH_HOME credentials"
        usage["session_root_path_sha256"] = hashlib.sha256(str(sessions).encode("utf-8")).hexdigest()
        usage["session_overlay_sha256"] = hashlib.sha256(overlay.read_bytes()).hexdigest()
        usage["session_compression"] = "none"

    required = {"mechanism_class", "economic_rationale", "operator_id", "response", "horizon_hours", "direction", "hypothesis", "falsifiers", "independent_test_requirements", "data_requirements", "minimum_events", "abstain", "evidence_used", "uncertainty", "challenge_nonce", "non_fixture_guard", "outcome_blind_guard"}
    schema_errors = blind_response_schema_errors(parsed, required)
    schema_ok = not schema_errors
    nonce_ok = parsed.get("challenge_nonce") == nonce
    operator_ok = parsed.get("operator_id") in operator_ids or parsed.get("abstain") is True
    response_ok = parsed.get("response") in allowed_responses or parsed.get("abstain") is True
    horizon_ok = parsed.get("horizon_hours") in allowed_horizons or parsed.get("abstain") is True
    guards_ok = parsed.get("non_fixture_guard") is True and parsed.get("outcome_blind_guard") is True
    usage_ok = int(usage.get("usage_records") or 0) > 0
    # DSH emits normal reasoning/progress diagnostics on stderr even when the
    # command succeeds. Treat process status plus the independently validated
    # structured envelope as authoritative; stderr remains captured evidence.
    run_ok = run.get("returncode") == 0 and not run.get("timeout")
    ok = run_ok and schema_ok and nonce_ok and operator_ok and response_ok and horizon_ok and guards_ok and usage_ok
    contract_fields = {key: parsed.get(key) for key in sorted(required - {"challenge_nonce", "non_fixture_guard", "outcome_blind_guard"})}
    contract_sha = hashlib.sha256(json.dumps(contract_fields, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()
    return {"result_status": "success" if ok else "failed", "status_ok": ok, "capability_proven": ok, "failure_reason": "" if ok else "blind_hypothesis_contract_failed", "protocol": BLIND_PROTOCOL, "non_fixture_guard": parsed.get("non_fixture_guard") is True, "outcome_blind_guard": guards_ok, "outcome_leakage_paths": [], "input_request_sha256": request_sha, "source_artifact_sha256": artifact.get("source_artifact_sha256"), "validation_escrow_sha256": escrow_sha, "hypothesis_contract_sha256": contract_sha, "prompt_transport_contract": transport_contract, "model_output_capture_contract": "full_stdout_structured_decode_hash_and_tail_evidence_v1", "execution_mode": "dsh --profile headless --patch <session-overlay>", "run": run, "parsed_response": parsed, "response_schema_valid": schema_ok, "response_schema_errors": schema_errors, "challenge_nonce_match": nonce_ok, "bounded_operator_valid": operator_ok, "bounded_response_valid": response_ok, "bounded_horizon_valid": horizon_ok, "usage": usage, "model_usage_observable": usage_ok, "no_trade_guard": True, "research_only": True}


def repair_profile() -> dict:
    """Repair only the discovered headless profile with a frozen dependency set."""
    dsh = resolve_dsh()
    if not dsh:
        return {"result_status": "failed", "status_ok": False, "capability_proven": False, "failure_reason": "dsh_command_not_found", "no_trade_guard": True}
    before = run_command(dsh_command(dsh, "--version"), timeout=30)
    initial = run_command(
        dsh_command(dsh, "plugin", "--profile", "headless", "install", "--frozen-lockfile"),
        timeout=30,
    )
    profile_match = re.search(r"profile directory\s+([^\r\n]+)", initial.get("stderr_tail") or "")
    profile = Path(profile_match.group(1).strip()) if profile_match else Path()
    profile_valid = bool(
        profile_match
        and profile.is_absolute()
        and profile.name.lower() == "headless"
        and profile.parent.name.lower() == "profiles"
    )
    package_json = profile / "package.json"
    try:
        package = json.loads(package_json.read_text(encoding="utf-8"))
    except Exception:
        package = {}
    declared_package_manager = str(package.get("packageManager") or "")
    declared_match = re.fullmatch(r"pnpm@(\d+\.\d+\.\d+(?:[-+][0-9A-Za-z.-]+)?)", declared_package_manager)
    package_manager = declared_package_manager if declared_match else "pnpm@11.7.0"
    npm_candidates = [Path(value) for value in (
        shutil.which("npm") or "",
        str(Path(os.environ.get("ProgramFiles", "C:/Program Files")) / "nodejs" / "npm.cmd"),
    ) if value]
    npm = next((path for path in npm_candidates if path.is_file()), None)
    lock_root = (
        profile if (profile / "pnpm-lock.yaml").is_file()
        else profile.parent if (
            (profile.parent / "pnpm-lock.yaml").is_file()
            and (profile.parent / "pnpm-workspace.yaml").is_file()
        ) else Path()
    )
    lockfile_valid = bool(lock_root and lock_root.is_absolute())
    package_json_sha256 = hashlib.sha256(package_json.read_bytes()).hexdigest() if package_json.is_file() else ""
    generated_lock = profile / "package-lock.json"
    lock_generation = None
    if initial.get("returncode") == 0:
        install = initial
    elif not profile_valid or not npm or not package_json_sha256:
        install = {
            "command": [], "returncode": 1, "stdout_tail": "",
            "stderr_tail": "validated profile path, npm launcher, or package manifest unavailable",
            "duration_ms": 0, "timeout": False,
        }
    elif lockfile_valid:
        install = run_command(
            dsh_command(npm, "exec", "--yes", f"--package={package_manager}", "--", "pnpm", "install", "--frozen-lockfile"),
            timeout=540,
            cwd=profile,
        )
    else:
        # Installed DSH profiles are runtime materializations and do not always
        # carry the repository workspace lockfile. Freeze the profile's actual
        # manifest first, then install exactly that generated lock. This is a
        # bounded profile repair, not a global npm update.
        lock_generation = run_command(
            dsh_command(npm, "install", "--package-lock-only", "--ignore-scripts", "--no-audit", "--no-fund"),
            timeout=540,
            cwd=profile,
        )
        if lock_generation.get("returncode") == 0 and generated_lock.is_file():
            install = run_command(
                dsh_command(npm, "ci", "--no-audit", "--no-fund"),
                timeout=540,
                cwd=profile,
            )
        else:
            install = {
                "command": [], "returncode": 1, "stdout_tail": "",
                "stderr_tail": "profile-local package-lock generation failed",
                "duration_ms": 0, "timeout": False,
            }
    after = run_command(dsh_command(dsh, "--version"), timeout=30)
    ok = before.get("returncode") == 0 and install.get("returncode") == 0 and after.get("returncode") == 0
    for record in (before, initial, lock_generation, install, after):
        if record is None:
            continue
        command = record.pop("command", [])
        record["command_sha256"] = hashlib.sha256(json.dumps(command, separators=(",", ":")).encode("utf-8")).hexdigest()
    return {
        "result_status": "success" if ok else "failed",
        "status_ok": ok,
        "capability_proven": ok,
        "failure_reason": "" if ok else "declared_profile_frozen_reinstall_failed",
        "repair_contract": "discovered_headless_profile_manifest_freeze_then_exact_install_v4",
        "package_manager_declared": declared_package_manager,
        "package_manager_effective": package_manager,
        "package_manager_source": "profile_package_json" if declared_match else "official_repository_pin",
        "package_manager_valid": package_manager == "pnpm@11.7.0" or bool(declared_match),
        "profile_path_valid": profile_valid,
        "npm_launcher_found": npm is not None,
        "lockfile_scope": "profile" if lock_root == profile else "profiles_workspace" if lockfile_valid else "missing",
        "lockfile_valid": lockfile_valid,
        "package_json_sha256": package_json_sha256,
        "generated_package_lock_sha256": hashlib.sha256(generated_lock.read_bytes()).hexdigest() if generated_lock.is_file() else "",
        "lock_generation": lock_generation,
        "profile_identity_sha256": hashlib.sha256(str(profile).encode("utf-8")).hexdigest(),
        "before": before,
        "initial_official_install": initial,
        "install": install,
        "after": after,
        "no_trade_guard": True,
        "research_only": True,
    }


def main() -> None:
    parser = argparse.ArgumentParser(); parser.add_argument("--mode", choices=("attestation", "effective_routing", "research_profile_attestation", "headless_canary", "real_research", "blind_hypothesis", "repair_profile"), required=True); parser.add_argument("--input-json")
    args = parser.parse_args()
    # Windows SYSTEM may expose a legacy GBK stdout; ASCII JSON escapes keep the
    # machine-readable envelope lossless instead of failing on model Unicode.
    payload = json.dumps(
        attestation() if args.mode == "attestation" else effective_routing_attestation() if args.mode == "effective_routing" else research_profile_attestation() if args.mode == "research_profile_attestation" else headless_canary() if args.mode == "headless_canary" else blind_hypothesis(args.input_json or "") if args.mode == "blind_hypothesis" else repair_profile() if args.mode == "repair_profile" else real_research(args.input_json or ""),
        ensure_ascii=True,
        sort_keys=True,
    )
    print(payload)


if __name__ == "__main__":
    main()
