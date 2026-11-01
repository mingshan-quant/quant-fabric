"""Tiny synthetic Git fixture, real fixed-map ZIP and clean installed imports."""
from pathlib import Path
import hashlib, importlib.util, io, json, subprocess, sys, tempfile, unittest, zipfile
import ast
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('cost_delivery_builder',ROOT/'tools/build_engineering_delivery.py')
B=importlib.util.module_from_spec(spec);spec.loader.exec_module(B)
FIXED_PRE_FEEDBACK_RUNTIME='9d8ed168eb14cf80029820411eec27345578bf71'

def git(repo,*args):
    return subprocess.check_output(['git','--no-replace-objects',*args],cwd=repo,stderr=subprocess.PIPE)

def source_bytes(path):
    # This is the last actually installed pre-feedback runtime, not a current
    # Core acceptance test. Never enlarge the legacy 50KB component contract
    # merely because the separate manifest-based Core gained feedback code.
    prefix='producer/windows_runtime/'
    actual='core/'+path.removeprefix(prefix) if path.startswith(prefix) else path
    return git(ROOT,'show',FIXED_PRE_FEEDBACK_RUNTIME+':'+actual)

def installed_fixture(parent):
    """Only tests replace the base with their own real tiny-Git commit."""
    parent.mkdir();repo=parent/'git';repo.mkdir();git(repo,'init','-q')
    deps={k:v for k,v in B._RUNTIME_SHARED_DEPS.items() if k in {
        'producer/feedback_state.py','producer/contract_v1.py','producer/consume_feedback.py',
        'producer/refresh_hub_status.py','producer/pack_new.py','producer/result_delivery.py'}}
    deps.update({'producer/supply_core.py':B.STATE_RUNTIME_FILES['producer/supply_core.py'],
                 **{k:v for k,v in B.COST_RUNTIME_FILES.items()if k!='producer/loop.py'}})
    paths=set(deps.values())|{B.COST_QUOTE_RUNTIME_FILES['producer/loop.py']}
    # CI needs no network or historical Git objects. These are explicitly
    # synthetic predecessor/companion commits, NOT observed D installation.
    old={p:source_bytes(p) for p in paths}
    old[B.COST_QUOTE_RUNTIME_FILES['producer/loop.py']]=(
        b'# synthetic predecessor for CAS only\n'+old[B.COST_QUOTE_RUNTIME_FILES['producer/loop.py']])
    def put(name,raw):
        p=repo/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(raw)
    def commit(message):
        git(repo,'add','--all');git(repo,'-c','user.name=Synthetic','-c','user.email=synthetic@example.invalid',
            '-c','commit.gpgsign=false','commit','-q','-m',message)
        return git(repo,'rev-parse','HEAD').decode().strip()
    for name,raw in old.items():put(name,raw)
    base=commit('synthetic deployed companion baseline')
    for path in B.COST_QUOTE_RUNTIME_FILES.values():put(path,source_bytes(path))
    head=commit('synthetic optional quote component')
    with patch.object(B,'COST_QUOTE_RUNTIME_BASE',base):
        blob=B.cost_quote_runtime_component(repo,head)
        assert blob==B.cost_quote_runtime_component(repo,head)
    target=parent/'D';target.mkdir()
    with zipfile.ZipFile(io.BytesIO(blob))as archive:
        assert set(archive.namelist())==set(B.COST_QUOTE_RUNTIME_FILES)|{'COMPONENT_MANIFEST.json'}
        archive.extractall(target)
    manifest=json.loads((target/'COMPONENT_MANIFEST.json').read_bytes())
    for name,row in manifest['files'].items():
        raw=(target/name).read_bytes();assert len(raw)==row['bytes']and hashlib.sha256(raw).hexdigest()==row['sha256']
    for name,row in manifest['unchanged_dependencies'].items():
        raw=old[row['git_relative_path']];p=target/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(raw)
        assert len(raw)==row['bytes']and hashlib.sha256(raw).hexdigest()==row['sha256']
    return target,manifest,blob,repo,head,base

class Delivery(unittest.TestCase):
    def test_current_large_feedback_is_refused_by_legacy_component(self):
        raw=(ROOT/'core/producer/consume_feedback.py').read_bytes()
        self.assertGreater(len(raw),50000)
        with tempfile.TemporaryDirectory()as tmp:
            _,_,_,repo,_,base=installed_fixture(Path(tmp)/'case')
            git(repo,'checkout','-q','--detach',base)
            path=repo/B._RUNTIME_SHARED_DEPS['producer/consume_feedback.py']
            path.write_bytes(raw)
            git(repo,'add','--all')
            git(repo,'-c','user.name=Synthetic','-c','user.email=synthetic@example.invalid',
                '-c','commit.gpgsign=false','commit','-q','-m','synthetic incompatible companion')
            incompatible_base=git(repo,'rev-parse','HEAD').decode().strip()
            for name in B.COST_QUOTE_RUNTIME_FILES.values():
                p=repo/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(source_bytes(name))
            git(repo,'add','--all')
            git(repo,'-c','user.name=Synthetic','-c','user.email=synthetic@example.invalid',
                '-c','commit.gpgsign=false','commit','-q','-m','synthetic quote with incompatible dependency')
            head=git(repo,'rev-parse','HEAD').decode().strip()
            with patch.object(B,'COST_QUOTE_RUNTIME_BASE',incompatible_base):
                with self.assertRaisesRegex(ValueError,'runtime_component_source_bound'):
                    B.cost_quote_runtime_component(repo,head)
    def test_same_authenticated_entry_fixed_name_not_arbitrary_file(self):
        tree=ast.parse((ROOT/'executor/read_projection_v1.py').read_text())
        assignment=next(n for n in tree.body if isinstance(n,ast.Assign)
            and any(isinstance(t,ast.Name)and t.id=='ARTIFACT_NAMES' for t in n.targets))
        names=ast.literal_eval(assignment.value.args[0])
        self.assertIn(B.COST_QUOTE_RUNTIME_ARTIFACT,names)
        api=(ROOT/'executor/api_v1.py').read_text()
        self.assertIn('artifacts["cost_quote_runtime_v2.zip"] = release / "cost_quote_runtime_v2.zip"',api)
        self.assertNotIn('any-file.zip',names)
    def test_fixed_mapping_exact_bytes_and_clean_import(self):
        with tempfile.TemporaryDirectory()as tmp:
            target,manifest,blob,repo,head,base=installed_fixture(Path(tmp)/'case')
            self.assertLessEqual(len(blob),50000)
            self.assertEqual(manifest['dependency_source_commit'],base)
            self.assertEqual(manifest['source_commit'],head)
            self.assertEqual(manifest['files']['producer/loop.py']['old_sha256'],
                hashlib.sha256(git(repo,'show',base+':'+B.COST_QUOTE_RUNTIME_FILES['producer/loop.py'])).hexdigest())
            code='import sys,json;sys.path.insert(0,sys.argv[1]);import consume_cost_quote_v2,cost_quote_units_v2,cost_quote_window_v2,loop;print(json.dumps(dict(units_path=cost_quote_units_v2.__file__,writes=False)))'
            out=subprocess.check_output([sys.executable,'-I','-B','-c',code,str(target/'producer')],stderr=subprocess.PIPE)
            self.assertEqual(json.loads(out)['units_path'],str(target/'producer/cost_quote_units_v2.py'))
            with self.assertRaises(ValueError):B.cost_quote_runtime_component(repo,'main')

if __name__=='__main__':unittest.main(verbosity=2)
