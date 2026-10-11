"""Only absence/empty projection regression tests; private values never logged."""
import ast
import hashlib
import json
import os
from pathlib import Path
import sys
import types
import unittest

HERE=Path(__file__).resolve().parent
FROZEN=HERE.parent

def audit(event,args):
    if event.startswith(("socket.","subprocess.","sqlite3.connect")) or event in ("os.system","os.fork","os.posix_spawn"):
        raise RuntimeError("NO_EXTERNAL_EFFECT")
    if event=="import" and str(args[0]).split(".")[0] in ("requests","httpx","hermes","openai","fastapi"):
        raise RuntimeError("NO_APPLICATION_IMPORT")
    if event=="open" and isinstance(args[0],(str,bytes)):
        p=Path(os.fsdecode(args[0]))
        if str(p).startswith("/opt/quant-fabric/"):raise RuntimeError("NO_PRODUCTION_READ")
        mode,flags=args[1],args[2]
        writing=any(c in (mode or "") for c in "wax+") or bool(flags&(os.O_CREAT|os.O_TRUNC|os.O_RDWR|os.O_WRONLY))
        if writing and not p.resolve().is_relative_to(HERE):raise RuntimeError("NO_WRITE_OUTSIDE_CANDIDATE")
sys.addaudithook(audit)

def load(path):
    module=types.ModuleType("test_"+path.stem);module.__file__=str(path)
    exec(compile(path.read_bytes(),str(path),"exec"),module.__dict__)
    return module

old=load(FROZEN/"bundle/collect_preflight181.py")
new=load(HERE/"collect_preflight181.py")
actual=load(HERE/"inspect_actual.py")

