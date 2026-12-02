"""Exact imported-source closure used by the isolated R52 reproduction."""
from pathlib import Path
import hashlib
import sys
SOURCE_SHA = "35d7d264d68c827184eb39d2f78a59c6f2d30438"
BLOBS = {
    "producer/__init__.py":"f8cfd3159166740849e1fb7e7b274aa461dd05c8",
    "producer/pit_history.py":"4b8ea5f164831f37c0bceb83319c078892d30575",
    "tools/alpha_factory.py":"f7b5282f2d44d3e37b25173dedea701d178d9f65",
    "tools/vec_panel_screen.py":"a32b80be3fdc731d7c2b2ed55290c3ba68e67287",
    "tools/research_batch.py":"3aac949f955825f61f1e10b83651f01fe746c1c5",
    "tools/panel_from_pit.py":"60e40abc8722ba70f8e7af5dd886378cb78d714e",
}
def use_checkout(directory):
    root=Path(directory).resolve()
    checked={}
    for relative,expected in BLOBS.items():
        raw=(root/relative).read_bytes()
        actual=hashlib.sha1(b"blob "+str(len(raw)).encode()+b"\0"+raw).hexdigest()
        if actual!=expected:
            raise ValueError("FROZEN_SOURCE_MISMATCH:"+relative)
        checked[relative]=actual
    sys.path[:0]=[str(root),str(root/"tools")]
    return root,checked
