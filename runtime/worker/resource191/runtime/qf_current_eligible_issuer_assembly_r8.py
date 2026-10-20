"""Replace one exact fresh_resource definition in the fixed original v3 issuer.

The other 50 top-level functions and all Root/Registry/limits/old spend logic
remain byte-for-byte unchanged. Returns source bytes, does not execute/import
the issuer, install a RUN, sign a scope or change any production file.
"""
import ast
from pathlib import Path
from qf_typed_engine_r1.source import need,read_source

SOURCE_SHA='bd03c1f1ba17fb704bb256efc01de0150ea54c7ef2402e47da02d3fe80934725'
SOURCE_PATH=Path(__file__).absolute().parents[1]/'upstream/research_deterministic_grant_forward_v3.py'
BODY='''def fresh_resource(root, limits, node, generation, now, tasks, *, current_task=None, retained_reply_token=None):
    # Versioned shared cut; no filtering of the original spending/history ledger.
    from qf_current_eligible_issuer_r8 import read_resources
    return read_resources(root, limits, node, generation, now, tasks,
                          current_task=current_task, retained_reply_token=retained_reply_token)
'''


def assemble():
    raw=read_source(SOURCE_PATH,SOURCE_SHA);text=raw.decode('utf-8');tree=ast.parse(raw)
    selected=[node for node in tree.body if isinstance(node,ast.FunctionDef) and node.name=='fresh_resource']
    need(len(selected)==1,'eligible_issuer_original_fresh_resource_not_unique')
    selected=selected[0];replacement=ast.parse(BODY).body[0]
    need(ast.dump(selected.args,include_attributes=False)==ast.dump(replacement.args,include_attributes=False),
         'eligible_issuer_original_resource_call_contract_changed')
    lines=text.splitlines(keepends=True)
    start=sum(map(len,lines[:selected.lineno-1]));end=sum(map(len,lines[:selected.end_lineno]))
    result=(text[:start]+BODY+text[end:]).encode('utf-8')
    changed=ast.parse(result)
    before={node.name:ast.dump(node,include_attributes=False) for node in tree.body if isinstance(node,ast.FunctionDef)}
    after={node.name:ast.dump(node,include_attributes=False) for node in changed.body if isinstance(node,ast.FunctionDef)}
    need(set(before)==set(after) and [name for name in before if before[name]!=after[name]]==['fresh_resource'],
         'eligible_issuer_unrelated_original_functions_changed')
    read_source(SOURCE_PATH,SOURCE_SHA)
    return result
