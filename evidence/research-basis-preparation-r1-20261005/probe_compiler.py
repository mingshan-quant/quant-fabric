"""Execute only three pure feature methods extracted from the pinned DSL renderer.

Never imports generated strategy/Freqtrade or runs signal, trading, admission APIs.
Synthetic signal/risk envelope is parser scaffolding, never a research proposal.
"""
import ast
import copy
import hashlib
import importlib.util
from pathlib import Path

from prepare_basis import feature_fragment, require

DSL_SHA = "7f92c67204eafea1e780ebba6ce4f60c02fb2b25f3b1ca8ae8f264259d135300"


def load_dsl(path):
    path = Path(path)
    require(hashlib.sha256(path.read_bytes()).hexdigest() == DSL_SHA, "consumer_source_pin")
    spec = importlib.util.spec_from_file_location("pinned_pure_dsl", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)  # The byte-pinned module has stdlib imports only.
    return module


def compiler_core(dsl_path, fragment=None):
    import numpy as np
    import pandas as pd
    dsl = load_dsl(dsl_path)
    fragment = copy.deepcopy(fragment or feature_fragment())
    envelope = {"schema_version": fragment["consumer_schema"], "research_only": True,
        "live_forbidden": True, "deploy_forbidden": True, "dry_run_forbidden": True,
        "timeframe": "1h", "startup_candle_count": 240,
        "features": fragment["features"], "runtime_inputs": fragment["runtime_inputs"],
        "signals": {"enter_long": {"op": "is_finite", "feature": "basis_z90_full_prior"}},
        "risk": {"stoploss": -0.1, "minimal_roi": {"0": 0.1}}}
    normalized = dsl.validate_execution_contract(envelope)
    source = dsl.render_strategy_source("PreparationParserScaffold", normalized)
    tree = ast.parse(source)
    cls = next(n for n in tree.body if isinstance(n, ast.ClassDef))
    names = {"_source_series", "_transform", "populate_indicators"}
    methods = [n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name in names]
    require(len(methods) == 3, "consumer_methods")
    # Construct no IStrategy and execute no generated module top-level/imports/signals.
    scope = {"np": np, "pd": pd, "DataFrame": pd.DataFrame}
    methods_tree = ast.fix_missing_locations(ast.Module(body=methods, type_ignores=[]))
    exec(compile(methods_tree, "pinned-generated-feature-methods", "exec"), scope)
    core = type("FeatureMethodsOnly", (), {k: scope[k] for k in names})()
    core.DSL_CONTRACT = normalized
    proof = {"status": "PREPARATION_ONLY", "renderer_sha256": DSL_SHA,
        "generated_method_ast_sha256": hashlib.sha256(ast.dump(methods_tree, include_attributes=False).encode()).hexdigest(),
        "executed_methods": sorted(names), "synthetic_envelope_only": True,
        "full_strategy_imported": False, "signals_executed": False,
        "proposal_interface_admission": "NOT_RUN", "pandas": pd.__version__, "numpy": np.__version__}
    return core, proof
