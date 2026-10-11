"""Fixed API28 load-identity adaptation; no authority or new task entrypoints."""
import copy
import json
from pathlib import Path

ROOT = Path("/opt/quant-fabric")
API_BASE = ROOT / "04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/api-inventory-b24b1729a4c3ad818827202929281d5c75bb2be26ea76d2d4e23f1742f969858"
MAIN = str(ROOT / "06_services/cloud-hub-api/main.py")
CLI = str(ROOT / "10_scripts/safe_task_ingestion.py")
API_SCOPE_SHA = "1a58e02bf783d9c25f6c0b3eb381c3a9ca4b528d198f5428b68904a762dcc616"
API_OWNER_SHA = "0d55e582c737abc55b127936bac7c9a711d6f88f1720bde64b0dde3bd614331c"
API_MAIN_SHA = "5c897a45dcb89cbf2a04b8f4010c251088533df3141fda3991e6ec7ee7b0f0d6"
OLD_PINS = {
    "scope": "f4e029c922dccd9ecda4c3bdf95d4ceef31d98ce07be7c77326fa9611f6b42d3",
    "owner": "0e8511608bc1e65c891c3ae4a9544dfe10223315180dd844ff286e15248aea97",
    "bootstrap": "38d1260c56f1e7b416d01d05d23b4380895f80f9445dd63d5cc93c001bec294b",
    "CLI": "da3a3e243ea74582085cdfa0052455d6a268715cb8f902d348cc0f514a60bb65",
}


def forward_common(common, base, owner_sha):
    common.need(common.PINS == OLD_PINS, "original_common_contract_changed")
    common.need(str(common.CLI) == CLI and common.ROOT == ROOT,
                "original_entry_or_root_changed")
    old = json.loads(common.pinned(common.OWNER, OLD_PINS["owner"]))
    installed = json.loads(common.pinned(API_BASE / "consumer_owner_scope.json", API_OWNER_SHA))
    scope = json.loads(common.pinned(API_BASE / "consumer_migration_scope.json", API_SCOPE_SHA))
    old_scope = json.loads(common.pinned(common.SCOPE, OLD_PINS["scope"]))
    pins = scope["replacement_source_pins"]
    common.need(len(pins) == 28 and all(pins.get(k) == v for k, v in
                old_scope["replacement_source_pins"].items()), "qualified28_retains_signed24")
    common.need(len(old_scope["replacement_source_pins"]) == 24, "signed24_shape")
    common.need(old["entrypoints"].get(CLI) == OLD_PINS["CLI"], "original_CLI_missing")
    expected = copy.deepcopy(old)
    expected["entrypoints"][MAIN] = API_MAIN_SHA
    expected["import_modules"]["main"]["sha256"] = API_MAIN_SHA
    # API28's ordinary owner has no maintenance CLI. Retain that original entry,
    # not an arbitrary new whitelist member, and change only the two main pins.
    ordinary = copy.deepcopy(expected)
    del ordinary["entrypoints"][CLI]
    common.need(ordinary == installed, "API28_owner_not_exact_original_plus_main_delta")
    owner = Path(base) / "consumer_owner_scope.json"
    common.need(json.loads(common.pinned(owner, owner_sha)) == expected,
                "maintenance_owner_only_two_main_pins_may_change")
    for path, digest in ((Path(MAIN), API_MAIN_SHA),
                         (common.BOOT, OLD_PINS["bootstrap"]),
                         (common.CLI, OLD_PINS["CLI"])):
        common.pinned(path, digest)
    common.SCOPE = API_BASE / "consumer_migration_scope.json"
    common.OWNER = owner
    common.PINS = dict(OLD_PINS, scope=API_SCOPE_SHA, owner=owner_sha)
    return common