class PresenceTests(unittest.TestCase):
    def test_actual7427_original_and_projection_complete_and_one_field_fixed(self):
        result=actual.inspect()
        self.assertFalse(result["transport_truncation_found"])
        self.assertEqual(result["native_source_predicates_state"],"ABSENT_NOT_NULL_NOT_EMPTY")
        self.assertTrue(result["all_other_actual_projection_fields_unchanged"])
        self.assertTrue(result["private_original_unchanged"])

    def test_original_counterexample_preserved(self):
        body={"exception_class":"ValueError","automatic_retry":False}
        self.assertNotIn("source_predicates",body)
        self.assertEqual(old.facts(body)["source_predicates"],{})
        self.assertNotIn("source_predicates",new.facts(body))

    def test_absent_empty_and_null_are_three_distinct_states(self):
        absent,empty,null=(new.facts(v) for v in ({},{"source_predicates":{}},{"source_predicates":None}))
        self.assertNotIn("source_predicates",absent)
        self.assertEqual(empty["source_predicates"],{})
        self.assertIsNone(null["source_predicates"])

    def test_known_false_zero_and_null_leafs_not_coerced(self):
        source={"all11_directory_page_interval_complete":False,"current_all11_allocated_upper_bytes":0,
                "external_pending_complete":None}
        result=new.facts({"source_predicates":source})
        self.assertEqual(result["source_predicates"],source)
        self.assertNotIn("collector_projection",result)

    def test_filtered_nonempty_is_explicitly_not_original_empty(self):
        source={"unknown_future_native_field":"SYNTHETIC_PRIVATE"}
        result=new.facts({"source_predicates":source})
        self.assertEqual(result["source_predicates"],{})
        note=result["collector_projection"]["source_predicates"]
        self.assertEqual((note["input_members"],note["projected_members"]),(1,0))
        self.assertFalse(note["complete"])
        self.assertNotIn("SYNTHETIC_PRIVATE",json.dumps(result))
        self.assertEqual(note["identity"],old.diagnostic(source))

    def test_nonobject_not_coerced_to_empty_or_null(self):
        for value in (False,0,"SYNTHETIC_PRIVATE",[],["SYNTHETIC_PRIVATE"]):
            with self.subTest(kind=type(value).__name__):
                result=new.facts({"source_predicates":value})
                self.assertNotIn("source_predicates",result)
                note=result["collector_projection"]["source_predicates"]
                self.assertEqual(note["input_kind"],"non_object")
                self.assertFalse(note["projected"])
                self.assertNotIn("SYNTHETIC_PRIVATE",json.dumps(result))

    def test_volume_missing_empty_null_preserved(self):
        for source in ({},{"volume":{}},{"volume":None}):
            result=new.facts({"all11_page_observation":source})["all11_page_observation"]
            self.assertEqual("volume" in result,"volume" in source)
            if "volume" in source:self.assertEqual(result["volume"],source["volume"])

    def test_resource_value_missing_empty_null_for_both_holders(self):
        for holder in ("physical_native_resources","current_relevant_compute"):
            for source in ({},{"value":{}},{"value":None}):
                result=new.facts({holder:source})[holder]
                self.assertEqual("value" in result,"value" in source)
                if "value" in source:self.assertEqual(result["value"],source["value"])

    def test_unknown_nulls_and_partial_not_promoted(self):
        source={"all11_page_observation":{"status":"PARTIAL","allocated_upper_bound_bytes":None},
            "current_relevant_compute":{"value":{"status":"UNKNOWN","current_owned_prepared_slots":None,
            "active_compute_processes":None,"reason":"ORIGINAL180_HAS_NO_LIVE_JOB_REGISTRY","refund":False}}}
        result=new.facts(source)
        self.assertEqual(result["all11_page_observation"]["status"],"PARTIAL")
        self.assertIsNone(result["all11_page_observation"]["allocated_upper_bound_bytes"])
        value=result["current_relevant_compute"]["value"]
        self.assertEqual(value,source["current_relevant_compute"]["value"])
        self.assertEqual(result["current_relevant_compute"]["collector_projection"]["value"]["projected_members"],len(value))

    def test_existing_supported_values_and_redaction_preserved(self):
        source={"exception_class":"ValueError","engine_started":False,"admission_issued":False,
            "source_predicates":{"external_pending_complete":False},
            "all11_page_observation":{"status":"PARTIAL","volume":{"filesystem":"NTFS","allocation_unit_bytes":4096}},
            "physical_native_resources":{"value":{"ram_total_bytes":123,"ram_available_bytes":0}},
            "error_text":"SYNTHETIC_PRIVATE"}
        self.assertEqual(new.facts(source),old.facts(source))
        self.assertNotIn("SYNTHETIC_PRIVATE",json.dumps(new.facts(source)))

    def test_future_diagnostics_not_whitelisted_in_advance(self):
        source={"future_stage":"SYNTHETIC_PRIVATE","future_code":"SYNTHETIC_PRIVATE",
                "future_child":{"stderr":"SYNTHETIC_PRIVATE"}}
        result=new.facts(source)
        self.assertEqual(set(result),{"full_details_identity"})
        self.assertEqual(result["full_details_identity"],old.diagnostic(source))

    def test_only_facts_and_new_presence_helper_AST_change(self):
        before=ast.parse(Path(old.__file__).read_bytes());after=ast.parse(Path(new.__file__).read_bytes())
        skip=lambda n:isinstance(n,ast.FunctionDef) and n.name in ("facts","present_object")
        self.assertEqual([ast.dump(n) for n in before.body if not skip(n)],
                         [ast.dump(n) for n in after.body if not skip(n)])
        b=next(n for n in before.body if isinstance(n,ast.FunctionDef) and n.name=="facts")
        a=next(n for n in after.body if isinstance(n,ast.FunctionDef) and n.name=="facts")
        literals=lambda n:sorted(ast.dump(x) for x in ast.walk(n) if isinstance(x,ast.Tuple))
        self.assertEqual(literals(b),literals(a))

    def test_frozen_manifest_and_private_file_unchanged(self):
        manifest=FROZEN/"MANIFEST.json"
        self.assertEqual(hashlib.sha256(manifest.read_bytes()).hexdigest(),"45e573784d0886897eb399c000fe411a12ef5d1ce89527831426ff0a1d625d2a")
        listed=json.loads(manifest.read_bytes())
        for item in listed["files"]:
            path=FROZEN/item["path"];raw=path.read_bytes()
            self.assertEqual(len(raw),item["bytes"])
            self.assertEqual(hashlib.sha256(raw).hexdigest(),item["sha256"])
        private=FROZEN/"actual-capture1/PRIVATE_RESULT.json"
        self.assertEqual(private.stat().st_mode&0o777,0o600)
        self.assertEqual(hashlib.sha256(private.read_bytes()).hexdigest(),actual.RAW_SHA)

if __name__=="__main__":
    print(json.dumps({"scope":"AUTHOR_PRESENCE_ONLY","python":sys.version,"executable":sys.executable,
        "machine":os.uname().machine,"platform":os.uname().sysname+" "+os.uname().release,
        "Hub":0,"Windows":0,"Provider":0,"SDK":0,"DB":0,"dispatches":0,"private_values_exported":False}))
    unittest.main(verbosity=2)
