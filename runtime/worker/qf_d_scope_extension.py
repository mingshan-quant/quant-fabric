"""One fixed additive scope through the original D readonly package binding.

No sampler, ledger, directory creation, grant, scope reset or writer-fence
producer. Original source bodies remain immutable. Main authenticates/adopts
the extension through the same reviewed release and actual claimed task.
"""
import hashlib
import json
from pathlib import PureWindowsPath

MODULE = "qf_d_scope_extension.py"
MEMBER = "D-scope-r10/scope-extension.json"
OWNER_MEMBER = "D-scope-r10/OWNER_SOURCE.raw.md"
SOP_MEMBER = "D-scope-r10/SOP-2.19.raw.md"
OWNER_SHA = "a9ec162f2b8205b54d3f4d11df7c5b34dc5fd6aa99559ac1d1b6f2434f30e743"
SOP_SHA = "dddd8c78958e8fc13a6aaaac093fb6818c855b40dc91cabce44d9c0c3c0506b9"
POLICY_MEMBER = "d_drive_storage_policy.readonly.json"
POLICY_SHA = "ac12b02b1ab76811a2dd16fb7733d36a121ffd435232401c07dbe788bf07844c"
DESCRIPTOR_MEMBER = "D_readonly_binding.local-01.json"
DESCRIPTOR_SHA = "211d5e7ecabc45298dbde0d01e2e9945d7ca64e09086177758adc1fb17715589"
ROOT_KEYS = ("strategies","data","backtest_results","evidence","temp","cache","freqai","hyperopt")
APPEND_ROOTS = [
    r"D:\quant-fabric\freqtrade-runtime",
    r"D:\quant-fabric\freqtrade-candidates",
    r"D:\quant-fabric\_handoff",
]
PROJECT = "CODEX-QUANT-ROOT-ASCENT-20260909"


def need(ok, code):
    if not ok:
        raise ValueError(code)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def document(raw):
    def unique(pairs):
        obj = {}
        for key,value in pairs:
            need(key not in obj,"D_extension_duplicate_key")
            obj[key]=value
        return obj
    def invalid(value):
        raise ValueError("D_extension_nonfinite")
    return json.loads(raw,object_pairs_hook=unique,parse_constant=invalid)


def expected_extension(base_scope_sha256):
    return {"schema":"original_Worker_D_scope_extension_v1","project_id":PROJECT,
        "base_policy_reference":{"member":POLICY_MEMBER,"sha256":POLICY_SHA},
        "base_descriptor_reference":{"member":DESCRIPTOR_MEMBER,"sha256":DESCRIPTOR_SHA},
        "base_scope_sha256":base_scope_sha256,
        "owner_source_reference":{"member":OWNER_MEMBER,"sha256":OWNER_SHA},
        "sop_reference":{"member":SOP_MEMBER,"sha256":SOP_SHA},
        "append_persistent_roots":APPEND_ROOTS,
        "daily_net_growth_cap_bytes":2000000000,"business_timezone":"Asia/Shanghai",
        "business_day_boundary":"06:00","adoption_semantics":"FORWARD_ONLY_ORIGINAL_OWNER",
        "old_bodies_and_eight_roots_unchanged":True,
        "new_ledger":False,"budget_reset":False,"absence_is_zero":False,
        "all_writer_fence_supplied":False}


def resolve(raw, policy_raw, descriptor_raw, owner_raw, sop_raw, *, scope_identity):
    need(sha(policy_raw)==POLICY_SHA and sha(descriptor_raw)==DESCRIPTOR_SHA,
         "D_extension_base_changed")
    need(sha(owner_raw)==OWNER_SHA and sha(sop_raw)==SOP_SHA,"D_extension_source_changed")
    policy,descriptor,extension=map(document,(policy_raw,descriptor_raw,raw))
    roots=policy["rules"]["L01_roots"]
    base={"project_id":descriptor["project_id"],
          "persistent_roots":[roots[key] for key in ROOT_KEYS],
          "source":"original_D_policy:"+POLICY_SHA}
    old_hash=scope_identity(base)
    need(old_hash==descriptor["scope_sha256"],"D_extension_old_scope_mismatch")
    expected=expected_extension(old_hash)
    # Canonical bytes distinguish false/0 and true/1, not Python dict equality.
    encode=lambda v:json.dumps(v,sort_keys=True,separators=(",",":"),allow_nan=False).encode()
    need(encode(extension)==encode(expected),"D_extension_fixed_union_required")
    union={**base,"persistent_roots":[*base["persistent_roots"],*APPEND_ROOTS],
           "source":base["source"]+"+forward_extension:"+sha(raw)}
    normalized=[PureWindowsPath(v) for v in union["persistent_roots"]]
    need(len(normalized)==11 and len(set(normalized))==11 and all(
        p.drive.upper()=="D:" and p.is_absolute() and ".." not in p.parts for p in normalized),
        "D_extension_path_shape")
    need(not any(a in b.parents or b in a.parents for i,a in enumerate(normalized)
                 for b in normalized[i+1:]),"D_extension_overlap")
    new_hash=scope_identity(union)
    return {"schema":"original_D_forward_scope_proposal_v1",
        "base_scope":base,"base_scope_sha256":old_hash,"scope":union,"scope_sha256":new_hash,
        "extension_sha256":sha(raw),"owner_source_sha256":OWNER_SHA,"sop_sha256":SOP_SHA,
        "old_policy_sha256":POLICY_SHA,"original_eight_roots_preserved":True,
        "native_existence_proven":False,"full_project_writer_coverage_proven":False,
        "budget_admission":False,"checkpoint_mutated":False,
        "history_rule":"Existing checkpoint/pending/charges retain custody; do not initialize a replacement.",
        "measurement_rule":"All 11 roots or PARTIAL; missing roots are not zero.",
        "admission_rule":"Original consumer requires fresh full union + actual fence + complete pending + bounds."}


def load(root, members, ref, verified, *, read, deadline, scope_identity):
    need(type(ref) is dict and set(ref)=={"member","sha256"} and ref["member"]==MEMBER,
         "D_extension_fixed_member")
    outputs={}
    remaining=192*1024
    for name in (MODULE,MEMBER,OWNER_MEMBER,SOP_MEMBER):
        row=members.get(name,{})
        size=row.get("size_bytes")
        need(type(size) is int and 0<size<=remaining,"D_extension_member_bound")
        remaining-=size
        raw=read(root/name,size,deadline)
        need(len(raw)==size and sha(raw)==row.get("sha256"),"D_extension_member_changed")
        outputs[name]=raw
    need(ref["sha256"]==sha(outputs[MEMBER]),"D_extension_claim_pin")
    return resolve(outputs[MEMBER],verified[POLICY_MEMBER],verified[DESCRIPTOR_MEMBER],
                   outputs[OWNER_MEMBER],outputs[SOP_MEMBER],scope_identity=scope_identity)
