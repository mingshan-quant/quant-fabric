"""Assemble the single scoped Builder package from completed, bound receipts."""
import datetime
import hashlib
import json
from pathlib import Path
from context import B, REMOTE, save, stage_files

def read(name):return json.loads((B/name).read_bytes())
def digest(raw):return hashlib.sha256(raw).hexdigest()
def once(name,text):
    p=B/name;raw=text.encode()
    if p.exists():assert p.read_bytes()==raw
    else:
        with p.open('xb') as f:f.write(raw)
    return p
def meta(raw):
    line=raw.splitlines()[0]
    assert line.startswith('<!-- quant-handoff ') and line.endswith(' -->')
    return json.loads(line[len('<!-- quant-handoff '):-4])

def main():
    natural=read('runtime/natural-proof.json');deployment=read('runtime/deployment.json')
    assert natural['status']=='NATURAL_PROJECTION_VERIFIED'
    hubtests=read('runtime/hub-isolated-tests-r2.json');assert hubtests['returncode']==0
    captures=read('runtime/consumers-after-mac-readback.json')
    hubdoc=next(r for r in captures['hub']['files'] if r['path'].endswith('/latest_handoff.md'))
    state=json.loads(next(r['text'] for r in captures['mac']['files'] if r['path'].endswith('/pull-state.json')))
    macdoc=next(r for r in captures['mac']['files'] if r['path'].endswith('CODEX-QUANT-ROOT-ASCENT-20260909.md'))
    assert hubdoc['sha256']==natural['document_sha256']
    mac_match=(state['remote_sha256']==hubdoc['sha256'] and hubdoc['text'] in macdoc['text'])
    assert mac_match,'WAIT_EXISTING_MAC_CONSUMER_NOT_YET_MATCHED'
    google=read('publication/google-final-readback.json');gm=meta(google['content'])
    cloud=json.loads(next(r['text'] for r in captures['hub']['files'] if r['path'].endswith('/consumer-state.json')))
    destinations={'hub':natural,'mac':{'status':'EXISTING_RECEIVER_EXPLICIT_ONE_SHOT_MATCHED_READBACK',
      'observation':captures['mac']['at'],'path':macdoc['path'],'entry_sha256':macdoc['sha256'],
      'source_sha256':state['remote_sha256'],'source_revision':state['remote_revision'],
      'source_bytes_embedded_exactly':mac_match,'new_scheduler':False,'manual_receiver_run':True,
      'natural_revision413_readback':'NOT_YET_OBSERVED; prior20:05 poll preceded Hub publication; existing15-minute timer retained'},
      'google':{'status':'READABLE_OLD_CONTENT_NOT_NEW_PUBLICATION','file_id':google['file_id'],
        'revision':gm['revision'],'source_generated_at':gm['source_generated_at'],
        'sha256':digest(google['content'].encode()),'observed_at':google['observed_at'],'new_uploads':0},
      'hub_unattended_google':cloud}
    save('runtime/destination-proof.json',destinations)
    before=read('runtime/before-change.json');after=read('runtime/after-switch.json')
    protected_suffixes=('current_root_package.json','local-worker-client_windows_v1_manifest.json',
      '/cloud-hub-api/main.py','worker_transport_mux.py','private-download-20260914/frozen/delivery-manifest.json')
    protected=[]
    for r in before['files']:
        if not r['path'].endswith(protected_suffixes):continue
        newer=next(n for n in after['files'] if n['path']==r['path']);assert r['sha256']==newer['sha256']
        protected.append({k:r[k] for k in ('path','sha256','bytes')})
    assert before['services']==after['services']
    projection=read('projection/DELIVERY.json');pending=read('pending/pending-transfer-manifest.json')
    names=['intake/receipt.json','support/submission-receipt.json','support/hub-submission-receipt.json',
      'runtime/deployment.json','runtime/hub-isolated-tests.json','runtime/hub-isolated-tests-r2.json',
      'runtime/natural-proof.json','runtime/destination-proof.json','runtime/after-switch.json',
      'runtime/mac-explicit-receiver.json',
      'publication/google-final-readback.json','publication/target-folders.json',
      'pending/pending-transfer-manifest.json','pending/integration-receipt.json','pending/index-behavior-tests.json',
      'pending/INTEGRATION.md','pending/MECHANISM_AUDIT.json','pending/test_pending_manifest.py','pending/pending_manifest.py',
      'pending/tests-20260913T194628209974Z.json','pending/reference-integration/REFERENCE_PLAN.json',
      'pending/reference-integration/index-before.json','pending/reference-integration/index-after.json',
      'pending/reference-integration/cloud-reference.pending-20260914-r1.json',
      'projection/INTEGRATION.md','projection/deployment-plan.json','projection/test_projection.py',
      'projection/coordination-20260913T193747197592Z.json','projection/current-structure.json',
      'projection/natural-consumer.json','projection/'+projection['test_receipt'],
      'governance/REPORT.json','governance/HANDOFF.md',
      'deploy_projection.py','integrate_pending.py','test_index_integration.py','verify_natural.py','freeze_delivery.py']
    names += [str(p.relative_to(B)) for directory in ('candidate','preimage','test_dependencies')
              for p in (B/'projection'/directory).rglob('*.py')]
    refs=[]
    for name in sorted(set(names)):
        raw=(B/name).read_bytes();refs.append({'relative_path':name,'sha256':digest(raw),'bytes':len(raw),
             'role':'BUILDER_EVIDENCE_NOT_INDEPENDENT_ACCEPTANCE'})
    facts={'schema':'qf_scoped_builder_delivery_v1','mission':B.parent.name,
      'record_id':'QF-20260914-KNOWLEDGE-PUBLICATION-CLOSURE-R1','fact_cutoff':captures['hub']['at'],
      'status':'DELIVERY_READY_FOR_INDEPENDENT_ACCEPTANCE','whole_mission_complete':False,
      'root_cause':'Legitimate retained 6185813-byte state exceeded the selector64KiB and independent facts4MiB consumer bounds. C1 was indexed but not rendered as current attributed coordination.',
      'changes':deployment['deployed'],'architecture':'One complete16MiB/1M-value/depth64 bounded snapshot, strict JSON, streaming final identity fence; small output contract and existing sole writer/journal retained. No new dependency or scheduler.',
      'source_clock_policy':'Time-only rewrites retain publication-time source identity; status/freshness/coverage changes update; existing hourly refresh preserved.',
      'natural_consumption':natural,'destinations':destinations,'protected_unchanged':protected,
      'service_pids_unchanged':True,'tests':{'hub_behavior':38,'pending_inventory':19,'reference_writer':5,
        'first_hub_fixture_packaging_error':'Missing retained C1 fixture, no deployment; fixed by staging original fixture. Failed receipt preserved.',
        'functional_rollback':'Exact source preimages restore original normal behavior and known large-input failure; index atomic writer restored exact original bytes.'},
      'pending_items':{'count':pending['counts']['declared_payloads_verified'],'layer03':0,'new_queue':False,
        'raw_originals':'Local original ZIP and nested bytes held; no Google upload and no alternate transfer of rejected material.',
        'metadata_consumer':'Existing indexed cloud-reference successor; this is not an active arbitrary-file uploader.'},
      'support':read('support/submission-receipt.json'),
      'economic_history':'Worker118 engineering accepted with notes at18:24:05Z. One settled exposed73-event development negative result exists. C1 source corrects interpretation, not a new engine run or economic acceptance.',
      'economic_formula':'net = gross_filled - fees + funding; slippage embedded in gross_filled',
      'new_economic_attempts':0,'new_economic_evidence':0,'new_research_allocation':False,
      'governance':'1000 sign randomizations remain a new unallocated candidate. Existing86 rejected entries do not prove global opportunity exhaustion.',
      'external_gaps':['OpenAI human diagnosis/resolution pending; UI confirms escalation, no case ID displayed.',
        'Google still revision411. Hub offline Google grant absent; different from platform safety refusal.',
        'New knowledge repair requires scoped Hermes independent review. Registry discovery/notice does not prove reviewer claim.'],
      'next_receiver':'cloud-hub-01 / Hermes through existing native review and registry notice; no new model invocation or stopped session restart',
      'raw_package_ref':{'local_path':str(B/'intake/OWNER_PACKAGE.zip'),'sha256':'edc6882fb1e1482ebf0b3eae18c32adabba246a4bb0bec50214cdbcb7671cf0b','Hub_raw_copy':False},
      'evidence_references':refs}
    save('delivery-facts.json',facts)
    text=f'''# Knowledge Publication Correction

Same Mission: CODEX-QUANT-ROOT-ASCENT-20260909
Record: QF-20260914-KNOWLEDGE-PUBLICATION-CLOSURE-R1
Status: Builder delivery ready for independent acceptance. Not whole-Mission completion.

## Actual Change
Two consumer files now share one complete, strictly bounded state snapshot.
The 6,185,813-byte legitimate source was previously refused by64KiB/4MiB readers.
Limits are16MiB,1,000,000 values and depth64; no source truncation or deletion.
C1 coordination is visible as a hash-bound attributed claim, not independent acceptance.
Source time, raw integrity, observed state, formal acceptance and new research budget remain separate.
Only existing google_upload index reference changed; C1 source/coordination stayed byte-identical.

## Actual Consumers
Hub natural observer produced revision {natural['revision']}; source read time {natural['source_generated_at']}.
Document SHA256: `{natural['document_sha256']}`.
Existing Mac receiver was explicitly run once and read back this exact Hub content, revision {state['remote_revision']}.
The20:05 natural Mac poll preceded this publication; revision413 natural Mac consumption is not claimed. Existing15-minute timer is unchanged.
Google fresh read remains revision {gm['revision']}, source {gm['source_generated_at']}; no new upload.
Hub unattended publisher records {cloud['status']}; a session connector read is not offline authorization.
The rejected originals remain local.16 payloads are indexed with hashes/layers/targets/holds, none promoted to03.

## Support
The authenticated official Help Center confirms escalation to a support specialist and email follow-up.
No case number, human diagnosis or resolution is displayed. Only sanitized fault information was submitted.
No security setting, Google authorization, tool channel or rejected content was changed to evade refusal.

## Tests And Recovery
38 Hub isolated behavior tests passed;19 inventory and5 exact-reference writer checks passed.
The first Hub test run lacked one copied fixture. Its failure is preserved; no production switch happened then.
Two source preimages and original index are retained. Recovery tests execute restored behavior, not merely compile.
Restoring the old code intentionally restores its known large-state refusal; it is not a claimed healthy fix.
No service restart, Worker change, new scheduler, economic attempt or protected authority change occurred.

## Economic Scope
Previously completed73-event development negative result is preserved, not zero executions.
This repair adds0 economic results. Cost formula is gross_filled-fees+funding; slippage is already in gross.
No randomized successor allocation or repeat experiment was made.

## Independent Review
Hermes is the named next reviewer. Frozen registry receipt is in `../frozen-receipt.json` after registration.
Discovery/notification is not reviewer claim, acceptance, or canonical economic consumption.
`ACCEPTANCE.md` contains bounded review/recovery checks. Full evidence references are in `delivery-facts.json`.
Hub entry: `{REMOTE}/frozen/delivery-manifest.json`.
Original package custody is local; it was not reuploaded through an alternate path.
'''
    once('DELIVERY.md',text)
    once('ACCEPTANCE.md','''# Independent Acceptance Delta

Receiver: cloud-hub-01 / Hermes. Builder: Codex. Use original Mission and this scoped correction, not Builder PASS labels.

1. Recompute frozen manifest, deployed two-file hashes and retained preimages. Verify Root/API/Worker identity did not change.
2. Inspect actual 6MiB source, natural helper receipt and hash-matched Hub-only source custody in runtime/natural-proof.json. Recompute projection in a separate temporary root. Do not publish protected source bodies.
3. Independently run projection/test_projection.py using an isolated directory. Include current6MiB,12MiB, exact bound/overbound, structure/depth, malformed/duplicate JSON, concurrent replacement/in-place mutation, stale/future source and instruction/credential-shaped fields. Preserve old test receipts; do not enter economic records.
4. Verify publication-time source SHA/time survives clock-only producer rewrites and DEDUP_NOOP; meaningful state/freshness changes advance the existing sole-writer journal. Inject each journal boundary and recover without duplicate revision. Restore exact two source preimages in the fixture and exercise normal behavior plus the known old large-input failure.
5. Verify the existing locked index changed only google_upload reference; C1 and old cloud reference remain. Recompute16 payload identities from original local custody when legally available; unavailable original bytes are a specific custody access gap, not assumed verified.
6. Read Google, Hub, Mac independently. Current Google411 must not be called newly published. Verify held content remains held, no second upload queue, no03 promotion, no safety bypass. Support status is actual UI escalation with no visible case ID, not a diagnosed root cause.
7. Reuse already accepted118 transport scope and settled73 result. No new economic execution is part of this correction. C1 is attributed interpretation; this projection does not create economic acceptance or refill budget.
8. Issue a scoped verdict and consume it through the existing legitimate registry/canonical path. A notice ACK or named receiver is not a claim. Do not restart a stopped approval session. Return any same-scope finding against this exact frozen identity.

Operational rollback: under the existing observer and publication locks, first reconcile any pending transaction with the candidate code, then CAS both deployed hashes to exact projection/preimage bytes preserving mode/owner. On any partial restore failure restore the candidate pair. Keep coherent publication/history; never shrink the source to satisfy old code. For index rollback use the same delivery-checkpoint lock and existing atomic_json, restoring index-before only if its current hash is index-after. If another owner changed the index, refuse and reconcile; do not overwrite them. The retained tests execute these byte/behavior invariants in isolation.
''')
    files=[B/r['relative_path'] for r in refs]+[B/'delivery-facts.json',B/'DELIVERY.md',B/'ACCEPTANCE.md']
    save('delivery-stage-receipt.json',stage_files(files))
    print(json.dumps({'entry':str(B/'DELIVERY.md'),'natural_revision':natural['revision'],'mac_match':mac_match,'google_revision':gm['revision'],'evidence_files':len(refs)},ensure_ascii=False))

if __name__=='__main__':main()
