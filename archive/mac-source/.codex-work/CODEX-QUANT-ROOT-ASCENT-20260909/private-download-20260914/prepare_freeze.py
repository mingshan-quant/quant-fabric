"""Index only consumed evidence and recovery dependencies for this successor."""
import hashlib
import json
from context import B, REMOTE, save, stage_files

def sha(raw):return hashlib.sha256(raw).hexdigest()
def main():
    runtime=json.loads((B/'runtime/final-runtime.json').read_bytes())
    proof=json.loads((B/'runtime/verified-live-chain.json').read_bytes())
    recovery=json.loads((B/'worker-sidecar/recovery118/RECOVERY_MANIFEST.json').read_bytes())
    assert (B/'worker-sidecar/recovery118/READBACK.json').is_file()
    patterns=['OWNER_CONTINUATION.txt','intake-receipt.json','drive-source-metadata.json','DELIVERY.md','ACCEPTANCE-DELTA.md',
       'frontend-identity.json','frontend-source.json','tcp-facts.json','network-topology.json','transport-facts.json',
       'probe117/*.json','probe118/*.json','runtime/*.json',
       'hub/plan.json','hub/preimage/**/*.py','hub/candidate/**/*.py','hub/*receipt*.json',
       'hub/rollback-drill.json','hub/tcp-rollback-behavior.json','hub/test_mux_tcp.py','hub/test_api_receipt_r2.py',
       'hub/live-transition-transport.json','hub/post-deploy-runtime.json',
       'server-sidecar/mux/r2/*.json','server-sidecar/mux/r2/*.py','server-sidecar/mux/r2/*.diff',
       'server-sidecar/mux/r2/candidate/*.py','server-sidecar/mux/r2/preimage/*.py',
       'worker-sidecar/r2/*','worker-sidecar/r2/candidate/*.py','worker-sidecar/test*.py','worker-sidecar/tests-run*.json',
       'worker-sidecar/candidate/*.py','worker-sidecar/preimage/*.py','worker-sidecar/proposed.patch',
       'worker-sidecar/*receipt*.json','worker-sidecar/DELIVERY-before-errno.json',
       'worker-sidecar/recovery118/*','governance-sidecar/DELIVERY.json','governance-sidecar/governance-report.json',
       'governance-sidecar/README.md','governance-sidecar/HANDOFF_TO_HERMES.txt',
       'publication118-final/*.py','publication118-final/*.json','publication118-final/worker-v118/*',
       'test_worker118_final.py','build_worker118_final.py','publish118.py','probe118.py',
       'source/10_scripts/*.py','context.py','final_runtime.py','verify_live_chain.py','capture_probe.py','deploy_hub.py','prepare_hub.py','prepare_freeze.py','freeze_delivery.py']
    paths=sorted(set(p for pattern in patterns for p in B.glob(pattern) if p.is_file() and '__pycache__' not in p.parts))
    refs=[{'relative_path':str(p.relative_to(B)),'path':REMOTE+'/'+str(p.relative_to(B)),
           'sha256':sha(p.read_bytes()),'bytes':p.stat().st_size,'role':'BUILDER_RAW_TEST_SOURCE_OR_CUSTODY_REFERENCE'} for p in paths]
    for path in ('publication118-final/packaged-preflight-tests.json','publication118-final/publication-tests.json','hub/rollback-drill.json'):
        assert json.loads((B/path).read_bytes())['pass'] is True
    facts={'task_id':'CODEX-QUANT-ROOT-ASCENT-20260909','scope_id':'QF-20260914-PRIVATE-DOWNLOAD-SAME-ROOT-CLOSURE-R1',
      'fact_cutoff':runtime['at'],'status':'DELIVERY_READY_FOR_INDEPENDENT_ACCEPTANCE',
      'whole_mission_complete':False,'qualified_review_claimed':False,'independent_acceptance':False,
      'active_root_sha256':'ba8287dca5d3f4484cd346f03f601cad05e0884a5e67f1c63957eb6213c94f8d',
      'parent_manifest_sha256':'d148d520c9c9300247abbb2898133df0332d2bff262a750bb055a7dba074766b',
      'parent_registry_accepted_at':'2026-09-13T16:10:53Z',
      'root_cause':{'historical_socket_timeout_exact_phase':'UNKNOWN: discarded by old child/parent error projection',
        'final_api_deterministically_blocks_private_input':'REFUTED_BY_UNMODIFIED117_COUNTERFACTUAL',
        'tcp_cleanup_defect':'REPRODUCED_AND_FIXED; not proven cause of historical task timeout',
        'replay_receipt_conflict':'REPRODUCED_BEFORE118_PUBLICATION_AND_FIXED'},
      'live_chain':proof,'deployed':runtime['deployed'],
      'builder_tests':{'final_package_preflight':25,'native_publisher_updater':33,'focused_replay':11,
         'mux_cleanup':16,'api_response_target_runtime':5,'real_loopback_tcp_recovery':4,
         'post_activation_recovery':25,'transport_projection_suite':30},
      'economic_result_increment':0,'new_economic_attempts':0,'economic_evidence_class':'NONE; probes NON_ECONOMIC_DIAGNOSTIC',
      'research_identity_cost_input_engine_unchanged':True,'timeout_increased':False,
      'same_root_preflight':{'auth':'retained node-bound/no-public-fallback; real118authenticated GET',
         'TLS':'real production verified-TLS privateGET; historicalTLS failure not proven',
         'reload':'no historical reload at failedclaim; final loadedsource/PID/header bound',
         'bytes_integrity':'real268972bytes exactSHA; child and parent validation',
         'deadline':'40preflight/180economicdownload/1800economicengine unchanged; parent harddeadline',
         'error_propagation':'finite phase/HTTP/header/bytes/errno and child-unavailable UNKNOWN',
         'partial_upload_replay':'original immutable evidence reused; no newGET; changedidentity refused',
         'mux':'both-side/sibling cleanup bounded; peerRST alone does not prove applicationfailure'},
      'economic_continuation':{'owner_budget_reapproval_required':False,'authority':'SOP-2.13 conditional post-acceptance Hermes successor only',
         'old117_allocation':'CONSUMED_NOT_REUSABLE','fresh_successor_created_by_builder':False,
         'constraints':{'same_frozen_events':73,'max_seconds':1800,'concurrency':1,'economic_retries':0,'model_calls':0,'external_paid':0,'real_funds':False}},
      'gaps':['qualified independent verdict and its canonical receipt absent for this freeze',
         'Codex-callable authenticated Hermes review ingress unproven; outbound notification is not inbound review',
         'historical finer timeout phase unrecoverable','long-term natural failure-rate improvement unmeasured',
         'passive117 socket collector hit its outerSSH timeout; no samples retained; not a Worker failure',
         'Google unattended authorization/readback must be recorded separately from session connector upload'],
      'evidence':refs}
    p=save('delivery-facts.json',facts)
    staged=stage_files(paths+[p])
    q=save('delivery-staging-receipt.json',staged);stage_files([q])
    print(json.dumps({'files':len(refs),'facts_sha256':sha(p.read_bytes()),'bytes_staged':sum(x['bytes'] for x in refs)}))

if __name__=='__main__':main()
