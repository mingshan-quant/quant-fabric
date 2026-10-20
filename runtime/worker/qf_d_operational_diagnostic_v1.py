"""Finite first-failure projection; no writes, retry, or authority inference."""
import ast
from copy import deepcopy

SCHEMA = 'bounded_operational_positive_failure_v3'
FIELD = '_d_operational_diagnostic_v1'
SEAL = object()
STAGES = frozenset(('SOURCE_IDENTITY', 'ENTRY_ASSEMBLY', 'SELECTOR', 'CUSTODY',
    'PACKAGE', 'CONFIG_SNAPSHOT', 'INTENT', 'HOST', 'OWNER', 'RUNTIME',
    'PROJECT_WINDOW', 'CONFIG_WINDOW', 'CONFIG_POSTIMAGE', 'MEDIATED_CUT',
    'PHASE_PREPARE', 'INITIALIZE_CONFIGURE', 'RESULT_BOUND', 'TERMINAL',
    'CLEANUP', 'UNAVAILABLE'))
CLASSES = frozenset(('ValueError', 'OSError', 'PermissionError',
    'FileNotFoundError', 'ImportError', 'AttributeError', 'TypeError'))


class Proof:
    def __init__(self, error, stage, entered):
        self.seal = SEAL
        self.error = error
        self.stage = stage
        self.effect_boundary_entered = entered
        self.fixed_source_frames = None


class Recorder:
    def __init__(self):
        self.first = None
        self.effect_boundary_entered = False

    def capture(self, error, stage):
        assert stage in STAGES
        # Called inside the statement's exception handler, before context exits.
        if self.first is None:
            self.first = error
        if valid(error) is None:
            try:
                proof = Proof(error, stage, self.effect_boundary_entered)
                if self.first is error:
                    try:
                        import qf_fixed_frame_facts_r2 as fixed_frames
                        proof.fixed_source_frames = fixed_frames.project(error)
                    except BaseException:
                        pass
                setattr(error, FIELD, proof)
            except BaseException:
                pass

    def enter_effect_boundary(self):
        self.effect_boundary_entered = True


def valid(error):
    proof = getattr(error, FIELD, None)
    return proof if (type(proof) is Proof and proof.seal is SEAL
        and proof.error is error and proof.stage in STAGES
        and type(proof.effect_boundary_entered) is bool) else None


def stage_for(node):
    text = ast.unparse(node)
    pairs = (
        ('original_custody(', 'CUSTODY'), ('stage.package(', 'PACKAGE'),
        ('config_snapshot(', 'CONFIG_SNAPSHOT'), ('HostProcessChain(', 'HOST'),
        ('actual_unbound_original_config_required', 'CONFIG_SNAPSHOT'),
        ('verify_host(', 'HOST'), ('OnDemandStorageOwner(', 'OWNER'),
        ('verify_runtime(', 'RUNTIME'), ('claimed.Window(', 'PROJECT_WINDOW'),
        ('parent_C.Window(', 'CONFIG_WINDOW'), ('stage.config_bytes(', 'CONFIG_POSTIMAGE'),
        ('authority.open_cut(', 'MEDIATED_CUT'), ('PositivePhase(', 'PHASE_PREPARE'),
        ('_initialize_then_configure(', 'INITIALIZE_CONFIGURE'),
        ('result_fits_submission(', 'RESULT_BOUND'))
    for token, stage in pairs:
        if token in text:
            return stage
    if 'intent' in text or 'binding = stage.validate_intent' in text:
        return 'INTENT'
    return 'TERMINAL'


def instrument(entry):
    """Wrap the original statements, without removing or reordering guards."""
    entry = deepcopy(entry)
    def block(nodes, top=False):
        result = []
        custody_seen = False
        for node in nodes:
            if isinstance(node, ast.With):
                node.body = block(node.body)
                stage = ('CUSTODY' if not custody_seen else 'TERMINAL') if top else 'CUSTODY'
                custody_seen = True
            else:
                stage = 'SELECTOR' if top and not custody_seen else stage_for(node)
            # Preserve the docstring and Return unwrapped.
            if isinstance(node, ast.Return) or (isinstance(node, ast.Expr)
                    and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str)):
                result.append(node)
                continue
            body = [node]
            if stage == 'INITIALIZE_CONFIGURE':
                body.insert(0, ast.parse('_diagnostic_recorder.enter_effect_boundary()').body[0])
            handler = ast.ExceptHandler(type=ast.Name(id='BaseException', ctx=ast.Load()),
                name='_diagnostic_error', body=[
                    ast.parse('_diagnostic_recorder.capture(_diagnostic_error, ' + repr(stage) + ')').body[0],
                    ast.Raise(exc=None, cause=None)])
            result.append(ast.Try(body=body, handlers=[handler], orelse=[], finalbody=[]))
        return result
    entry.body = block(entry.body, top=True)
    return ast.fix_missing_locations(entry)


def result(error, positive, config_codes, positive_codes=()):
    proof = valid(error)
    layer, predicate = positive.failure_code(error)
    value = error.args[0] if type(error) is ValueError and len(error.args) == 1 else None
    prefix = 'D_positive_bootstrap:config_v2:'
    if type(value) is str and value.startswith(prefix) and value[len(prefix):] in config_codes:
        layer, predicate = 'CONFIG_ADAPTER', value[len(prefix):]
    prefix = 'D_positive_bootstrap:'
    if (layer == 'UNAVAILABLE' and type(value) is str and value.startswith(prefix)
            and value[len(prefix):] in positive_codes):
        layer, predicate = 'POSITIVE_SOURCE', value[len(prefix):]
    old = positive.held_result(error)['details']
    mediated_reply = None
    if layer == 'MEDIATED_CUT' and predicate == 'CURRENT_MEDIATED_SOURCE_UNPROVEN':
        try:
            module = positive.sys.modules.get(positive.authority.MODULE)
            if module is not None and positive.pin(module) == positive.authority.SOURCE_SHA256:
                mediated_reply = module.bounded_reply_failure(error)
        except BaseException:
            pass
    actor_census = None
    if layer == 'ACTOR_SOURCE' and predicate == 'NATIVE_CENSUS_CHANGED':
        try:
            module = positive.sys.modules.get(positive.authority.MODULE)
            if module is not None:
                actor_census = module.actor.census_failure(error)
        except BaseException:
            pass
    native_timing = (positive.native_read_timing(error) if predicate in
        ('parent_native_read_deadline', 'parent_native_shared_deadline') else None)
    return {'status': 'failed', 'summary': 'finite_operational_positive_initialization_held',
        'details': {'schema': SCHEMA, 'source_layer': layer, 'predicate': predicate,
            'stage': proof.stage if proof else 'UNAVAILABLE',
            'exception_class': type(error).__name__ if type(error).__name__ in CLASSES else 'UNCLASSIFIED',
            'first_failure_preserved': proof is not None,
            'effect_boundary_entered': proof.effect_boundary_entered if proof else None,
            'D_initialization_effect_attempted': old['D_initialization_effect_attempted'],
            'raw_error_exported': False, 'engine_started': False, 'admission_issued': False,
            'reservation_refunded': False, 'same_claim_retry': False,
            **({'native_read_timing': native_timing} if native_timing is not None else {}),
            **({'fixed_source_frames': proof.fixed_source_frames} if proof is not None
                and type(proof.fixed_source_frames) is dict else {}),
            **({'mediated_reply_diagnostic': mediated_reply} if mediated_reply is not None else {}),
            **({'actor_census_diagnostic': actor_census} if actor_census is not None else {})}, 'evidence_count': 0}
