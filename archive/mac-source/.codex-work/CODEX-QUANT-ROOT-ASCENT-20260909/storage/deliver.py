#!/usr/bin/env python3
"""Build the local storage handoff solely from captured evidence."""
import hashlib
import json
from pathlib import Path
import time

BASE=Path(__file__).resolve().parent
def load(name):return json.loads((BASE/name).read_text())
def emit(name,value):
    (BASE/name).write_text(json.dumps(value,indent=2,sort_keys=True)+'\n')
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def mib(n):return n/1024**2
def gib(n):return n/1024**3
mac=load('mac-audit.json');hub=load('hub-audit-verified.json');end=load('hub-closeout.json')
follow=load('hub-followup.json');m=load('mac-cleanup-manifest.json');h=load('hub-cleanup-manifest.json')
tests=load('hub-proposed-readonly-tests.json')
disk=end['disk'];effective=disk['used_bytes']+disk['available_bytes']
growth=disk['used_bytes']-hub['disk_start']['used_bytes']
inode_growth=hub['disk_start']['free_inodes']-disk['free_inodes']
a,b=follow['samples'];elapsed=b['at']-a['at'];short_growth=b['used']-a['used']
reserve=tests['capacity']['reserve_bytes']
metrics={'hub_closeout':disk,'hub_df_percent':100*disk['used_bytes']/effective,
         'headroom_to_85_bytes':int(.85*effective-disk['used_bytes']),
         'headroom_to_90_bytes':int(.90*effective-disk['used_bytes']),
         'recovery_reserve_candidate_bytes':reserve,'available_after_candidate_reserve_bytes':disk['available_bytes']-reserve,
         'short_sample_seconds':elapsed,'short_growth_bytes':short_growth,'short_growth_bytes_per_second':short_growth/elapsed,
         'bounded_window_growth_bytes':growth,'bounded_window_inode_growth':inode_growth,
         'pending_mission_stage_bytes':889500*1024,'growth_attribution':'dominant new mission staging, not a measured daily baseline',
         'mac_cache_candidate_bytes':m['allocated_candidate_bytes'],'hub_cache_candidate_bytes':h['allocated_candidate_bytes'],
         'total_candidate_bytes':m['allocated_candidate_bytes']+h['allocated_candidate_bytes'],
         'actually_reclaimed_bytes':0,'automatic_or_unreviewed_authorized_bytes':0,
         'future_peak_unknown':True,'daily_forecast_valid':False}
emit('metrics.json',metrics)
held=[]
def hold(host,path,size,reason,consumer,classification):
    held.append({'host':host,'path':path,'observed_allocated_bytes':size,'content_sha256':None,
                 'hash_scope':'NOT_HASHED: hold-only inventory, not pre-delete authorization',
                 'decision':'HOLD_NO_EXECUTABLE_DELETE','classification':classification,
                 'reason':reason,'consumer_evidence':consumer,'recovery':'Preserve original until owner identifies current/pending rollback and audit obligations; no replica was tested'})
