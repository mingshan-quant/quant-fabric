"""External H/PC identities retain their UTF-8 canonical contract.

Synthetic in-memory inputs only. The old L0 math/ASCII contract stays unchanged.
No market IO, native engine, network, custody or deployment claim.
"""
from copy import deepcopy
import importlib.util
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.dont_write_bytecode=True
BASE=Path(__file__).resolve().parent
SOURCE=BASE.parent
sys.path[:0]=[str((SOURCE / ("core" if (SOURCE / "core").is_dir() else "producer/windows_runtime")) / 'producer'),str(SOURCE/"producer")]
import contract_v1
import supply_core as S
import historical_research_v1 as H
import pair_context_v1 as PC
import l0_vectorized_v1 as L
import l0_refinement_v1 as R
import l0_run_files_v1 as F
import l0_downstream_selector_v2 as V
import l0_pair_selector_v1 as P

class ExternalUTF8Identity(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory(prefix="qf-pair-unicode-");self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)
        (self.root/"producer").mkdir()
        # The actual installed HR source bytes are source-pinned by _history.
        source=((SOURCE / ("core" if (SOURCE / "core").is_dir() else "producer/windows_runtime")) / 'producer/history_runtime.py').read_bytes()
        (self.root/"producer/history_runtime.py").write_bytes(source)
        self.history_source_sha=S.digest(source)

    def manifest(self,identity,contexts=None):
        identity=dict(identity,strategy_module_sha256=S.file_hash(Path(H.__file__)),
            source_module_sha256=self.history_source_sha)
        version=S.digest(identity);value={"version":version,"identity":identity,"contexts":contexts or {}}
        raw=S.canonical(value)+b"\n";path=self.root/"freeze/history"/(version+".json")
        S.exclusive(path,raw)
        return value,{"historical_research":{"version":version,"manifest_sha256":S.digest(raw)}}

    def test_H_nonascii_identity_uses_its_original_supplier_digest(self):
        value,state=self.manifest({"request":{"fixture":"合成元数据"}})
        actual,digest=P._history(self.root,state,H,S)
        self.assertEqual(actual,value)
        self.assertEqual(digest,state["historical_research"]["manifest_sha256"])
        self.assertNotEqual(L._hash(value["identity"]),value["version"])
        self.assertEqual(L._raw({"数学":"unchanged"}),b'{"\\u6570\\u5b66":"unchanged"}')

    def test_PC_nonascii_root_manifest_and_identity_use_supplier_canonical(self):
        pair=H.PAIRS[1];virtual="/SYNTHETIC/中文"
        names=PC._names(pair,H);raw=S.canonical([[L.IS_START-240*L.HOUR_MS,1,2,1,2,3]])+b"\n"
        data={name:raw for name in names.values()}
        binding={"pair":pair,"timeframe":"1h","interval":H.IS_RANGE,"preheat_hours":240}
        for kind in names:
            binding[kind]={"interval_sha256":S.digest(raw),"rows":1,"complete":True,"closed":True,"fabricated":False}
        pins={name:{"bytes":len(raw),"sha256":S.digest(raw)} for name in names.values()}
        contexts={pair:{"relative":"data/SYNTHETIC/ETH","data_sha256":{n:S.digest(v) for n,v in data.items()}}}
        h,state=self.manifest({"request":{"pairs":{pair:pins}},"data":{pair:binding}},contexts)
        original=R.freeze_selector(S.digest(__import__("continuing_plan").RULE))
        policy=P.freeze_policy(original,V.freeze_policy(original))
        lineage={"parent_scope_sha256":policy["policy"]["parent_scope_sha256"],"parent_plan_id":"1"*64,
            "l0_run_id":F.LEGACY_71_RUN,"selector_version":P.VERSION,"selector_sha256":policy["policy_sha256"]}
        cfg={"datadir":"/SYNTHETIC/source","timeframe":"1h","trading_mode":"futures",
            "margin_mode":"isolated","exchange":{"pair_whitelist":[H.PAIRS[0]]},"fee":0.0005}
        rules={"ranges":{"in_sample":H.IS_RANGE,"out_of_sample_reserved":H.OLD_OOS},
            "engine":{"version_expected":"2026.9"},"costs":{"fee_declared":0.0005,"funding":"UNKNOWN"},"keep_rules":{"min_trades":20}}
        prepared=PC.prepare_context(root=virtual,pair=pair,config_raw=S.canonical(cfg)+b"\n",
            rules_raw=S.canonical(rules)+b"\n",selected_data=data,data_binding=binding,lineage=lineage,history=H,
            input_provenance={"kind":"HISTORY_SELECTED_INPUTS_V1","history_manifest_version":h["version"],
                "manifest_ref":"freeze/history/"+h["version"]+".json","manifest_sha256":state["historical_research"]["manifest_sha256"],
                "context_relative":contexts[pair]["relative"]})
        ref=prepared["job_context"]
        def resolver(root,job):
            return PC.resolve_context(root=virtual,manifest_raw=prepared["manifest_raw"],files=prepared["files"],job=job,history=H)
        resolved=resolver(None,dict(ref,stage="IS",timerange=H.IS_RANGE))
        basis={"pair":pair,"timeframe":"1h","timerange":H.IS_RANGE,"engine_version":"2026.9",
            "data_sha256":resolved["data_sha256"],"config_sha256":resolved["manifest"]["config_sha256"],
            "evaluation_sha256":S.digest(rules),"costs_sha256":S.digest(rules["costs"])}
        header={"fixture":"SYNTHETIC_CUSTODY_ONLY","inputs":{"data":{pair:pins[names["futures"]]}}}
        with patch.object(F,"legacy_header",return_value=header):
            bases,refs,wait=P._contexts(self.root,state,policy,{pair:basis},{pair:ref},history=H,supply=S,resolver=resolver)
        self.assertEqual(bases,{pair:basis});self.assertEqual(refs,{pair:ref});self.assertNotIn(pair,wait)
        self.assertEqual(S.digest(prepared["manifest_raw"]),ref["pair_context_manifest_sha256"])
        self.assertNotEqual(L._hash(L._raw(resolved["manifest"])+b"\n"),ref["pair_context_manifest_sha256"])
        self.assertNotEqual(L._hash(resolved["manifest"]["identity"]),ref["pair_context_id"])

if __name__=="__main__":unittest.main(verbosity=2)

