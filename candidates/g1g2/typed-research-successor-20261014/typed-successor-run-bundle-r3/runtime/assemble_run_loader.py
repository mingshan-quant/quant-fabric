"""Mechanical forward loader; original v1 role limits remain exact."""
import ast,hashlib,json
from pathlib import Path
HERE=Path(__file__).resolve().parent.parent

def main():
 original=HERE/'upstream/research_run_profile.py';raw=original.read_bytes()
 assert hashlib.sha256(raw).hexdigest()=='3b9711c5483493811f3682f60e4b385456188aaf21ba1749461d3bd2eacf0391'
 s=raw.decode().replace('def contract(value, primary):','def _core_contract(value, primary):',1)
 s=s.replace('def check_project_cache(root, directory, pins, owners=None):','def check_project_cache(root, directory, pins, owners=None, locations=None):',1)
 s=s.replace("    owners = owners or {}\n    for name, module", "    owners = owners or {}\n    locations = locations or {}\n    directories = {directory} | {Path(file).parents[len(name.split('/'))-1] for name,file in locations.items()}\n    for name, module",1)
 s=s.replace("            if not (path.is_relative_to(directory) or path.is_relative_to(root / '10_scripts')):","            if not (any(path.is_relative_to(d) for d in directories) or path.is_relative_to(root / '10_scripts')):",1)
 s=s.replace("            file = directory / (matched or (name + '.py'))", "            file = locations.get(matched, directory / (matched or (name + '.py')))",1)
 s=s.replace("    pins = contract(value, primary)\n    directory = root / value['source_directory']", "    pins = contract(value, primary)\n    directory = root / value['source_directory']\n    locations, assets = bundle_locations(root, value, pins)",1)
 s=s.replace('        check_project_cache(root, directory, pins)','        check_project_cache(root, directory, pins, locations=locations)',1)
 s=s.replace("        file = directory / name\n        raw = read_source(file, pin)", "        file = locations.get(name, directory / name)\n        raw = read_source(file, pin)",1)
 s=s.replace("    return directory, pins\n\n\nclass RunLoader", "    for file,pin in assets:\n        total += len(read_source(file, pin))\n        need(total <= MAX_TOTAL, 'aggregate_source_bound')\n    return directory, pins\n\n\nclass RunLoader",1)
 s=s.replace('def __init__(self, root, directory, pins, owners=None):','def __init__(self, root, directory, pins, owners=None, locations=None):',1)
 s=s.replace("        self.owners = dict(owners or {})", "        self.owners = dict(owners or {})\n        self.locations = dict(locations or {})",1)
 s=s.replace("(self.root, self.directory, self.pins, self.owners)", "(self.root, self.directory, self.pins, self.owners, self.locations)")
 s=s.replace("            file = self.directory / name", "            file = self.locations.get(name, self.directory / name)",1)
 s=s.replace("            need(not origin.is_relative_to(self.directory) and\n                 not origin.is_relative_to(self.root / '10_scripts'),", "            directories = {self.directory} | {Path(file).parents[len(n.split('/'))-1] for n,file in self.locations.items()}\n            need(not any(origin.is_relative_to(d) for d in directories) and\n                 not origin.is_relative_to(self.root / '10_scripts'),",1)
 s=s.replace('    check_project_cache(root, directory, pins, owners)\n    need(all', '    locations, assets = bundle_locations(root, value, pins)\n    check_project_cache(root, directory, pins, owners, locations)\n    need(all',1)
 s=s.replace('    finder = RunFinder(Path(root), directory, pins, owners)','    finder = RunFinder(Path(root), directory, pins, owners, locations)',1)
 helpers=(HERE/'runtime/bundle_loader_helpers.source.py').read_text()
 s+='\n\n'+helpers
 (HERE/'runtime/research_run_profile.py').write_text(s)
 before=ast.parse(raw);after=ast.parse(s);b={n.name:n for n in before.body if isinstance(n,ast.FunctionDef)};a={n.name:n for n in after.body if isinstance(n,ast.FunctionDef)}
 exact=[name for name,n in b.items() if name in a and ast.dump(n,include_attributes=False)==ast.dump(a[name],include_attributes=False)]
 core=a['_core_contract'];core.name='contract';assert ast.dump(core,include_attributes=False)==ast.dump(b['contract'],include_attributes=False)
 print(json.dumps(dict(original_v1_contract_AST_exact=True,unchanged_functions=exact,new_loader_sha256=hashlib.sha256(s.encode()).hexdigest())))

if __name__=='__main__':main()
