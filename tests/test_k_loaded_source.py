"""Original Source Loader on a reconstructed temp tree; no business calls."""
from pathlib import Path
import hashlib, importlib, importlib.util, json, os, sys, tempfile

ROOT = Path(__file__).resolve().parents[1]
path = ROOT/'tools/source_build/owned_v2/rebuild_k_published_RUN101.py'
spec = importlib.util.spec_from_file_location('_k_published_rebuild', path)
builder = importlib.util.module_from_spec(spec)
spec.loader.exec_module(builder)
temporary = tempfile.TemporaryDirectory(prefix='k_published-loaded-Source-')
prepared = Path(temporary.name).resolve()/'prepared'
result = builder.rebuild(ROOT, prepared)
profile = json.loads((prepared/'RUN/profile.json').read_bytes())
manifest = json.loads((prepared/'RUN/SOURCE_BUILD_MANIFEST.json').read_bytes())
run = prepared/result['RUN']
spec = importlib.util.spec_from_file_location('_original_profile_verifier', run/'research_run_profile.py')
verifier = importlib.util.module_from_spec(spec)
spec.loader.exec_module(verifier)
denials = []

def audit(event, args):
    if event == 'open':
        path, mode, flags = args
        if type(path) in (str, bytes) and os.fsdecode(path).rsplit('/', 1)[-1] in {
                '.env', 'canonical_delivery_acceptance.key', 'worker_node_credentials.json'}:
            denials.append('SECRET')
            raise PermissionError('SOURCE_TEST_SECRET_DENIED')
        if (type(mode) is str and any(c in mode for c in 'wax+')) or (
                type(flags) is int and flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND)):
            denials.append('WRITE')
            raise PermissionError('SOURCE_TEST_WRITE_DENIED')
    if event.startswith(('socket.', 'subprocess.')) or event in {'os.system', 'os.exec', 'os.posix_spawn'}:
        denials.append('NETWORK_CHILD')
        raise PermissionError('SOURCE_TEST_NETWORK_CHILD_DENIED')

sys.addaudithook(audit)
verifier.install(prepared, profile, profile['profiles']['control'])
# Import only changed/affected Source entry declarations, rather than the whole
# business module collection. The original verifier still checks all101 bytes.
public = set()
for name in ('deterministic_preengine_snapshot.py', 'deterministic_snapshot_query.py',
             'qf_current_reader_r8_r2.py', 'qf_current_reader_binding_r8_r2.py',
             'research_deterministic_grant.py', 'qf_current_eligible_issuer_r8.py',
             'qf_typed_migration_r2/loaded.py'):
    module = importlib.import_module(verifier.module_name(name))
    assert module._QF_VERIFIED_SOURCE_SHA == manifest['files'][name]['sha256']
    public.add(name)
cost = importlib.import_module('qf_ft9_received_cost_r1')
cost.cost()  # Original six Source-loader declarations only; no cost computation.
_, flat = verifier.verify(prepared, profile, profile['profiles']['control'], loaded=True)
reader = importlib.import_module('qf_current_reader_r8_r2')
binding = importlib.import_module('qf_current_reader_binding_r8_r2')
assert binding.qualification(reader) is reader
loaded = importlib.import_module('qf_typed_migration_r2.loaded')
grant = importlib.import_module('research_deterministic_grant')
issuer = importlib.import_module('qf_current_eligible_issuer_r8')
for module in (binding, grant, issuer):
    loaded.module(module)
assert issuer.ISSUER_SHA == grant._QF_VERIFIED_SOURCE_SHA == manifest['files']['research_deterministic_grant.py']['sha256']
for name in ('raw_file', 'physical', 'decode', 'latest_tasks'):
    assert issuer.checked_function(grant, issuer.ISSUER_SHA, name) is getattr(grant, name)
assert len(flat) == 101 and len(public) == 7 and not denials
print(json.dumps({'Source_only': True, 'whole_profile_Source_files': 101, 'explicit_affected_module_targets': 7,
    'private_cost_Source': 6, 'ReaderR2_qualified': True, 'g_cde44_and_issuer_qualified': True,
    'business_SQLite_Native_calls': False, 'denials': denials, 'production_adoption': False}, sort_keys=True))
temporary.cleanup()
