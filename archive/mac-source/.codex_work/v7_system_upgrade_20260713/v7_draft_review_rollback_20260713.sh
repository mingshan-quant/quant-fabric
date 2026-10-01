#!/usr/bin/env bash
set -euo pipefail

ROOT_POINTER=/opt/quant-fabric/00_root_seed/current_root_package.json
V6_ROOT=/opt/quant-fabric/00_root_seed/distributed_quant_self_operating_root_v6.txt
EXPECTED_V6_SHA=298b018bf485557fede29c7982f4ae4f690538b29262d6b5c212851e5658db32
V7_REVIEW=/opt/quant-fabric/04_reports/分布式量化协作组_自组织运营根包_V7.0_草案版_20260713.txt
ARCHIVE=/opt/quant-fabric/08_backups/v7_draft_review_rollback_20260713

actual_sha=$(sha256sum "$V6_ROOT" | awk '{print $1}')
test "$actual_sha" = "$EXPECTED_V6_SHA"
python3 - "$ROOT_POINTER" <<'PY'
import json, sys
d = json.load(open(sys.argv[1], encoding="utf-8"))
assert d.get("current_root_package_version") == "V6.0" or d.get("version") == "V6.0"
PY

if [[ -e "$V7_REVIEW" ]]; then
  install -d -m 0755 "$ARCHIVE"
  mv "$V7_REVIEW" "$ARCHIVE/"
fi

echo "V7 review artifact withdrawn; active V6 root was unchanged."
