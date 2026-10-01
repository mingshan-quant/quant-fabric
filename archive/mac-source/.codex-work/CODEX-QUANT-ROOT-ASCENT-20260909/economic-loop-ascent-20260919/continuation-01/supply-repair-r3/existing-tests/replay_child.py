"""Fresh-process replay of fixtures created by test_publication only."""
import json
from pathlib import Path
import sys
import types

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "supply"))
import research_development_publication as publication
from research_development_supply_contract import encoded


if __name__ == "__main__":
    root = Path(sys.argv[1]).resolve(strict=True)
    root.relative_to(HERE)
    fixture = json.loads((root / "child-fixture.json").read_bytes())
    controller = types.SimpleNamespace(
        load=lambda p: json.loads(Path(p).read_bytes()),
        validate_program=lambda program, now: program,
        program_runtime=lambda program, root: ({"status": "IN_FLIGHT"}, {}))
    producer = types.SimpleNamespace(
        CONTRACT_REGISTRY_SCHEMA="fixture-registry-v1", CONTRACT_HASH_ALGORITHM="fixture-sha",
        CONTRACT_REGISTRY=root / "09_configs/metadata.json", LOCK_PATH=root / "metadata.lock",
        contract_matches=lambda row, contract: row["execution_contract"] == contract)
    def forbid_new_admission(*args):
        raise AssertionError("replay must consume the old proof, not require READY")
    result = publication.publish_transaction(root, root / "request", fixture["request"],
        fixture["package"], controller, producer, validate=forbid_new_admission)
    print(encoded(result).decode())
