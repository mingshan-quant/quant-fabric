# Actual Worker193 Source Delta

This is the exact four-member source delta from the adopted Worker192 package,
not a new installer, a version-only whitelist or an alternative task bus.
The remaining 293 members are unchanged; the final inventory has 297 members.

`ADOPTED_MANIFEST.json` fixes the actual package, source and member identities.
`SOURCE_INDEX.json` binds the four included source files. The original manifest,
release, delta and preservation records remain distinct. ZIPs, installed
environments, credentials, live state and private failure paths stay off Git.

From a controlled stable input directory, run:

```sh
python3 -B rebuild_sources.py --base-zip /protected/actual-worker192.zip --output /physical/new-worker193-source
```

The base ZIP must match the fixed Worker192 SHA256 in the script. The script
checks all old and final member bytes and writes only a new source directory;
it does not install, execute or recreate the original ZIP serialization. Keep
input ancestors and the output parent controlled and stable during validation;
this source rebuild is not an OS object-custody or adversarial sandbox proof.

Actual publication used the existing two-lock CAS. The original automatic
task171 linked register7954, claim7955, result/pending7957 and completed7959.
The observed new193 process started at 2026-10-14T23:39:22.684248+00:00, generation
`0c53a2e5330e4c018a336333e0361ae5`. The independent limited actual-adoption
review is `4b95065e836a45be1c961ae621a83a16cd706f4e6c6e4474aeaa5f9a366d4bd5`.

These facts accept package adoption only. Old7953 Host effects remain separately
unproven until its fixed read-only diagnostic is consumed. Host transition,
D/IO/resource qualification, engine2026.9 formal use, new grants, research
results and profit are not conferred by this source reconstruction or adoption.
