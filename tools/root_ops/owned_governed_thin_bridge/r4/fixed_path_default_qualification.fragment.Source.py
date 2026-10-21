def fixed_path_default_module(actual, loaded):
    """Two exact original modules; no generic Name/literal evaluator change.

    Every declared function still runs the original complete function checker.
    Only its exact final not_a_fixed_literal refusal for the build-listed Path
    default case has this additional fixed binding proof. No body is skipped.
    """
    from qf_typed_migration_r2 import native_source
    specifications = {
        'research_program_controller': (
            'a56afcee7c9c3e72196faa10f5e035c77863ecd9612ad5a05bd5f845ec563849',
            'ROOT', {'resolve':0, 'build_task':0, 'validate_registered_task':0,
                'admission_guard':0, 'registered_contract_paths':0, 'canonical_program_rows':0,
                'compatibility_parent':0, 'program_runtime':0, 'observed_program_evidence':0,
                '_program_runtime':0}),
        'worker_dispatch_gate': (
            'e1065fcd55e2e4f7d4498cbc775c0adeb145c6ba3fcb7cb6589db52287324a87',
            'DEFAULT_ROOT', {'evaluate_worker_dispatch':4}),
    }
    need(actual.__name__ in specifications, 'FIXED_PATH_DEFAULT_MODULE_SET')
    pin, root_name, root_positions = specifications[actual.__name__]
    path = ROOT/Path(PROFILE_REL).parent/'runtime'/(actual.__name__+'.py')
    need(actual.__file__ == str(path) and
         getattr(actual,'_QF_VERIFIED_SOURCE_SHA',None) == pin, 'FIXED_PATH_DEFAULT_MODULE_ORIGIN')
    raw = loaded.read_source(path,pin)
    compiled = compile(raw,str(path),'exec',dont_inherit=True)
    tree = loaded.ast.parse(raw)
    loaded.constants(actual,tree)
    root_value = vars(actual).get(root_name)
    need(type(root_value) is type(Path('/opt/quant-fabric')) and
         root_value == Path('/opt/quant-fabric'), 'FIXED_PATH_MODULE_ROOT_BINDING')
    handled = set()
    for node in tree.body:
        need(not isinstance(node,loaded.ast.ClassDef), 'FIXED_PATH_UNEXPECTED_CLASS')
        if not isinstance(node,loaded.ast.FunctionDef):
            continue
        value = vars(actual).get(node.name)
        try:
            loaded.function(value,loaded.nested(compiled,node.name),node,actual,compiled)
        except ValueError as error:
            if str(error) != 'not_a_fixed_literal' or node.name not in root_positions:
                raise
            # Original function() has already verified CodeType/globals/closure
            # and the full contextmanager wrapper, before its final defaults().
            checked = value.__wrapped__ if node.decorator_list else value
            declared = node.args.defaults
            defaults = checked.__defaults__ or ()
            position = root_positions[node.name]
            need(len(defaults) == len(declared) and 0 <= position < len(declared),
                 'FIXED_PATH_DEFAULT_ARITY')
            for index, (current, expression) in enumerate(zip(defaults,declared)):
                if index == position:
                    need(isinstance(expression,loaded.ast.Name) and expression.id == root_name and
                         current is root_value, 'FIXED_PATH_DEFAULT_BINDING')
                else:
                    need(native_source.default_matches(current,expression,actual,compiled),
                         'FIXED_PATH_OTHER_DEFAULT_CHANGED')
            expected = {arg.arg:expression for arg,expression in
                zip(node.args.kwonlyargs,node.args.kw_defaults) if expression is not None}
            kw = checked.__kwdefaults__ or {}
            need(set(kw) == set(expected) and all(native_source.default_matches(
                 kw[name],expression,actual,compiled) for name,expression in expected.items()),
                 'FIXED_PATH_KW_DEFAULT_CHANGED')
            handled.add(node.name)
    need(handled == set(root_positions), 'FIXED_PATH_EXACT_DEFAULT_CASES')
    return actual
