# Worker165: Exact Timezone Dependency Repair

Candidate only, not published/installed, not a new task. Failed task
qf-worker164-D-readonly-20261009-001 stays failed and MUST NOT be redispatched.
Main owns any later original publication and distinct authorized diagnostic.
No DSH, Cloud source, global Python installation, TZPATH, PATH, TEMP, credentials,
scope/policy/baseline or storage-budget algorithm was changed.

## Actual Cause And Evidence Boundary

Original capture worker164-d-once/NATIVE_COLLECT_47673a0e.json is32659B,
SHA25647673a0e9f07295f46a430143a186b97e8d1b925df3ceb70a36a48c0077c2047.
Its pending6814 -> claim/running6816 (20f30df2200a41e5b0714ce55ff2bf5c) ->
failed6817 has summary D_readonly_bootstrap_held and ZoneInfoNotFoundError.
No D sampling evidence was produced. The generic retry/escalation result text
is not retry authorization.

Exact164 code path: local_worker_client.py2995 calls the readonly bootstrap;
bootstrap.run passes custody/package material checks, then line291 imports
qf_d_storage.consumer and sampler; consumer imports storage_v2, whose line19
constructs ZoneInfo("Asia/Shanghai") during module import. This is before D
TEMP checks and native sampling. The fixed164 package has no tzdata dependency.
Its omission is reproduced with the exact old consumer/storage modules under
Python -I -S and reset_tzpath([]), yielding the same ZoneInfoNotFoundError.

The capture does not contain a Windows sys.path/TZPATH/package inventory or a
traceback. The supported claim is unavailable usable Shanghai timezone data on
this path, not proof that all Python packages or the entire Windows environment
are broken, nor identification of a particular site-package deletion actor.

[Python's ZoneInfo contract](https://docs.python.org/3/library/zoneinfo.html#data-sources)
explicitly requires system IANA data or the first-party tzdata package and notes
the Windows data-source issue. We do not replace Shanghai with UTC/fixed+08:00.

## Minimal Package Delta

Exact164 ZIP d32a4487... and raw manifest c1eb16d9... are the immutable base.
The165 candidate has88 members,81 byte-unchanged. Four old members change:

- local_worker_client.py: VERSION164 ->165 only.
- storage_v2.py: only import and SHANGHAI initialization use load_shanghai().
- consumer.py: update the mandatory V2 source hash, without removing the check.
- qf_d_readonly_bootstrap.py: add the new loader/wheel to the existing hash-bound
  read closure. Existing member/read bounds stay256 and2MiB; actual closure is
  1,146,214B, so no limit weakening is needed.

Three additions: qf_d_storage/shanghai_zone.py, complete unmodified
tzdata-2026.4-py2.py3-none-any.whl, and THIRD_PARTY_TZDATA.txt. The wheel is only
read as a ZIP data container. It is not installed, imported or executed. This
avoids unpacking632 wheel records into the <=256-member Worker release contract.
Normal ZoneInfo remains preferred. Only ZoneInfoNotFoundError selects the local
fixed wheel, whose whole SHA/size and one Shanghai member SHA/size are verified
before ZoneInfo.from_file(..., key="Asia/Shanghai"). Missing/corrupt/link data
fails closed, not UTC fallback. No cache/global search-path mutation occurs.

This uses an immutable official dependency, not handwritten transition rules.
ZoneInfo.from_file objects are not pickleable; this consumer uses one module
constant and JSON timestamp outputs, never pickle, and no pickle support is
claimed. All storage decision/business_window function ASTs remain unchanged.

## Dependency Provenance

The existing bundled local Python distribution already has tzdata2026.4/IANA2026d.
Its393B Shanghai data exactly matches the official wheel. We fetched one fixed
[PyPI2026.4 metadata](https://pypi.org/pypi/tzdata/2026.4/json) and the listed
[official wheel](https://files.pythonhosted.org/packages/f9/bc/8737e8d54cf51106118039b83f485a4783112fab49ea9d044b234978a46e/tzdata-2026.4-py2.py3-none-any.whl).
Wheel347494B SHA256:
c2169a8b0a7a5e9674da5a135ccdfb2b3e671b333ed9fed17b41f73c34476e81.
All632 hashed RECORD members verify. License is Apache-2.0; the original LICENSE
and full LICENSE_APACHE are retained inside the unmodified wheel and separately
in sources/. DEPENDENCY_SOURCE.json pins URLs, sizes, hashes and license members.
Publisher signature verification is not claimed. No pip/npm command ran.

## Verification And Rebuild

10 targeted tests pass. Fresh child interpreters use -I -S -B, no site-packages,
empty TZPATH, no installed tzdata, and deny sockets. Exact164 import fails;
candidate consumer AND sampler imports succeed without calling native samplers.
Shanghai1988 summer remains+09:00, winter/current+08:00;06:00 boundary and the
original first-full-window adoption remain correct. Missing wheel, corrupt bytes,
symlink, hardlink and V2 hash drift are refused; ordinary ZoneInfo is preserved.
No old Worker/R1/R2/R6 full suite or Windows process was run.

Offline rebuild: run build_candidate.py with Python -I -B, using the retained
fixed164 parents plus sources/wheel and local candidate source. It is
deterministic/create-only and does not fetch or publish. test_candidate.py only
extracts qf_d_storage into disposable local test-work directories. The separate
fetch_dependency.py is the public acquisition recipe, NOT part of rebuilding
or runtime. Its initial optional-certifi import failure is preserved; the
correction uses verified system TLS, never disables certificate validation.

prepared/ contains the165 ZIP and native-format release manifest. Full package,
manifest, source and manifest-identity hashes are in BUILD_RESULT.json.
DIAGNOSTIC_PINS.NOT_ISSUED.json is new-version material only: it has no task ID,
claim, lease or dispatch command and does not reauthorize001. Version165 is a
candidate proposal, not a reservation of the current publication slot.

Faraday: review only the dependency fallback, unchanged budget functions,
consumer/read-closure hash adoption, missing-TZPATH counterexample, path/hash
negative cases and original package closure. Main must still use the original
reviewed publisher/CAS and actual runtime binding when authorized. Native D
sampler/resource observations remain NOT_RUN; no new baseline, heavy-write
qualification, business acceptance or model authority is claimed here.
