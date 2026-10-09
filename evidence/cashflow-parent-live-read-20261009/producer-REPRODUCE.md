# Fixed Historical Cashflow Case

Read CASE.json and SOURCE_DIFFERENCE.patch first. This is an unsigned diagnostic,
not permission to change any producer report or to remove identity fields from
acceptance. No replacement of the active cashflow module is performed.

From this directory on the authorized Mac, the existing443 SSH channel can run
the fixed script entirely on stdin without remote file creation:

```sh
ssh -p 443 -o BatchMode=yes -o StrictHostKeyChecking=yes cloud-hub-01 \
  '/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python -I -B -' \
  < inspect_cashflow.py
ssh -p 443 -o BatchMode=yes -o StrictHostKeyChecking=yes cloud-hub-01 \
  '/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python -I -B - --producer-v120' \
  < inspect_cashflow.py
```

First command: exact cashflow field differences are implementation_version and
canonical_sha256; current cashflow remains VALID. Second: actual historical ZIP,
manifest and paired source pins must match; whole_cashflow_equal and
whole_native_report_equal are true, with original1.0.1 identity/hash unchanged.

Both are bounded pure capsule readers, not backtests or program_runtime/SQL.
The script denies Python writes/network/subprocess and secret paths. This is a
Python audit guard, not an OS sandbox claim. Source drift stops the probe rather
than silently selecting another implementation. No source body is exported.

The source patch changes general export analytics validation, not the monetary
validator. This one historical case cannot authorize global1.0.2 downgrade or
version/hash-stripped equality. Original cost owner must qualify any narrowly
version-bound custody replay route before production use.
