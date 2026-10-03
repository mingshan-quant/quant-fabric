"""Construct an isolated owner-route candidate; never import/run the observer."""
import ast
import copy
import hashlib
import json

BRIDGE_SHA = 'c6e06a5da0b6383f21b677155541bf512074018da103914e3c1cb4be9afe5a77'
OWNER_SHA = '5fb6bdd6ea78514ef66a401c0b3359156cdbcfc56095d69663f51a15a785b187'
R4 = '/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1/expression-r17/successor-intake-r34/grammar-propagation-r4'
OLD_PATH = R4 + '/independent-review/pending-reconcile-r1/owner/pending_decision_adapter.py'
OLD_SHA = '84a4b57ad3605d980d2cfd0b4eda6a6602373337826ea0004e31adf58a79db10'
NEW_PATH = R4 + '/transport-initial-r12/transport-qualified-r1/candidate/pending_decision_adapter.py'
NEW_SHA = '0cea5afbedff40a48238d0b0ee1ddc80d502e2ffefe5df6845f5416ab6d9f17c'
BRIDGE_PATH = '/opt/quant-fabric/10_scripts/observer_candidate_bridge.py'


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def build(bridge, owner_bytes, adapter):
    if sha(bridge) != BRIDGE_SHA:
        raise ValueError('original_bridge_drift')
    if sha(owner_bytes) != OWNER_SHA:
        raise ValueError('original_owner_scope_drift')
    owner = json.loads(owner_bytes)
    if owner['entrypoints'].get(BRIDGE_PATH) != BRIDGE_SHA or owner['entrypoints'].get(NEW_PATH) != NEW_SHA:
        raise ValueError('existing_owner_binding')
    if sha(adapter) != NEW_SHA:
        raise ValueError('existing_new_adapter_drift')
    if bridge.count(OLD_PATH.encode()) != 1 or bridge.count(OLD_SHA.encode()) != 1:
        raise ValueError('exact_two_literal_sites')
    candidate = bridge.replace(OLD_PATH.encode(), NEW_PATH.encode(), 1).replace(OLD_SHA.encode(), NEW_SHA.encode(), 1)
    original_tree = ast.parse(bridge)
    candidate_tree = ast.parse(candidate)
    changed = []
    class Normalize(ast.NodeTransformer):
        def visit_Constant(self, node):
            if node.value == NEW_PATH:
                changed.append('path'); return ast.copy_location(ast.Constant(OLD_PATH), node)
            if node.value == NEW_SHA:
                changed.append('sha256'); return ast.copy_location(ast.Constant(OLD_SHA), node)
            return node
    normalized = Normalize().visit(copy.deepcopy(candidate_tree))
    if sorted(changed) != ['path', 'sha256'] or ast.dump(original_tree) != ast.dump(normalized):
        raise ValueError('non_route_semantics_changed')
    compile(candidate_tree, 'isolated_observer_candidate_bridge.py', 'exec')  # Compile only.
    proposed_owner = copy.deepcopy(owner)
    proposed_owner['entrypoints'][BRIDGE_PATH] = sha(candidate)
    return candidate, proposed_owner
