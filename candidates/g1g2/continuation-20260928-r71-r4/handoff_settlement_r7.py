"""One finite operational handoff through the already-used native receiver."""
import hashlib
import json
import pathlib
import socket
import subprocess
from datetime import datetime, timezone

ROOT = pathlib.Path('/opt/quant-fabric')
HUB = ROOT / '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration'
OUT = HUB / 'successor06-settlement-governance'


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def save(path, value):
    with path.open('x') as f:
        json.dump(value, f, ensure_ascii=False, indent=2)


def main():
    assert socket.gethostname() == 'cloud-hub-01'
    if OUT.exists():
        raise RuntimeError('existing_handoff_reconcile_before_any_resubmission')
    p = ROOT / '11_packages/research_supply/economic-loop-c01-governed-successor-06'
    assert sha(p/'policy.json') == '3820ed7c7fe6d87a740ba627f8f67f03707736f931d877474cca7401360e8362'
    decisions = [p/'requests'/n/'decision.json' for n in ['001','002']]
    assert all(json.loads(x.read_bytes())['status'] == 'PROPOSAL_REJECTED' for x in decisions)
    OUT.mkdir()
    refs = [p/'policy.json', p/'publication.json', *decisions,
            HUB/'governance/decision.json', HUB/'governance/receiving.json',
            HUB/'parentless-publication-r7/delta1/frozen-manifest.json']
    save(OUT/'delegation.json', {
        'schema': 'same_mission_operational_settlement_handoff_v1',
        'mission': 'CODEX-QUANT-ROOT-ASCENT-20260909',
        'utc': datetime.now(timezone.utc).isoformat(),
        'purpose': 'Hermes W5 settlement consumption and one bounded successor decision; not a total engineering re-audit',
        'authority': 'Owner current G1G2 Mission and existing native governance W5; no new paid provider or resource purchase',
        'no_automatic_research_dispatch': True, 'native_permission_changed': False,
        'source_refs': [{'path':str(x),'sha256':sha(x)} for x in refs]})
    request = OUT/'request.txt'
    request.write_text('''Hermes: operational governance handoff within the original CODEX-QUANT-ROOT-ASCENT-20260909/G1G2 Mission, NOT a new total review or Builder acceptance. Preserve your registered provider/model, native permissions and Owner trading boundary. No real trades, no new research call, no dispatch, no policy registration or old ticket changes during this bounded governance disposition. Max12 tools/240 seconds. Use deterministic scoped JSON/hash reads, not giant control graphs or full DB scans. Persist receiving and decision early; retain accurate unfinished conditions if limited.

The existing original governance decision explicitly gives you W5 settlement consumption and one deduplicated finite successor decision on exhaustion, without a generic Owner relay. Read its exact terms and this handoff's source_refs; do not treat this request as unlimited budget. Current production material R4, history R5b, pin R6 and parentless R7 have scoped real acceptance. R7 manifest271a37c42c8ab46cb4df0d2b8828fefd3254bb2ecc9ac785e7d1f1ead3103779 was signed ACCEPTED_WITH_NOTES; its original full-history read performance finding remains open, not a missing material permission. No need to reaccept unchanged engineering.

Current successor06 genuinely registered at2026-09-28T08:56:57Z, 1child/2proposals/2model calls/1economic execution/2400total Worker seconds/concurrency1/144h. Both raw proposal results now returned via local-01 Worker132 and original API. Idea01 rejected execution_contract_schema_invalid, idea02 now naturally rejected dsl_unknown_field at2026-09-28T12:25:20Z. Actual tokens8205+8768, two calls, zero economic runs. Distinguish issued/reserved counters from actual consumption; preserve all reservations/history, do not refund, refill or silently interpret the remaining economic slot as another model call.

Sources: /opt/quant-fabric/11_packages/research_supply/economic-loop-c01-governed-successor-06/{policy.json,publication.json,registration-intent.json,requests/001/request.json,requests/001/decision.json,requests/002/request.json,requests/002/decision.json}. Read raw models via source_reference paths/hash in each decision. Current supply state at14_ledgers/research_development_supply_state.json. Prior governance at '''+str(HUB/'governance')+'''. Existing collector '''+str(HUB/'handoff-r7-20260928T1233Z')+''' contains exact authenticated scoped task/evidence histories, not global dedup/performance proof. Live original files remain authoritative.

Question: independently consume these actual outcomes and determine the next informative, feasible action within current delegated, accounted resources. Current material can declare mark/funding inputs. Idea02 is not honest abstention nor economic negative evidence: strict DSL has extra fields; its lookback242>240; its narrative close-mark is implemented as close.diff, mark_lag unused. Do not edit/replay that output to pass or declare the whole mechanism disproven. Idea02 did consume idea01's feedback and schema skeleton but failed later semantics. JSON-object mode is not schema or causal validation. Source material and raw requests remain accessible; do not invent a source absence.

Read enough original request/skeleton/raw output and existing supply/worker contract to distinguish paid-model proposal quality, translation/interface failures and actual missing capabilities. Choose a justified minimum next action; methods need not remain old basis/flow templates. New allocation must have exact count/time/cost/accounting and justified next consumer within proven authority; no automatic refill or merely renaming rejected work. Original decision says another finite decision is your duty, not automatic authority to repeat forever. If no worthwhile eligible action or missing resource proof, give exact numerical scope, reopening trigger and receiver, not HEALTHY_NO_WORK just because two outputs failed.

Important implementation limit to assess: research_development_operational_allocation.py deliberately consumes only the retained successor06 decision/hash and ID. Do not claim it can register arbitrary future decisions. Need distinguish a justified next decision from actual registration/transport; identify any exact engineering adapter dependency and hand it back to original Main, not Owner. Do not bypass it by writing an active policy yourself.

Write receiving.json and decision.json under '''+str(OUT)+''', with your session identity, source hashes, actual settlement consumption, current upper-resource authority/counters, next scoped decision or precise wait, action owner/consumer and wake conditions. These are operational decisions, NOT final economic acceptance or engineering self-certification. No QQ/external messages, no secrets or protected outcomes, no02 writes. Reuse evidence and do not repeat completed tests. The native capture preserves all outputs; process exit is not a signed acceptance. Use Chinese/BJT with sourceUTC retained.
''',encoding='utf-8')
    old = HUB/'parentless-publication-r7/delta1/acceptor'
    args = json.loads((old/'invocation.json').read_bytes())['args']
    unit = 'qf-successor06-settlement-20260928'
    for i, v in enumerate(args):
        v = v.replace(str(old),str(OUT)).replace('qf-parentless-review-r7-20260928',unit)
        if v.startswith('--property=ReadWritePaths='):
            v = '--property=ReadWritePaths='+str(OUT)+' '+str(ROOT/'09_configs/hermes')
        if v.startswith('--property=RuntimeMaxSec='):v='--property=RuntimeMaxSec=300'
        args[i] = v
    for key,value in {'--run-id':'successor06-settlement-20260928','--attempt-id':'natural-terminal-handoff',
                      '--authorization-ref':'delegation-sha256:'+sha(OUT/'delegation.json'),
                      '--timeout':'270','--max-turns':'12','--run-budget':'240',
                      '--query-file':str(request)}.items():args[args.index(key)+1]=value
    save(OUT/'invocation.json',{'args':args,'request_sha256':sha(request),
          'native_permission_changed':False,'new_research_or_spend':False})
    proc=subprocess.run(args,capture_output=True,text=True,timeout=20)
    receipt={'returncode':proc.returncode,'stdout':proc.stdout,'stderr':proc.stderr,
             'meaning':'native submission only; not decision or acceptance'}
    save(OUT/'submission.json',receipt)
    print(json.dumps(receipt))


if __name__=='__main__':main()