hold('Hub','/opt/quant-fabric/08_backups',4033908736,'Current and historical rollback, database snapshots, economic lineage. No release authorization.','Metadata only; multiple Hermes/ledger preimages.','AUDIT_AND_RECOVERY_HISTORY')
hold('Hub','/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909',889500*1024,'Pending delivery staging; currently growing.','hub-growth-attribution.txt','CURRENT_PENDING_DELIVERY')
hold('Hub','/tmp/qf-sidecar-dq-root-20260830',1500272*1024,'Contains Hermes config/state recovery tree, not proven disposable despite tmp prefix.','No matching cwd/exe/fd or first-level control-source references at closeout; historical role, aliases and pending use unproven.','POTENTIAL_RECOVERY_COPY')
hold('Hub','/var/log/journal',1971429376,'Active journald consumer. No archive/export acceptance or audit-age release.','systemd-journald active; journalctl reports 1.8G.','SYSTEM_AUDIT_HISTORY')
hold('Hub','/root/.cache/uv',313405440,'Installation/rebuild cache and possible hardlinks; parallel upgrade context.','du standalone is allocated upper bound, not reclaimable exclusive blocks.','DEPENDENCY_CACHE_REQUIRES_PRODUCER_RELEASE')
hold('Hub','/opt/quant-fabric/06_services/hermes/hermes-agent-v0.20.6-20260828T155000Z',820600832,'Previous release is rollback; Hermes sidecar owns upgrade lifecycle.','Current alias points v0.21.0; inactive != unused.','ROLLBACK_RUNTIME')
hold('Hub','/opt/quant-fabric/06_services/freqtrade/venv-2026.7-20260801T170712Z',1556402176,'Possible fallback environment; current alias 2026.8 is not disposal proof.','No current standalone Freqtrade process, but installation and rollback consumers unproven.','ROLLBACK_ENVIRONMENT')
hold('Hub','/opt/quant-fabric/05_logs/cron/canonical_delivery_registry.log',401436672,'Actively appended audit log.','Cron references plus +207886 apparent bytes in 65.074s.','ECONOMIC_AND_DELIVERY_AUDIT')
hold('Hub','/opt/quant-fabric/05_logs/cron/research_observer.log',132861952,'Active research observer output.','Cron references; recent mtime.','ECONOMIC_RESEARCH_AUDIT')
hold('Hub','/etc/systemd/system/hermes-dashboard-cloud-hub.service',4096,'Disabled inactive unit but references shared live Hermes runtime. No runtime purge.','MainPID=0, disabled, no reverse dependencies; unit st_size=609.','DORMANT_CONTROL_WITH_SHARED_RUNTIME')
for d in mac['dashboard_groups']:
    hold('Mac',d['path'],d['allocated_bytes'],'No runtime listener/launch-job/open-file observed; interactive/static or historical consumer not disproven.','Local code references fetch_snapshot.py; no browser state queried.','UNPROVEN_DORMANT_DASHBOARD')
emit('held-candidates.json',{'items':held,'do_not_sum':'Directory classes may overlap and share hardlinks; these are NOT approved reclamation bytes.'})
summary={'status':'READY_FOR_MAIN_REVIEW_NOT_APPLIED','mission':'CODEX-QUANT-ROOT-ASCENT-20260909',
         'owned_local_directory':str(BASE),'remote_files_changed':[],'live_service_changes':[],
         'cleanup_manifest_paths':[str(BASE/'mac-cleanup-manifest.json'),str(BASE/'hub-cleanup-manifest.json')],
         'manifest_sha256':{name:sha(BASE/name) for name in ('mac-cleanup-manifest.json','hub-cleanup-manifest.json')},
         'candidate_counts':{'Mac':len(m['items']),'Hub':len(h['items'])},'metrics':metrics,
         'local_tests':30,'hub_tests':tests,
         'patch_targets':{'09_configs/hermes/scripts/maintenance_retention_v2.py':sha(BASE/'maintenance_retention_v2.live.py'),
                          '10_scripts/pre_mutation_consumer_proof.py':sha(BASE/'pre_mutation_consumer_proof.live.py'),
                          '10_scripts/capacity_guard.py':'NEW_FILE_MUST_BE_ABSENT'},
         'blocking_caveats':['HK Xray absent on verified host; do not infer disposal or rebuild without main review',
             'No cleanup approved; Mac producer active during snapshot and user-level lsof coverage incomplete',
             'Capacity guard candidate is not wired into live admission; observed growth is not a daily forecast',
             'Retired release, journal, tmp recovery tree and pending delivery remain held']}
