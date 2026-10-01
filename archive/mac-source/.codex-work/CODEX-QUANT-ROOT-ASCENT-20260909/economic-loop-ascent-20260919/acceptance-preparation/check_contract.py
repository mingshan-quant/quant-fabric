"""Offline source-contract assertions, NOT an acceptance verdict or signature test."""
import argparse
import ast
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import sys
import unittest

sys.dont_write_bytecode = True
BASE = Path(__file__).resolve().parent
PRE = BASE/'preimage'
sys.path.insert(0, str(PRE/'10_scripts'))
spec = importlib.util.spec_from_file_location('inspected_accept_tool', PRE/'10_scripts/hub_canonical_accept.py')
tool = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tool)
TOOL_AST = ast.parse((PRE/'10_scripts/hub_canonical_accept.py').read_text())
REG_AST = ast.parse((PRE/'10_scripts/canonical_delivery_registry.py').read_text())
DETAILS = {}


def identity(manifest, raw):
    value = {'manifest_id': manifest['manifest_id'], 'manifest_sha256': hashlib.sha256(raw).hexdigest(),
             'active_root_sha256': manifest['active_root_sha256']}
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


class ContractTests(unittest.TestCase):
    def test_historical_accepted_examples_raw_identity_and_projection_match(self):
        inventory = json.loads((BASE/'evidence/current-inventory.json').read_text())
        proof = []
        for row in inventory['recent_accepted']:
            manifest_path = PRE/Path(row['manifest_path']).relative_to('/opt/quant-fabric')
            receipt_path = PRE/Path(row['acceptance_evidence_path']).relative_to('/opt/quant-fabric')
            if not manifest_path.is_file() or not receipt_path.is_file():
                continue
            raw = manifest_path.read_bytes()
            manifest = json.loads(raw)
            receipt_raw = receipt_path.read_bytes()
            receipt = json.loads(receipt_raw)
            self.assertEqual(identity(manifest, raw), receipt['delivery_identity'])
            self.assertEqual(receipt['delivery_identity'], row['delivery_identity'])
            self.assertEqual(hashlib.sha256(raw).hexdigest(), row['manifest_sha256'])
            self.assertEqual(hashlib.sha256(receipt_raw).hexdigest(), row['acceptance_evidence_sha256'])
            self.assertEqual(receipt['decision'], row['canonical_decision'])
            self.assertNotIn('judge_runtime_mutated_after_criteria_freeze', receipt)
            proof.append({'delivery_id':row['delivery_id'],'delivery_identity':row['delivery_identity'],
                'manifest_sha256':row['manifest_sha256'],'acceptance_sha256':row['acceptance_evidence_sha256'],
                'observed_canonical_decision':row['canonical_decision'],
                'raw_and_registry_bindings_match':True,'hmac_reverified':False,
                'economic_scope_expanded':False})
        self.assertEqual(len(proof), 2)
        DETAILS['prior_proof_reuse'] = proof

    def test_active_package_not_pointer_hash_for_current_signer(self):
        root = json.loads((BASE/'evidence/root-and-prior-proof-metadata.json').read_text())['root']
        self.assertNotEqual(root['package_sha256'], root['pointer_sha256'])
        source = ast.get_source_segment((PRE/'10_scripts/hub_canonical_accept.py').read_text(),
            next(n for n in TOOL_AST.body if isinstance(n,ast.FunctionDef) and n.name=='main'))
        self.assertIn('root_sha = load_active_root(ROOT)["sha256"]', source)
        DETAILS['new_freeze_root_binding'] = root

    def test_actual_legacy_writer_null_is_rejected_by_actual_registry_guard(self):
        controls = tool.review_controls({}, argparse.Namespace(), 'a'*64)
        main = next(n for n in TOOL_AST.body if isinstance(n,ast.FunctionDef) and n.name=='main')
        payload = next(n.value for n in ast.walk(main) if isinstance(n,ast.AnnAssign)
            and isinstance(n.target,ast.Name) and n.target.id=='payload')
        field = 'judge_runtime_mutated_after_criteria_freeze'
        expression = next(v for k,v in zip(payload.keys,payload.values) if isinstance(k,ast.Constant) and k.value==field)
        value = eval(compile(ast.Expression(expression), '<actual-writer-field>', 'eval'), {'controls':controls})
        self.assertIsNone(value)
        validator = next(n for n in REG_AST.body if isinstance(n,ast.FunctionDef) and n.name=='acceptance_contract_errors')
        guard = next(n for n in validator.body if isinstance(n,ast.If)
            and any(isinstance(x,ast.Constant) and x.value==field for x in ast.walk(n.test)))
        scope = {'payload':{field:value}, 'errors':[]}
        exec(compile(ast.Module([guard], type_ignores=[]), '<actual-registry-guard>', 'exec'), scope)
        self.assertEqual(scope['errors'], [field+'_type_invalid'])
        DETAILS['signer_legacy_contract_gap'] = {'writer_field':field,'actual_value':value,
            'registry_errors':scope['errors'],'signer_or_registry_entrypoint_executed':False,
            'signing_key_read':False,'positive_receipt_created':False}

    def test_validate_only_precedes_snapshot_parse_copy_and_key_read(self):
        source = (PRE/'10_scripts/hub_canonical_accept.py').read_text()
        self.assertLess(source.index('if args.validate_only:'), source.index('copy_snapshot(source, destinations[layer])'))
        self.assertLess(source.index('if args.validate_only:'), source.index('key = KEY_FILE.read_text'))
        self.assertIn('canonical_acceptance_granted": False', source)
        DETAILS['validate_only_is_not_acceptance'] = True

    def test_frozen_review_flag_is_specific_existing_v9_contract(self):
        policy = json.loads((PRE/'09_configs/v9_r2_compatibility_contract.json').read_text())
        self.assertEqual(policy['acceptance_review']['criteria_id'], 'v9-r2-compatibility-repair-20260825')
        source = (PRE/'10_scripts/hub_canonical_accept.py').read_text()
        for requirement in ('criteria_not_frozen_before_construction','criteria_sha256_not_preregistered',
                            'criteria_id_mismatch','judge_runtime_mutation_visibility_missing'):
            self.assertIn(requirement, source)

    def test_native_cli_flags_and_single_query_deny_default(self):
        native = PRE/'06_services/hermes/hermes-agent'
        parser = (native/'hermes_cli/_parser.py').read_text()
        for flag in ('--query-file','--max-turns','--run-budget','--reasoning','--provider','--toolsets'):
            self.assertIn(flag, parser)
        context = (native/'tools/approval_context.py').read_text()
        self.assertIn('default="deny"', context)
        self.assertIn('return _binary_approval_mode("single_query_mode")', context)
        oneshot = (native/'hermes_cli/oneshot.py').read_text()
        self.assertIn('os.environ["HERMES_YOLO_MODE"] = "1"', oneshot)
        self.assertIn('os.environ["HERMES_ACCEPT_HOOKS"] = "1"', oneshot)
        DETAILS['native_intake'] = {'entry':'hermes chat -Q --query-file',
            'flagged_single_query_default':'deny','top_level_oneshot_excluded':True,
            'no_native_session_launched':True}

    def test_notification_ack_is_not_acceptance(self):
        source = (PRE/'10_scripts/canonical_delivery_registry.py').read_text()
        node = next(n for n in REG_AST.body if isinstance(n,ast.FunctionDef) and n.name=='acknowledge_notification')
        ack = ast.get_source_segment(source,node)
        self.assertIn('"canonical_accepted": False', ack)
        self.assertIn('"event_type": "DELIVERY_NOTIFICATION_ACK"', ack)
        self.assertIn('unknown_delivery_identity', ack)


if __name__ == '__main__':
    output = io.StringIO()
    result = unittest.TextTestRunner(stream=output,verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(ContractTests))
    receipt = {'kind':'OFFLINE_CONTRACT_INSPECTION_NOT_INDEPENDENT_ACCEPTANCE',
        'checks_run':result.testsRun,'assertions_satisfied':result.wasSuccessful(),
        'raw_output':output.getvalue(),'details':DETAILS,
        'remote_writes':False,'model_calls':False,'approval_calls':False,
        'source_hashes':{str(p.relative_to(BASE)):hashlib.sha256(p.read_bytes()).hexdigest() for p in
            [PRE/'10_scripts/hub_canonical_accept.py',PRE/'10_scripts/canonical_delivery_registry.py',Path(__file__)]}}
    (BASE/'evidence/offline-contract-checks.json').write_text(json.dumps(receipt,indent=2)+'\n')
    print(json.dumps(receipt,indent=2))
    raise SystemExit(0 if result.wasSuccessful() else 1)
