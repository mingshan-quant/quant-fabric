"""Build small code custody and replay authentic inputs without active writes."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys
import subprocess
import argparse

ROOT = Path("/opt/quant-fabric")
HERE = Path(__file__).resolve().parent
OUTPUT = HERE / 'review-r13'
sys.path[:0] = [str(HERE / "10_scripts"), str(ROOT / "10_scripts")]
import research_development_finite_allocation as finite
import research_development_supply as supply
import research_proposal_interface as interface
import research_material_contract as material
import research_supply_versions as versions
import research_supply_migration as migration


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def checked(ref):
    path = ROOT / ref["path"]
    if path.resolve() != path or not path.is_file() or sha(path) != ref["sha256"]:
        raise ValueError("original_reference_changed:" + ref["path"])
    return json.loads(path.read_bytes())


def verify_generated_closure(root, compatibility, binding):
    required = {'receiver_identity21.py','prepare_native_intake21.py','handoff21.py',
        'qualification_adapter21.py','receiver_runner21.py','intake-release21.json',
        'receiver-engineering21.json','receiver-config21.template.json'}
    if set(binding['artifacts']) != required:
        raise ValueError('generated_artifact_closure:exact_set')
    for name, reference in binding['artifacts'].items():
        artifact = root / reference['path']
        if (artifact.parent != compatibility or artifact.name != name
                or artifact.resolve() != artifact or artifact.is_symlink()
                or sha(artifact) != reference['sha256']):
            raise ValueError('generated_artifact_closure:' + name)


def save(name, value):
    path = OUTPUT / name
    path.parent.mkdir(parents=True, exist_ok=True)
    data = (json.dumps(value, sort_keys=True, ensure_ascii=False, indent=2) + "\n").encode()
    if path.exists() and path.read_bytes() != data:
        raise ValueError("immutable_review_conflict:" + name)
    if not path.exists():
        with path.open("xb") as stream:
            stream.write(data)
    return {"path": str(path.relative_to(ROOT)), "sha256": sha(path)}


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--bindings-only',action='store_true')
    args=parser.parse_args()
    state=ROOT/'09_configs/research_settlement_receiver_state'
    captures={}
    for directory in (HERE.parent/'events',HERE.parent/'independent-consumer-review-r5',HERE.parent/'independent-consumer-review-r6',HERE.parent/'independent-consumer-review-r8',HERE.parent/'independent-consumer-review-r9',HERE.parent/'independent-consumer-review-r10',HERE.parent/'independent-consumer-review-r11',HERE.parent/'independent-consumer-review-r12'):
        for path in directory.rglob('receipt.json'):
            if path.stat().st_size>16384:continue
            value=json.loads(path.read_bytes())
            if value.get('schema')=='native-run/v1':
                key=value['binding']['run_id']
                if key in captures:raise ValueError('duplicate_native_capture_identity')
                captures[key]=path
    native=[]
    for intent_path in sorted(state.rglob('launch-intent.json')):
        value=json.loads(intent_path.read_bytes());unit=str(value.get('unit',''))
        if not unit.startswith('qf-native-'):continue
        receipt_path=captures.get(unit.removeprefix('qf-native-'))
        if receipt_path is None:raise ValueError('native_capture_missing')
        native.append(dict(intent={'path':str(intent_path.relative_to(ROOT)),'sha256':sha(intent_path)},
            receipt={'path':str(receipt_path.relative_to(ROOT)),'sha256':sha(receipt_path)}))
        if json.loads(receipt_path.read_bytes())['execution']['reason'] == 'timeout':
            reconciliation = HERE / 'raw/r11-terminal-reconciliation.json'
            if unit != 'qf-native-consumer-migration-r11-qual' or not reconciliation.is_file():
                raise ValueError('unknown_timeout_requires_reconciliation')
            native[-1]['terminal_reconciliation'] = dict(
                path=str(reconciliation.relative_to(ROOT)), sha256=sha(reconciliation))
    save('native-quiescence-history.json',dict(schema_version='observed_native_terminal_binding_v1',
        attempts=native,meaning='Terminal process observation only; failures/usage preserved, NOT acceptance or retry authority'))
    registry_path = ROOT / "09_configs/research_programs_v1.json"
    registry_raw = registry_path.read_bytes()
    pointer = json.loads(registry_raw)["development_supply"]
    ref = {k: pointer[k] for k in ("path", "sha256")}
    policy = checked(ref)
    if policy["policy_id"] != "economic-loop-c01-finite-governed-successor-09":
        raise ValueError("active_policy_changed")
    base = ROOT / Path(ref["path"]).parent
    intent = json.loads((base / "registration-intent.json").read_bytes())
    bindings = intent["bindings"]
    native = finite.read_decision(ROOT, bindings)
    historical_pins = finite.qualification(ROOT, bindings, native, live=False)
    finite.validate_plan(ROOT, intent)
    request_path = base / "requests/001/request.json"
    decision_path = request_path.with_name("decision.json")
    before = {str(p.relative_to(ROOT)): sha(p) for p in
              (registry_path, base / "policy.json", request_path, decision_path)}
    req = json.loads(request_path.read_bytes())
    old = json.loads(decision_path.read_bytes())
    received = supply.received_proposal(ROOT, req, supply.canonical_request(
        ROOT, req["task"]["task_id"], policy["canonical_floor"]))
    supply.authenticate_archival_request(policy, req, supply.canonical_request(
        ROOT, req["task"]["task_id"], policy["canonical_floor"]))
    rows = supply.planning_rounds(ROOT, policy, [dict(directory=request_path.parent,
        sequence=1, request=req, decision=old)])
    if received["status"] != "HONEST_ABSTAIN" or rows[0]["decision"]["status"] != "HONEST_ABSTAIN":
        raise ValueError("authentic_abstention_not_verified")
    replacements = {"consumer_version": save("descriptors/consumer_version.json", versions.consumer_descriptor(HERE)),
                    "proposal_interface": save("descriptors/proposal_interface.json", interface.interface_descriptor(HERE)),
                    "material_contract": save("descriptors/material_contract.json", material.descriptor(HERE))}
    current_pins = {name: sha(HERE / "10_scripts" / name) for name in finite.REQUIRED_SOURCES}
    changes = {name for name, pin in current_pins.items() if historical_pins.get(name) != pin}
    if not changes <= migration.CHANGED:
        raise ValueError("unscoped_source_changes:" + repr(sorted(changes - migration.CHANGED)))
    baseline = {}
    for name in sorted(current_pins):
        path = ROOT / "10_scripts" / name
        if not path.exists():
            baseline[name] = None
            continue
        baseline[name] = sha(path)
        if name in changes:
            dest = OUTPUT / "preimage/10_scripts" / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            data = path.read_bytes()
            if dest.exists() and dest.read_bytes() != data:
                raise ValueError("preimage_changed:" + name)
            if not dest.exists():
                dest.write_bytes(data)
    scope = dict(schema_version=migration.SCHEMA, policy=ref, policy_id=policy["policy_id"],
        original_descriptors={k: policy[k] for k in migration.DESCRIPTORS},
        replacement_descriptors=replacements, original_source_pins=historical_pins,
        replacement_source_pins=current_pins, effects=migration.EFFECTS)
    for rel, pin in before.items():
        if sha(ROOT / rel) != pin:
            raise ValueError("active_history_changed_during_review:" + rel)
    save("consumer_migration_scope.json", scope)
    entries = [ROOT/'10_scripts/self_operating_daemon.py',
        ROOT/'10_scripts/observer_candidate_bridge.py',
        ROOT/'06_services/cloud-hub-api/main.py',
        ROOT/'06_services/cloud-hub-api/venv/bin/uvicorn',HERE/'runtime_probe.py']
    api = ROOT/'06_services/cloud-hub-api'
    uvicorn = next((api/'venv/lib').glob('python*/site-packages/uvicorn/__init__.py'))
    save('consumer_owner_scope.json', dict(schema_version='research_consumer_owner_scope_v1',
        entrypoints={str(p):sha(p) for p in entries},
        import_modules={'main':{'path':str(api/'main.py'),'sha256':sha(api/'main.py')},
                        'uvicorn':{'path':str(uvicorn),'sha256':sha(uvicorn)}}))
    save("preimage/source_pins.json", baseline)
    import deploy_accepted as deploy
    proposal=deploy.launchers(sha(OUTPUT/'consumer_migration_scope.json'),sha(OUTPUT/'consumer_owner_scope.json'))
    plan=dict(before_sha256={str(p):sha(p) if p.exists() else None for p in proposal},
              after_sha256={str(p):hashlib.sha256(v).hexdigest() for p,v in proposal.items()})
    save('launcher-plan.json',plan)
    for path,data in proposal.items():
        copy=OUTPUT/'proposed-launchers'/str(path).lstrip('/')
        copy.parent.mkdir(parents=True,exist_ok=True)
        if copy.exists() and copy.read_bytes()!=data:raise ValueError('launcher_proposal_conflict')
        if not copy.exists():copy.write_bytes(data)
    tests=subprocess.run([sys.executable,'-B','-m','unittest','discover','-s',str(HERE),'-p','test_*.py','-v'],
                         capture_output=True,text=True,timeout=30)
    if tests.returncode!=0:raise ValueError('builder_tests_failed:'+tests.stderr)
    test_result=dict(exit_code=tests.returncode,stdout=tests.stdout,stderr=tests.stderr,
        no_network=True,no_production_writes=True,not_independent_acceptance=True)
    test_identity=hashlib.sha256(json.dumps(test_result,sort_keys=True).encode()).hexdigest()
    save('builder-tests-'+test_identity+'.json',test_result)
    if args.bindings_only:
        print(json.dumps({'scope':str(OUTPUT/'consumer_migration_scope.json'),
            'scope_sha256':sha(OUTPUT/'consumer_migration_scope.json'),
            'status':'BINDINGS_ONLY_NOT_FROZEN_NOT_ACCEPTED'}))
        return
    receipt = dict(schema_version="finite_consumer_builder_replay_v1",
        at_utc=datetime.now(timezone.utc).isoformat(),
        status="CANDIDATE_READ_ONLY_REPLAY_NOT_DEPLOYED",
        model="gpt-6.1-sol", reasoning_effort="high", speed="UNVERIFIED",
        model_evidence="Mac exact current session turn_context 2026-09-29T23:21:18.033Z; service_tier null, Standard not proven",
        historical_signed_qualification="VERIFIED_USING_ORIGINAL_SIGNER_AND_REGISTRY_EVENT",
        original_source_count=len(historical_pins), replacement_source_count=len(current_pins),
        original_status=old["status"], authenticated_interpretation=received["status"],
        effective_planning_status=rows[0]["decision"]["status"],
        original_hashes_unchanged=before, evidence_reference=received["reference"],
        planning_disposition=rows[0]["decision"]["planning_disposition"],
        changes=sorted(changes), budgets_unchanged=policy["budget"],
        no_model_call=True, no_economic_execution=True, no_registry_mutation=True,
        no_independent_acceptance_claim=True)
    # A replay is a new observation, not an overwrite of a previous observation.
    name = "replay-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ") + ".json"
    result = save(name, receipt)
    import canonical_delivery_registry as canonical
    files=[]
    relevant=list((HERE/'10_scripts').glob('*.py'))+list(HERE.glob('test_*.py'))+[HERE/'prepare_review.py',HERE/'prepare_material.py',HERE/'deploy_accepted.py',HERE/'runtime_probe.py',HERE/'prospective_probe.py',HERE/'legacy_terminal_guard.py',HERE/'collect_terminal.py']
    relevant+=list(p for p in (HERE/'material-context-r1').glob('*.json'))
    relevant+=list(p for p in (HERE/'raw').glob('*.json'))
    relevant+=list(p for p in OUTPUT.rglob('*') if p.is_file() and p.name!='manifest.json')
    compatibility=HERE/'receiver-compat'
    binding=json.loads((compatibility/'receiver-binding.json').read_bytes())
    verify_generated_closure(ROOT, compatibility, binding)
    relevant+=list(p for p in compatibility.rglob('*') if p.is_file() and '__pycache__' not in p.parts)
    for p in sorted(set(relevant)):
        if '__pycache__' in p.parts:continue
        files.append({'path':str(p.relative_to(ROOT)),'sha256':sha(p),'bytes':p.stat().st_size})
    manifest=dict(schema_version='qf_scoped_builder_delivery_v1',mission='CODEX-QUANT-ROOT-ASCENT-20260909',
        manifest_id='CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/finite-consumer-migration-r13',
        active_root_sha256=canonical.root_sha256(),builder='OpenAI Codex',
        registry_role='CURRENT_FROZEN_DELIVERY',independent_acceptance=False,economic_result_delta=0,
        scope='Same-policy finite consumer correction and fenced existing-owner launch integration; NOT economic acceptance, allocation, profitability or whole Mission acceptance',
        consumer_migration_scope=scope,consumer_owner_scope=json.loads((OUTPUT/'consumer_owner_scope.json').read_bytes()),
        receiver_compatibility=binding,
        material_revision=dict(descriptor=next({'path':str(p.relative_to(ROOT)),'sha256':sha(p)} for p in relevant
            if p==HERE/'material-context-r1/descriptor.json'),
            role='PREVIOUSLY_OMITTED_OBSERVED_DEVELOPMENT_SPEC_NOT_NEW_MARKET_OR_ECONOMIC_EVIDENCE'),
        history_unchanged={k:v for k,v in before.items() if k!=str(registry_path.relative_to(ROOT))},
        files=files,required_review='Fresh independent candidate/code/replay/owner/rollback review. Production rollout only after real signature/Registry receipt. Runtime deployment remains separately pending.')
    frozen_manifest=save('manifest.json',manifest)
    print(json.dumps({'manifest':frozen_manifest,'files':len(files),'candidate_only':True}))
    print(json.dumps(dict(receipt=result, status=receipt["status"],
                         changes=receipt["changes"], historical_qualification=receipt["historical_signed_qualification"])))


if __name__ == "__main__":
    main()
