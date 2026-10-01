"""Independent bounded countercases. Synthetic authority is never acceptance."""
import ast
import contextlib
import copy
import hashlib
import importlib
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import types
from unittest.mock import patch

G = Path("/Users/dengmingshan/Documents/阿里云分布式量化项目组/.codex-work/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/continuation-20260928-r71-r4/successor-r9/auto-successor-r1/expression-r17/successor-intake-r34/grammar-propagation-r4")
D = G / "independent-review/pending-reconcile-r1"
QPATH = G / "pending-consumer-r8/qualification/scoped_review_r8.py"
sys.path.insert(0, str(D))
import test_pending as T
import test_owner_adapter as O

def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module

Q = load(QPATH, "independent_r8_driver")
cases = []
def rejected(name, function, reason):
    try:
        function()
    except (ValueError, RuntimeError) as exc:
        assert reason in str(exc), (name, str(exc))
        cases.append(dict(name=name, rejected=str(exc)))
    else:
        raise AssertionError(name + ": unexpectedly accepted")

# Real original bootstrap plus exact copied source bytes in disposable scratch.
with tempfile.TemporaryDirectory(prefix="independent-owner-", dir="/tmp") as temp:
    root = Path(temp).resolve()
    scripts = root / "10_scripts"
    scripts.mkdir()
    files = {"research_consumer_bootstrap.py": O.BOOTSTRAP,
             "research_development_supply.py": T.OLD,
             "research_development_supply_contract.py": T.CONTRACT}
    for name, original in files.items():
        shutil.copyfile(original, scripts / name)
    pins = {name: hashlib.sha256((scripts / name).read_bytes()).hexdigest() for name in files}
    names = {name[:-3] for name in files}
    assert not names & set(sys.modules), "fresh isolated fixture required"
    meta = list(sys.meta_path)
    try:
        with patch.dict(os.environ, {"QF_ROOT": str(root)}), patch.dict(sys.modules, {}):
            finder = O.B.install(root, pins, {})
            supply = importlib.import_module("research_development_supply")
            bootstrap = importlib.import_module("research_consumer_bootstrap")
            before = dict(vars(supply))
            actual_derive = O.A.derive_observer
            def isolated_derive(value):
                owned = actual_derive(value)
                assert owned.__code__.co_filename == str(O.ADAPTER)
                assert owned.__globals__ is not supply.__dict__
                assert not any(k.startswith("_QF_") for k in owned.__globals__)
                return lambda: T.run_observer(T.NEW, copy.deepcopy(T.ROWS), owned=owned)
            with patch.object(O.A, "derive_observer", isolated_derive):
                for _ in range(2):
                    records = O.A.observe()
                    assert records[0] == ("canonical", T.ROWS[1]["request"]["task"]["task_id"])
                    assert records[-1][1] == "IN_FLIGHT"
            assert dict(vars(supply)) == before and finder in sys.meta_path
            cases.append(dict(name="real_finder_checked_observe_twice", same_source_globals=True,
                              derived_code_owner="adapter", new_task_operations=0))
            with patch.object(bootstrap, "__file__", str(root / "foreign.py")):
                rejected("wrong_bootstrap_physical_identity", O.A.observe, "original_bootstrap_identity")
            (scripts / "research_development_supply.py").write_bytes(b"DRIFT = True\n")
            rejected("loaded_supply_physical_drift", lambda: actual_derive(supply), "source_identity:")
            adapter = root / "adapter.py"
            shutil.copyfile(O.ADAPTER, adapter)
            adapter_pin = hashlib.sha256(adapter.read_bytes()).hexdigest()
            assert bootstrap.checked(adapter, adapter_pin, 1048576) == O.ADAPTER.read_bytes()
            adapter.write_bytes(b"raise AssertionError('must not execute')\n")
            rejected("checked_exec_adapter_drift", lambda: bootstrap.checked(adapter, adapter_pin, 1048576),
                     "source_identity:")
            fixture_source = scripts / "fixture_not_imported.py"
            fixture_source.write_bytes(b"FIXTURE_ONLY = True\n")
            fixture_pin = hashlib.sha256(fixture_source.read_bytes()).hexdigest()
            rejected("owner_import_allowlist_not_extended", lambda: O.B.install(root, {fixture_source.name: fixture_pin},
                     {"pending_decision_adapter": {"path": str(adapter), "sha256": adapter_pin}}),
                     "owner_module")
    finally:
        sys.meta_path[:] = meta

# Q.helpers must refuse a local/foreign report namespace, before any loader/native call.
rejected("actual_namespace_guard", Q.helpers, "actual_report_namespace")

