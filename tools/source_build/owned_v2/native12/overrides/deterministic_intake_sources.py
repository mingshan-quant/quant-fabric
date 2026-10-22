"""A protected, immutable control closure beside the unchanged RUN sources.

This publication supplies source identity only. Native Hermes activation and
the original signer/Registry still decide authority. It never migrates the old
consumer scope, imports API/observer, or authorizes research execution.
"""
import hashlib
import json
from pathlib import Path
import stat

SCHEMA = 'hermes_zero_model_intake_activation_v2_isolated_sources'
PUBLICATION = 'hermes_intake_source_publication_v1'
MEMBERS = frozenset({
    'active_root_contract.py', 'canonical_delivery_registry.py',
    'deterministic_delegation_review.py', 'deterministic_intake_sources.py',
    'hermes_deterministic_intake.py', 'hub_canonical_accept.py',
    'research_consumer_bootstrap.py', 'research_deterministic_grant.py',
    'research_development_supply.py', 'research_development_supply_contract.py',
})

DAILY_SCHEMA='hermes_zero_model_intake_activation_v4_daily_sources'
DAILY_MEMBERS=MEMBERS|{'research_daily_envelope_v1.py','research_run_profile.py'}
PROBE_SCHEMA='hermes_zero_model_intake_activation_v3_fixed_D_probe_sources'
PROBE_MEMBERS=MEMBERS|{'owned_D_interpreter_review_v1.py','deterministic_preengine_snapshot.py','deterministic_snapshot_query.py','deterministic_snapshot_sandbox.py'}

def need(ok, reason):
    if not ok: raise ValueError('intake_sources:'+reason)

def publication_stat(path):
    return path.lstat()

def source_directory(root, pins, relative, schema=SCHEMA):
    root=Path(root)
    need(type(pins) is dict and set(pins)==(DAILY_MEMBERS if schema==DAILY_SCHEMA else PROBE_MEMBERS if schema==PROBE_SCHEMA else MEMBERS) and
         all(type(v) is str and len(v)==64 and all(c in '0123456789abcdef' for c in v)
             for v in pins.values()), 'exact_control_closure')
    digest=hashlib.sha256(json.dumps(pins,sort_keys=True,separators=(',',':')).encode()).hexdigest()
    expected='11_packages/research_supply/issuer-source-'+digest+'/runtime'
    need(relative==expected, 'versioned_source_directory')
    directory=root/relative
    need(directory.resolve(strict=True)==directory, 'canonical_source_directory')
    for p in (directory,*directory.parents):
        st=publication_stat(p)
        need(stat.S_ISDIR(st.st_mode) and st.st_uid==0 and st.st_mode&0o022==0,
             'protected_source_directory')
        if p==root: break
    return directory

def checked_sources(root, activation):
    need(activation.get('schema_version')in {SCHEMA,PROBE_SCHEMA,DAILY_SCHEMA},'explicit_control_version')
    directory=source_directory(root,activation['source_pins'],activation['source_directory'],activation['schema_version'])
    import research_deterministic_grant as g
    import sys
    for name,pin in activation['source_pins'].items():
        path=directory/name;st=publication_stat(path)
        need(stat.S_ISREG(st.st_mode) and st.st_uid==0 and st.st_mode&0o022==0,
             'protected_source_file')
        need(g.sha(g.raw_file(path,524288))==pin, 'control_source_drift:'+name)
        module=sys.modules.get(name[:-3])
        if module is not None:
            need(Path(module.__file__)==path and
                 getattr(module,'_QF_VERIFIED_SOURCE_SHA',None)==pin,
                 'qualified_control_import:'+name)
    return directory
