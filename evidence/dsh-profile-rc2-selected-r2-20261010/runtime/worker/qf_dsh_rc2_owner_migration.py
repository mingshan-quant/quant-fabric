"""Pure rc.2 owner/overlay candidate. Does not load services, settings or models."""
import copy
APIS=('dsh-settings','dsh-agent-default-model','dsh-agent','dsh-agent-loop','dsh-llm','dsh-deepseek-llm-api-extensions','dsh-llm-deepseek-api-key')
def need(ok,code):
    if not ok:raise ValueError('QF_RC2_'+code)

RC2_KEEP={
 '@deepseek-ai/cordis-plugin-timer','@deepseek-ai/dsh-llm',
 '@deepseek-ai/dsh-deepseek-llm-api-extensions','@deepseek-ai/dsh-session',
 '@deepseek-ai/dsh-session-log-deepseek','@deepseek-ai/dsh-agent',
 '@deepseek-ai/dsh-agent-default-model','@deepseek-ai/dsh-credentials-local',
 '@deepseek-ai/dsh-llm-pi-ai','@deepseek-ai/dsh-session-persistence-jsonl',
 '@deepseek-ai/dsh-session-projection','@deepseek-ai/dsh-tools',
 '@deepseek-ai/dsh-system-prompt','@deepseek-ai/dsh-agent-loop',
 '@deepseek-ai/dsh-llm-deepseek-api-key','@deepseek-ai/dsh-headless/startup',
 '@deepseek-ai/dsh-headless'
}
def migration_requirements(snapshot):
    need(snapshot.get('schema')=='qf_dsh_rc2_selected_profile_public_v1','MIGRATION_SNAPSHOT_SCHEMA')
    expected={'@deepseek-ai/'+x for x in APIS}
    rows=snapshot.get('api_sources',[])
    need(isinstance(rows,list) and all(isinstance(x,dict) for x in rows),'MIGRATION_API_SHAPE')
    names=[x.get('package') for x in rows]
    need(len(set(names))==len(names),'MIGRATION_DUPLICATE_API')
    missing=sorted(expected-set(names))
    unbound=sorted(x['package'] for x in rows if x['package'] in expected and x.get('official_rc2_match') is not True)
    return {'schema':'qf_dsh_rc2_owner_migration_candidate_v1',
      'public_api_source_binding_complete':not missing and not unbound,
      'missing_api_packages':missing,'unbound_api_packages':unbound,
      'settings_owner':'@deepseek-ai/dsh-settings',
      'settings_constructor_must_not_run_during_collection':True,
      'legacy_settings_auto_import':'CONSTRUCTOR_CAN_RENAME_SETTINGS_YAML_AND_WRITE_PROFILE',
      'research_settings_policy':'DISABLE_OWNER_IN_CANDIDATE_OVERLAY_NO_AUTO_IMPORT',
      'default_model_api':'currentSelection', 'model_selection_api':'installModelSelection',
      'api_extension_api':['register','prepare','idempotent_accept'],
      'route_owner':'@deepseek-ai/dsh-llm-deepseek-api-key',
      'credential_reference':'UNREAD_NOT_VALIDATED_BY_PUBLIC_COLLECTION',
      'paid_authorized':False,'wire_qualified':False,
      'remaining_runtime_bindings':['actual composed entries from qualified pure getter',
         'all original guard transitive source pins under their actual origins',
         'actual Node and native filesystem custody','final provider route and no auxiliary calls',
         'applicable request/resource/Root/acceptance'],
      'static_snapshot_is_effective_profile':False}

def rc2_overlay(entries):
    """Construct only: caller must later bind genuine composed getter and all sources.
    No mutations of the input or persisted profile; no new resource or acceptance.
    """
    need(isinstance(entries,list) and len(entries)<=256,'OVERLAY_ENTRIES')
    copied=copy.deepcopy(entries);ids=set();names=set()
    for row in copied:
        need(isinstance(row,dict) and isinstance(row.get('id'),str) and row['id'] not in ids,'OVERLAY_ENTRY_ID')
        ids.add(row['id']);name=row.get('name');need(isinstance(name,str),'OVERLAY_ENTRY_NAME');names.add(name)
        need(not any(k in row for k in ('isolate','intercept','filter','group')),'OVERLAY_UNSUPPORTED_SCOPE')
        row['disabled']=name not in RC2_KEEP
        if name=='@deepseek-ai/dsh-tools':row['config']={'mode':'native','parallel':1}
        if name=='@deepseek-ai/dsh-agent-loop':row['config']={'agents':[],'parallel':1}
    need(RC2_KEEP<=names,'OVERLAY_REQUIRED_OWNER_MISSING')
    need('@deepseek-ai/dsh-settings' in names,'OVERLAY_RC2_SETTINGS_OWNER_MISSING')
    need('@deepseek-ai/dsh-settings-file' not in names and '@deepseek-ai/dsh-llm-deepseek' not in names,'OVERLAY_OLD_OWNER_MIX')
    return {'schema':'qf_dsh_rc2_overlay_construction_v1','entries':copied,
      'construction_only':True,'settings_owner_disabled':True,'profile_qualified':False,
      'wire_qualified':False,'paid_authorized':False,'boot_or_persist_allowed':False}
