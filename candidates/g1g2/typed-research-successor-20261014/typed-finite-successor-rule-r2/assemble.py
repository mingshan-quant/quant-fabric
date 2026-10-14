"""Mechanical source-only issuer rule delta; no application import or calls."""
import ast,hashlib,json
from pathlib import Path
HERE=Path(__file__).resolve().parent
ORIGINAL_SHA='8c3317cf0f8ad6dea055357c44ed5fc7806acef376a57ecc41392afaa45207eb'

def main():
 original=HERE/'upstream/research_deterministic_grant_forward_v4.py';raw=original.read_bytes()
 assert hashlib.sha256(raw).hexdigest()==ORIGINAL_SHA
 source=raw.decode();tree=ast.parse(source);lines=source.splitlines(keepends=True)
 changes={}
 prefix="import qf_finite_successor_rule_r1 as _successor_rule\nRELATIVE_ISSUER_SCHEMA = _successor_rule.SCOPE_SCHEMA\n\n"
 before={n.name:n for n in tree.body if isinstance(n,ast.FunctionDef)}
 for name in ('validate_delegation_scope','catalog_scope','advance_epoch'):
  n=before[name];doc=n.body[0]
  if name=='catalog_scope':insert=n.lineno
  else:
   assert isinstance(doc,ast.Expr) and isinstance(doc.value,ast.Constant)
   insert=doc.end_lineno
  if name=='validate_delegation_scope':body="    if scope.get('schema_version') == RELATIVE_ISSUER_SCHEMA:\n        _successor_rule.validate_scope(root, scope, sys.modules[__name__], live=live, allow_expired=allow_expired)\n        return scope\n"
  elif name=='catalog_scope':body="    if scope.get('schema_version') == RELATIVE_ISSUER_SCHEMA:\n        return _successor_rule.catalog_scope(root, scope, policy, sys.modules[__name__])\n"
  else:body="    current_ref, current_scope = delegation(Path(root))\n    if current_scope.get('schema_version') == RELATIVE_ISSUER_SCHEMA:\n        return _successor_rule.advance(root, sys.modules[__name__], _original_epoch_predecessor)\n"
  # catalog_scope has no docstring, insert immediately after def.
  if name=='catalog_scope':insert=n.lineno
  changes[insert]=body
 for line,body in sorted(changes.items(),reverse=True):lines[line:line]=[body]
 source=''.join(lines)
 source=source.replace('def epoch_predecessor(root, scope_ref, scope, prior, pointer, registry):','def _original_epoch_predecessor(root, scope_ref, scope, prior, pointer, registry):')
 wrapper="""def epoch_predecessor(root, scope_ref, scope, prior, pointer, registry):
    if scope.get('schema_version') == RELATIVE_ISSUER_SCHEMA:
        return _successor_rule.predecessor(root, scope_ref, scope, prior, pointer, registry,
                                          sys.modules[__name__], _original_epoch_predecessor)
    return _original_epoch_predecessor(root, scope_ref, scope, prior, pointer, registry)


"""
 source=source.replace('def advance_epoch(root):',wrapper+'def advance_epoch(root):',1)
 # Original before/after-sign and register predecessor consumer checks must
 # also run for the new explicit rule authority. Old schemas retain each body.
 start=source.index('def issue(')
 source=source[:start]+source[start:].replace('{EPOCH_ISSUER_SCHEMA, RUN_ISSUER_SCHEMA}',
      '{EPOCH_ISSUER_SCHEMA, RUN_ISSUER_SCHEMA, RELATIVE_ISSUER_SCHEMA}')
 # Insert after stdlib imports, before original imported consumer symbols.
 source=source.replace('from research_development_supply_contract import',prefix+'from research_development_supply_contract import',1)
 dest=HERE/'runtime/research_deterministic_grant.py';dest.write_text(source)
 after={n.name:n for n in ast.parse(source).body if isinstance(n,ast.FunctionDef)}
 changed={n for n in before if n not in after or ast.dump(before[n],include_attributes=False)!=ast.dump(after[n],include_attributes=False)}
 assert changed=={'validate_delegation_scope','catalog_scope','advance_epoch','epoch_predecessor','issue','register'}
 old=before['epoch_predecessor'];new=after['_original_epoch_predecessor'];new.name=old.name
 assert ast.dump(old,include_attributes=False)==ast.dump(new,include_attributes=False)
 unchanged=sorted(set(before)-changed)
 report=dict(schema='original_native_relative_issuer_assembly_v1',original_sha256=ORIGINAL_SHA,
  generated_sha256=hashlib.sha256(dest.read_bytes()).hexdigest(),changed_original_methods=sorted(changed),
  exact_original_methods_reused=unchanged,predecessor_original_body_exact=True,
  helpers=['qf_finite_successor_rule_r1.py'],existing_scope_v1_v2_v3_retained=True,
  key_native_acceptance_registry_cost_resource_catalog_calls_retained=True,
  production=False,signature=False,grant=False)
 (HERE/'ASSEMBLY.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report))

if __name__=='__main__':main()
