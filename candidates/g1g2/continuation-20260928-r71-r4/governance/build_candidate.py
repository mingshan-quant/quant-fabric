"""Reproducible local-only assembly; output is restricted to this directory."""
import difflib
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
B = HERE.parents[1]
PINS = {
    "governance": "6a8b3fdaf63cf6a2ff5523ae0593756b4a07739264453b0fe35af34ab43b26e6",
    "supply_baseline": "df1b1f6c2377e20f5d0859328427db5f79dc819333fa54d1c3da4287fc5e4363",
    "supply_material_candidate": "522b9a085185a9254457e2ddd7a63c32eb5734967217e44fc3198fc955bfb5d2",
    "decision": "3c17eb98e2ab8bdab32221a29096816092b7f9a0fa70ebc89dbbe29df68f7132",
    "receiving": "46f1a514a238e7671e4f743c926008d4471cb2a01fb18362200d4f6be312a1ea",
}


def read(path, pin):
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != pin:
        raise ValueError("source_pin_mismatch:" + str(path))
    return raw.decode()


def once(source, old, new):
    if source.count(old) != 1:
        raise ValueError("nonunique_integration_anchor:" + old[:80])
    return source.replace(old, new, 1)


def supply_patch(source):
    source = once(source, "    checked(root,policy['template'])\n    return policy,registry\n",
        "    checked(root,policy['template'])\n"
        "    from research_development_governance import verify_operational_policy\n"
        "    verify_operational_policy(root, policy, registry)\n"
        "    return policy,registry\n")
    return once(source,
        "    if not policy or params.get('supply_policy_sha256')!=digest(policy):raise ValueError('supply_admission_policy')\n",
        "    if not policy or params.get('supply_policy_sha256')!=digest(policy):raise ValueError('supply_admission_policy')\n"
        "    if not for_admission:\n"
        "        from research_development_governance import verify_operational_policy\n"
        "        verify_operational_policy(root, policy, registry, for_admission=False)\n")


def emit(name, old, new, directory):
    target = HERE / directory / "10_scripts" / name
    target.parent.mkdir(parents=True, exist_ok=True)
    compile(new, name, "exec")
    target.write_text(new)
    diff = "".join(difflib.unified_diff(old.splitlines(True), new.splitlines(True),
                                      fromfile="a/10_scripts/" + name, tofile="b/10_scripts/" + name))
    (HERE / (directory + "-" + name + ".diff")).write_text(diff)
    return {"path": str(target.relative_to(HERE)), "sha256": hashlib.sha256(new.encode()).hexdigest()}


def main():
    source = B / "continuation-20260927-r71"
    gov_path = source / "hub-governance/10_scripts/research_development_governance.py"
    gov = read(gov_path, PINS["governance"])
    for name in ("decision", "receiving"):
        read(source / "hub-readback/governance" / (name + ".json"), PINS[name])
    new = once(gov, "    p = native['parent_limits']; child = native['per_child_caps']\n",
        "    require(native.get('schema_version') != 'qf_operational_governance_decision_v1'\n"
        "            or 'parent_limits' in native,\n"
        "            'operational_successor_requires_standalone_registration')\n"
        "    p = native['parent_limits']; child = native['per_child_caps']\n")
    new += '''

def verify_operational_policy(root, policy, registry, *, for_admission=True):
    from research_development_operational_allocation import verify_operational_policy as verify
    return verify(root, policy, registry, for_admission=for_admission)


def register_successor06(root, bindings, *, now=None):
    from research_development_operational_allocation import register_successor06 as register
    return register(root, bindings, now=now)
'''
    outputs = [emit("research_development_governance.py", gov, new, "candidate")]
    for key, directory, path in (
        ("supply_baseline", "baseline-hooks", B / "fresh-source/10_scripts/research_development_supply.py"),
        ("supply_material_candidate", "candidate", B / "research/candidate/research_development_supply.py"),
    ):
        old = read(path, PINS[key])
        outputs.append(emit("research_development_supply.py", old, supply_patch(old), directory))
    helper = HERE / "research_development_operational_allocation.py"
    raw = helper.read_bytes()
    (HERE / "candidate/10_scripts" / helper.name).write_bytes(raw)
    outputs.append({"path": "candidate/10_scripts/" + helper.name, "sha256": hashlib.sha256(raw).hexdigest()})
    manifest = {"status": "LOCAL_CANDIDATE_NOT_DEPLOYED_NOT_REGISTERED", "input_sha256": PINS,
                "outputs": outputs, "registration_entry": "research_development_governance.register_successor06",
                "production_operations": 0, "model_calls": 0, "external_messages": 0}
    (HERE / "candidate-manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    print(json.dumps(manifest, indent=2))


if __name__ == "__main__":
    main()