emit('handoff.json',summary)
report=f'''# Storage Sidecar Handoff

Mission: CODEX-QUANT-ROOT-ASCENT-20260909. Status: READY FOR MAIN REVIEW, NOT APPLIED.
Owned directory: `{BASE}`. Remote staging/files changed: none. Live deletes/service
changes: none. Actually reclaimed: **0 bytes**. All target data and rollback copies remain.

## Findings Requiring Main Attention

1. **Personal HK Xray deployment discrepancy, not an unused-service finding.**
   Fresh metadata repeatedly verifies cloud-hub-01 / cn-hongkong /
   i-j6c5p1lit9c8w4oq4wlr / 47.239.19.85. x-ui is not-found; /usr/local/x-ui,
   /etc/x-ui, /var/lib/hk-access-node and its logrotate entry are absent; 443/2053
   do not listen. Therefore current accounting/dependencies cannot be recovered
   from an existing DB on this host. Historical deployment notes are not current
   truth. Do not recreate, uninstall or delete anything on that basis. Mac
   Shadowrocket PID 9756 and MacPacketTunnel PID 10319 are active, with loopback
   1082 listener. Which configured node it uses was not read; no client keys read.
2. **Existing weekly retention is failing, not proven effective.** The sole
   no-agent job e9f0a3c158d2 last ran 2026-09-06 03:25:43 +08:00 with error;
   next scheduled run is 2026-09-13 03:25 +08:00. Live last_error contains
   `required ... --mode`. The actual deployed script requires --mode; its
   argument-free failure was reproduced locally before any writes.
3. **Live consumer proof still has a directory-FD hole.** `_open_references`
   returns early after `lsof -- DIR`, which does not examine descendant files.
   The deployed retention does already use the shared proof + mutation lock +
   immediate revalidation. Do not assess it from the older local ops copy.
   The proposed shared-helper fix was tested against an actually opened DNF
   child file on Hub, in memory only: detected=true, unknowns=[].
4. **85/90 capacity policy is not unified or reserve-aware.** The live daemon
   uses disk.used/total >88%; research-supply detector uses <90%. On this ext
   filesystem, 1,935,642,624 reserved bytes make those about 92.26%/94.36% on
   the df used/(used+available) basis. disk_monitor.sh monitors Worker <20/10 GB,
   not Hub. No 85% Hub storage warning, inode gate, expansion reservation or
   persistent measured growth/peak budget was found in the bounded control scan.
5. **Storage is moving during the mission.** The verified closeout snapshot is
   {end['utc']}, not a claim about future capacity. See the peak measurements below.

## Capacity And Peaks

| Measurement | Current observed value |
|---|---:|
| Hub root total | {disk['total_bytes']:,} bytes ({gib(disk['total_bytes']):.2f} GiB) |
| Hub used / available | {disk['used_bytes']:,} / {disk['available_bytes']:,} bytes |
| Hub df usage | {metrics['hub_df_percent']:.2f}% (df rounds upward to 72%) |
| Hub available | {gib(disk['available_bytes']):.2f} GiB |
| Hub free inodes | {disk['free_inodes']:,} / {disk['inodes']:,} total |
| Headroom to 85% / 90% | {gib(metrics['headroom_to_85_bytes']):.2f} / {gib(metrics['headroom_to_90_bytes']):.2f} GiB |
| Proposed recovery reserve | {reserve:,} bytes ({gib(reserve):.2f} GiB) |
| Available after that reserve | {gib(disk['available_bytes']-reserve):.2f} GiB |
| Mac available / filesystem usage | {gib(mac['disk_end']['available_bytes']):.2f} GiB / {mac['disk_end']['df_usage_percent']:.2f}% |
| Mac project allocated footprint | {gib(mac['disk_groups'][-1]['allocated_bytes']):.2f} GiB |

The reserve candidate is max(4 GiB, 2 * largest live state DB + 2 GiB transient
peak + pending bytes, measured peak positive growth * 72 hours). The live
Hermes state DB is 1,217,982,464 bytes and is open, with an 8,520,192-byte WAL.
The 2 GiB transient allowance is a conservative proposal, not a measured future
upgrade maximum. Main must supply remaining package/extract/rollback reservations;
already allocated staging must not be counted twice as pending.

Across a 65.074-second sample, used space rose {short_growth:,} bytes and free
inodes fell by 2. Registry log grew 207,886 bytes; observed DB/result/task sizes
did not grow in that interval. Across the broader bounded window, used bytes
rose {growth:,} ({mib(growth):.2f} MiB), and inodes used rose {inode_growth:,}.
The new `/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909`
directory alone is 910,848,000 bytes ({mib(910848000):.2f} MiB), closely accounting
for the late increase. It is pending delivery staging and must be retained.
This is a measured peak/window delta, NOT a daily-rate forecast or cache leak.
The proposal abstains from expansion admission until >=6 hours and >=6 bounded
growth intervals are available. It does not stop existing lightweight monitoring.

## Quantified Reclamation Candidates

| Host / approved class for review | Files | Allocated candidate bytes | MiB |
|---|---:|---:|---:|
| Mac, untracked source-backed .pyc older than 7 days | {len(m['items'])} | {m['allocated_candidate_bytes']:,} | {mib(m['allocated_candidate_bytes']):.2f} |
| Hub, DNF metadata older than 7 days | {len(h['items'])} | {h['allocated_candidate_bytes']:,} | {mib(h['allocated_candidate_bytes']):.2f} |
| Total candidate ceiling | {len(m['items'])+len(h['items'])} | {metrics['total_candidate_bytes']:,} | {mib(metrics['total_candidate_bytes']):.2f} |
| Already authorized/executed | 0 | 0 | 0 |

`mac-cleanup-manifest.json` and `hub-cleanup-manifest.json` contain exact paths,
size/allocated bytes, device/inode/nlink/mtime/ctime, per-file SHA256, source SHA256
for Mac, consumer snapshot, audit classification, recovery method and tests.
Only single-link regular cache files are eligible. Files over 64 MiB, young
files, symlinks, tracked files and all delivery/preimage/rollback/evidence trees
are excluded. File-content hashing was {m['hash_bytes']+h['hash_bytes']:,} candidate
bytes plus the small source files, not a recursive dataset hash.

Hub had no DNF/rpm/package producer and no open candidate at collection. Mac
had another Python producer, and user lsof cannot prove all-machine absence.
Both manifests require owner quiescence and a fresh consumer scan; neither
contains approval. No process was killed to make a candidate pass.
Allocated bytes are a ceiling, not guaranteed immediate physical reclamation
on APFS with snapshots/clones. The executor records per-file evidence before
unlink and verifies absence; main must also measure filesystem delta and recovery.

## Held Inventory, Not Additional Savings

`held-candidates.json` is explicitly non-executable and must not be summed with
the cache candidates. Major held objects: backups 3.76 GiB; current mission
staging 868.65 MiB; `/tmp/qf-sidecar-dq-root-20260830` 1.46 GiB (contains Hermes
config/state); journal 1.84 GiB; previous Hermes 782.59 MiB; previous Freqtrade
venv 1.45 GiB. Hashes were deliberately not computed for hold-only trees.
No current cwd/exe/fd or first-level control-source reference to that tmp tree
was found, but its recovery/history role and pending use are not disproven.

The standalone uv cache du result is ~299 MiB. A multi-operand du after scanning
the runtime reported ~23 MiB because it deduplicates hardlinks across operands;
that difference is not cache growth and neither number is approved reclamation.
Journal vacuum to a hypothetical 1 GiB would at most free ~{mib(1971429376-1024**3):.2f}
MiB before active-file and audit constraints. No such audit release is established.
Ordinary syslog has weekly/four-generation compression; Quant cron logs have no
dedicated logrotate entry. Journald has no explicit local cap/keep-free override
in the inspected configuration, so vendor defaults remain, not unlimited proof.

## Consumer And Live Coverage

- Hub: all running/enabled service and timer listings, listeners, relevant
  systemd unit/drop-in path references, all cron.d/root-crontab summaries,
  38 Hermes jobs (34 enabled), live process exe/cwd/path arguments, environment
  key names only, and /proc file descriptors. Metadata scan: 55,593 files,
  not truncated. Whole-root du was allocation-only, no file-content traversal.
- Core API/TLS/mux/Hermes/daemon stayed active with original PIDs 3840730,
  3840731, 2959653, 3767379, 3628251 and NRestarts=0 at closeout. Public 22 and
  18080, loopback 18081/18443 remained. No end-to-end authenticated API/trading
  regression or restart recovery test was run by this storage sidecar.
- Hermes current alias resolves v0.21.0; Freqtrade aliases resolve 2026.8.
  The custom Python directory named hermes-v0205 is actually used by API,
  mux, daemon and Hermes, and is NOT an obsolete-runtime cleanup candidate.
- Disabled Hermes dashboard has MainPID=0 and no reverse systemd dependencies,
  but shares the live Hermes runtime. The 609-byte unit is retained; no associated
  runtime deletion. Mac dashboards total ~7.24 MiB, with no observed project
  server/listener/launch-job/open-file; browser/static/archive use remains unknown.
- Mac: all visible process executable names, user lsof, listener ownership,
  user/global LaunchAgents and LaunchDaemons, crontab, relevant launchctl labels.
  Project metadata covered 21,325 files without truncation. No browser or VPN
  configuration values were inspected. No unrelated host/user cache cleanup.
- Containers: podman ps --all returned no containers; no prune commands executed.
  Firewall/cloud SG, transient sockets between samples, privileged Mac process
  files, full mmap/import graph, off-host backups, and off-hours traffic remain gaps.

## Reviewable Implementation And Tests

`retention.patch` fixes the no-argument scheduler contract by making it audit-only
and removes age-only log mutation from recurring rules. It intentionally does
NOT claim that recurring cache cleanup is restored: main must explicitly approve
and wire a bounded mode later, with no duplicate scheduler. Existing bulk
`--mode execute` remains an unapproved legacy interface; use the exact manifest
executor, not those historical directory globs.

`consumer-proof.patch` prevents directory-lsof early return and fails closed on
FD-list permission errors. This is a shared helper: main must run the broader
existing integration/acceptance tests before deployment. This patch is not a
complete mmap or dynamic-import consumer proof; directory cleanup is not approved.

`capacity-guard.patch` adds `10_scripts/capacity_guard.py`: inclusive 85% warning
and 90% critical thresholds, available bytes excluding reserved blocks, inode
floor max(100000,10%), future-byte/inode admission, recovery reserve, bounded
growth sampling, unknown-history abstention. It is read-only and not yet wired
into live daemon/research admission; main owns that integration and sustained
sampling. Existing production gates were not changed.

Exact preimage SHA256 requirements:
- maintenance_retention_v2.py: `{sha(BASE/'maintenance_retention_v2.live.py')}`
- pre_mutation_consumer_proof.py: `{sha(BASE/'pre_mutation_consumer_proof.live.py')}`
- capacity_guard.py: new file, main must verify absence/conflict before installing.

Verification: 30/30 local fixture tests PASS (85/90 boundaries, reserved blocks,
low bytes/inodes, future reservations, unknown growth, invalid/expired approval,
hardlinks/symlinks, hash drift, active consumer, no-arg old failure/new read-only
success, log exclusion, permission abstention, exact patch application and an
approved synthetic cache deletion with preimage receipt). Real Hub Python syntax checks
for all four proposed modules PASS. In-memory Hub no-arg audit returned rc=0 and
actually opened descendant-file detection PASS. No proposed source was installed.

`COMMANDS.md` supplies exact executed entry points, embedded argv locations and
the future approval-bound command contract. `changed-files.json` lists every
owned file; `SHA256SUMS` binds them (except itself). `handoff.json` provides the
machine-readable main-task result and exact manifest digests. All current and
pending delivery, registry, economic history, ledgers, evidence, root, credentials,
backups and rollback environments remain untouched by this sidecar.
'''
(BASE/'REPORT.md').write_text(report)
entries=[]
for p in sorted(BASE.iterdir()):
    if p.is_file() and p.name not in ('changed-files.json','SHA256SUMS'):
        entries.append({'path':str(p),'bytes':p.stat().st_size,'sha256':sha(p)})
entries.extend({'path':str(BASE/name),'sha256':'SELF_REFERENTIAL_INDEX_EXCLUDED'} for name in ('changed-files.json','SHA256SUMS'))
emit('changed-files.json',{'scope':str(BASE),'remote_changes':[],'files':entries})
(BASE/'SHA256SUMS').write_text(''.join(sha(p)+'  '+p.name+'\n' for p in sorted(BASE.iterdir()) if p.is_file() and p.name!='SHA256SUMS'))
print(json.dumps({'files':len(entries),'owned_directory':str(BASE),'candidate_bytes':metrics['total_candidate_bytes'],'hub_df_percent':metrics['hub_df_percent'],'local_tests':30,'remote_files_changed':0},sort_keys=True))
