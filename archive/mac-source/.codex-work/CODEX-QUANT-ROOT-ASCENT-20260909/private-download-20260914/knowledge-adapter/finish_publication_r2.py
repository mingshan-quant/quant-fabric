"""Consume distinct Hub, Google and existing Mac receipts; never start transports implicitly."""

import json
import sys

sys.dont_write_bytecode = True
from publish_knowledge_r2 import B, M, TARGET, PARENT, HERE, k, ref, save, transport, remote_loader

RECEIVER_SHA = "fc60db9e0e058c3579860b847d31be38c62d270fc100ff863e8b3a6a465a0288"
RECONCILER_SHA = "6f2b2394794e4facbd9f992d1fb476529a96bfaa01ad0240d188014592e64438"


def pull_documents():
    code = "D=" + repr(PARENT) + "\nTARGET=" + repr(TARGET) + r'''
from pathlib import Path
import hashlib,json
D=Path(D);out={}
for name in [TARGET+'/index-publication-receipt.json','knowledge/latest_handoff.md']:
 p=D/name
 assert p.resolve()==p and p.is_file() and p.stat().st_size<=65536
 raw=p.read_bytes();out[name]={'text':raw.decode('utf-8'),'sha256':hashlib.sha256(raw).hexdigest()}
print(json.dumps(out))
'''
    data = transport().run(code, 40)
    for remote, name in [(TARGET + "/index-publication-receipt.json", "hub-publication.json"),
                         ("knowledge/latest_handoff.md", "machine-summary.md")]:
        row = data[remote]
        raw = row["text"].encode("utf-8")
        k.require(k.sha(raw) == row["sha256"], "HUB_READBACK_HASH")
        p = HERE / "readbacks" / name
        p.parent.mkdir(parents=True, exist_ok=True)
        k.immutable(p, raw)
    return {"files": list(data), "Hub_writes": 0}


def mac():
    # Verify the real receiver checkpoint after publication; do not claim it ran here.
    folder = M / "knowledge"
    k.read(folder / "mac_handoff_pull.py", RECEIVER_SHA)
    k.read(folder / "offline_reconcile.py", RECONCILER_SHA)
    sys.path.insert(0, str(folder))
    import mac_handoff_pull as receiver
    import offline_reconcile as reconcile
    state = k.parse(k.read(folder / "runtime/pull-state.json"))
    last = k.parse(k.read(folder / "runtime/last-run.json"))
    summary = k.parse(k.read(folder / "runtime/return-summary.json"))
    reconcile.validate(summary)
    publication = k.parse(k.read(HERE / "readbacks/hub-publication.json"))
    result = k.verify_mac(publication, k.read(HERE / "readbacks/machine-summary.md"),
                          k.read(receiver.ENTRY), state, last, reconcile.render(summary))
    result.update(existing_receiver_path=str(folder / "mac_handoff_pull.py"),
                  existing_receiver_sha256=RECEIVER_SHA,
                  existing_receiver_invoked_by_this_adapter=False)
    save("readbacks/mac-readback.json", result)
    return result


def final():
    names = {"hub_publication": "knowledge-adapter/readbacks/hub-publication.json",
             "mac_readback": "knowledge-adapter/readbacks/mac-readback.json",
             "google_summary_receipt": "cloud-delivery/machine-readback-receipt.json",
             "google_summary_content": "knowledge-adapter/readbacks/machine-summary.md"}
    refs = {key: ref(name) for key, name in names.items()}
    # Only Main invokes final, after its real connector has returned a complete summary readback.
    receipt = transport().stage_files([B / name for name in names.values()])
    save("readbacks/final-stage-" + k.sha(k.encode(receipt)) + ".json", receipt)
    code = remote_loader() + "\nREFS=" + repr(refs) + r'''
from datetime import datetime,timezone
home=Path('/opt/quant-fabric/09_configs/hermes')
assert not any((home/n).exists() for n in ('google_token.json','google_client_secret.json')),'AUTH_PROVENANCE_CHANGED_RECONCILE_FIRST'
p=D/TARGET/'final-publication-receipt.json'
at=k.parse(k.read(p))['at'] if p.exists() else datetime.now(timezone.utc).isoformat()
result=k.finalize_receipts(D,REFS,at)
print(json.dumps({'result':result,'receipt':{'path':str(p),'sha256':hashlib.sha256(p.read_bytes()).hexdigest(),'bytes':p.stat().st_size}}))
'''
    result = transport().run(code, 60)
    save("readbacks/final-publication-result.json", result)
    return result


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["pull", "mac", "final"])
    args = parser.parse_args()
    print(json.dumps({"pull": pull_documents, "mac": mac, "final": final}[args.mode]()))