# Exercise real original installed/recheck through the actual R8 cache method.
sys.path.insert(0, str(G / "future-receiver-r6"))
import test_loader_paths_r6 as L
with tempfile.TemporaryDirectory(prefix="independent-r8-loader-", dir="/tmp") as temp:
    root = Path(temp).resolve()
    with patch.dict(os.environ, {"QF_ROOT": str(root)}):
        f = L.LoaderFixture(root)
        try:
            with patch.object(Q, "ROOT", root), patch.object(Q, "module", lambda *args: f.factory):
                Q._SOURCE_PROOF = None
                path = root / f.source["path"]
                proof = Q.authenticate_current_source(path, f.source["sha256"])
                for _ in range(3):
                    assert Q.authenticate_current_source(path, f.source["sha256"]) == proof
                assert f.calls["installed"] == 1 and f.calls["recheck"] == 3
                cases.append(dict(name="R8_actual_factory_fresh_then_three_rechecks",
                                  installed=1, recheck=3, signature_root_boundary="SYNTHETIC"))
                rejected("R8_cached_source_reference_mismatch",
                    lambda: Q.authenticate_current_source(path, "d"*64), "same_process_source_binding")
                (root / "10_scripts/research_development_supply.py").write_bytes(b"DRIFT = True\n")
                rejected("R8_cached_source_drift", lambda: Q.authenticate_current_source(path, f.source["sha256"]),
                         "source_hash:")
        finally:
            f.cleanup()
            Q._SOURCE_PROOF = None

