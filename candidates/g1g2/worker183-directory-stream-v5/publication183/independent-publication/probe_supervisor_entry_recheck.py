"""Recheck only supervisor entry mapping. Preserve original failed fixture/result."""
from pathlib import Path
import hashlib
HERE=Path(__file__).resolve().parent
path=HERE/"probe_supervisor183.py"
raw=path.read_bytes()
source=raw.decode()
old='        self.assertEqual(cmd["publication"][:-1],argv[:-1])'
new='''        self.assertEqual(cmd["publication"][:-1],
            [str(r.PYTHON),"-I","-S","-B",str(r.HUB/"orchestration/run_publication183.py"),"--review-sha256"])
        with patch.object(r,"PUBLICATION_BASE",r.HUB):
            self.assertEqual(r.command("a"*64),
                [str(r.PYTHON),"-I","-S","-B",str(r.HUB/"publish_worker183.py"),"--review-sha256","a"*64])'''
assert source.count(old)==1
source=source.replace(old,new,1)
source=source.replace('("test01_exact_old_functions_and_fixed_entry","test02_real_receipt_interface_forward_extension","test05_non_alias_stable_and_existing15_unchanged")',
    '("test01_exact_old_functions_and_fixed_entry",)',1)
source=source.replace('HERE/"SUPERVISOR_CHECKS.json"','HERE/"SUPERVISOR_ENTRY_RECHECK.json"',1)
scope={"__name__":"__main__","__file__":str(path)}
print("FIXTURE_ONLY_RECHECK_ORIGINAL_SCRIPT_SHA256="+hashlib.sha256(raw).hexdigest())
exec(compile(source,str(path)+"::entry-fixture-correction","exec"),scope)