# Full actual prepare/validate/run control flow with real hash/path/immutable file guard.
# Source acceptance and historical inventory are explicit synthetic boundaries.
Q = load(QPATH, "independent_r8_resource_fixture")
guard = load(G.parent / "bounded_receiver_resource34_r2.py", "real_file_guard_fixture")
with tempfile.TemporaryDirectory(prefix="independent-r8-resource-", dir="/tmp") as temp:
    root = Path(temp).resolve()
    Q.ROOT = root
    Q.HERE = root / "04_reports/scoped-r8/qualification"
    Q.HERE.mkdir(parents=True)
    Q.__file__ = str(Q.HERE / QPATH.name)
    shutil.copyfile(QPATH, Q.__file__)
    Q.EXPECTED_HERE = Q.HERE
    Q.CONTROL = root / "09_configs/research_settlement_receiver_state/scoped-reviews-r8"
    Q.CONTROL.mkdir(parents=True, mode=0o700)
    Q.RESOURCE = Q.CONTROL / "resource-v1.json"
    Q.PRIOR_RESOURCE = root / "09_configs/research_settlement_receiver_state/old-r4/resource-v3.json"
    Q.UPPER = root / "04_reports/upper.json"
    Q.SOURCE35 = root / "04_reports/source58.json"
    Q.PHASES = {key: (run, Q.HERE.parent / "deployment" /
                ("review" if key == "qualification" else "runtime-review") / "manifest.json")
                for key, (run, _) in Q.PHASES.items()}
    def write(path, value):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(value if isinstance(value, bytes) else guard.encoded(value))
        return guard.reference(root, path)
    guard.OWNER_REF = write(root / "04_reports/owner.json", {"fixture": "NOT_OWNER_AUTHORITY"})
    upper = {"authorization": {"source": guard.OWNER_REF, "mission": guard.MISSION},
             "expires_at": "2030-01-01T00:00:00+00:00"}
    Q.UPPER_PIN = write(Q.UPPER, upper)["sha256"]
    pins = T.SCOPE["replacement_source_pins"]
    Q.SOURCE35_PIN = write(Q.SOURCE35, {"fixture": "NOT_SOURCE_ACCEPTANCE"})["sha256"]
    refs = [write(root / ("history/h%02d/launch-intent.json" % i), {"historical_fixture": i})
            for i in range(58)]
    prior = {"limits": {"global_total": 58}, "upper_config": guard.reference(root, Q.UPPER),
             "owner_source": guard.OWNER_REF, "historical_intents": refs[:56]}
    Q.PRIOR_RESOURCE_PIN = write(Q.PRIOR_RESOURCE, prior)["sha256"]
    prior_bytes = Q.PRIOR_RESOURCE.read_bytes()
    inventory = {r["path"]: {} for r in refs}
    original = types.SimpleNamespace(inventory=lambda root: inventory)
    relay = types.SimpleNamespace(locked=lambda path: contextlib.nullcontext(), sha=lambda b: hashlib.sha256(b).hexdigest())
    runner = types.SimpleNamespace(inline_arguments=lambda *args: (["FORBIDDEN_NATIVE_FIXTURE"], "fixture-unit"))
    Q.helpers = lambda: (guard, relay, runner, original)
    Q.authenticate_current_source = lambda path, pin: {
        "source_manifest": {"path": str(path.relative_to(root)), "sha256": pin}, "source_pins": pins,
        "external_acceptance": "EXPLICIT_SYNTHETIC_BOUNDARY"}
    with contextlib.redirect_stdout(io.StringIO()):
        Q.prepare()
    value = guard.decode(guard.raw(Q.RESOURCE))
    assert value["limits"] == {"historical_debits":58, "additional_calls":2, "global_total":60,
        "parallel":1, "paid_retries":0, "max_turns":24, "run_seconds":300, "timeout":330}
    assert len(value["historical_intents"]) == 58 and Q.PRIOR_RESOURCE.read_bytes() == prior_bytes
    cases.append(dict(name="prepare_58_plus_two_only_prior_bytes_retained", prior_bytes_unchanged=True,
                      global_total=60, paid_calls=0))
    request = write(Q.HERE / "qualification-request.txt", b"EXPLICIT FIXTURE NOT HERMES REQUEST\n")
    driver_ref = guard.reference(root, Path(Q.__file__))
    manifest = {"registry_role":"CURRENT_FROZEN_DELIVERY", "scoped_review_resource":value,
        "scoped_review_resource_reference":guard.reference(root,Q.RESOURCE),
        "prior_manifest":guard.reference(root,Q.SOURCE35),
        "consumer_migration_scope":{"replacement_source_pins":pins},
        "files":[dict(ref,bytes=len(guard.checked(root,ref))) for ref in (request,driver_ref)]}
    write(Q.PHASES["qualification"][1], manifest)
    Q.validate("qualification")
    cases.append(dict(name="actual_validate_fixture_all_guards_traversed",
                      source_acceptance_and_inventory="EXPLICIT_SYNTHETIC_BOUNDARIES"))
    original_value = copy.deepcopy(value)
    def mutation_case(name, mutate, reason):
        changed = copy.deepcopy(original_value)
        mutate(changed)
        write(Q.RESOURCE,changed)
        rejected(name,lambda:Q.validate("qualification"),reason)
        write(Q.RESOURCE,original_value)
    mutation_case("wrong_prior_resource",lambda v:v["prior_prepared_resource"].update(sha256="0"*64),
                  "immutable_previous_spent_revision")
    mutation_case("hidden_limit_reset",lambda v:v["limits"].update(historical_debits=56),
                  "exact_frozen_resource")
    mutation_case("changed_purpose_target",lambda v:v["purposes"]["qualification"].update(target_path="foreign.json"),
                  "unique_declared_purposes")
    mutation_case("changed_purpose_request",lambda v:v["purposes"]["qualification"].update(request_path="foreign.txt"),
                  "unique_declared_purposes")
    mutation_case("replaced_historical_debit",lambda v:v["historical_intents"][0].update(sha256="0"*64),
                  "reference_hash")
    mutation_case("expired_resource",lambda v:v.update(created_at="2000-01-01T00:00:00+00:00",
                  expires_at="2000-01-01T03:00:00+00:00"),"finite_time_window")
    foreign = "history/foreign/launch-intent.json"
    inventory[foreign] = {}
    rejected("foreign_unplanned_debit",lambda:Q.validate("qualification"),"bounded_global_inventory")
    del inventory[foreign]
    debit = Q.intent("qualification")
    write(debit,{"existing":"SPENT_OR_UNKNOWN_ATTEMPT"})
    inventory[str(debit.relative_to(root))] = {}
    guard.NATIVE_TEMPLATE = write(root / "04_reports/template.json",
        {"args":["fixture","--max-turns","1","--run-budget","1","--timeout","1"]})
    with patch.object(Q.subprocess,"run",side_effect=AssertionError("NO_NATIVE_OR_SYSTEMD")):
        rejected("already_charged_no_paid_retry",lambda:Q.run("qualification"),"never_repeat_paid_delta_review")
    assert Q.PRIOR_RESOURCE.read_bytes() == prior_bytes
print(json.dumps({"cases":cases,"case_count":len(cases),"scratch":"/tmp",
    "authority_attestation":"NONE_EXPLICIT_SYNTHETIC_BOUNDARIES",
    "production_operations":0,"model_calls":0,"signing":False},sort_keys=True))
