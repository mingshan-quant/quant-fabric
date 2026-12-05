"""Fixed-B AST fingerprint; not proof of economic or behavioral equivalence.

AST positions and outside comments are omitted. Embedded source strings,
including those supplied to exec, remain exact AST constants.
"""
import ast
import hashlib
import json
import sys

ORIGINAL_B_SHA256='e5e2beccf926be08c3cde09ed1b0f332ee36f6ab0113727212c85709f1754c78'
SCHEME='STRUCTURAL_AST_WITH_EXACT_EMBEDDED_TEXT_V1'


def structure(raw):
    if type(raw) is not bytes or not 0<len(raw)<=1_000_000:
        raise ValueError('expression_b_structure_source')
    try:
        source=raw.decode('utf-8');tree=ast.parse(source)
    except (UnicodeDecodeError,SyntaxError,ValueError) as exc:
        raise ValueError('expression_b_structure_source') from exc
    body={'scheme':SCHEME,'python_ast_version':f'{sys.version_info.major}.{sys.version_info.minor}',
          'tree':ast.dump(tree,annotate_fields=True,include_attributes=False)}
    encoded=json.dumps(body,sort_keys=True,separators=(',',':'),ensure_ascii=False).encode()
    return {'scheme':SCHEME,'python_ast_version':body['python_ast_version'],'sha256':hashlib.sha256(encoded).hexdigest()}


def fixed_b(raw):
    if type(raw) is not bytes or hashlib.sha256(raw).hexdigest()!=ORIGINAL_B_SHA256:
        raise ValueError('expression_b_structure_original_changed')
    if sys.version_info[:2]!=(3,14):
        raise ValueError('expression_b_structure_python_version')
    return structure(raw)


F8_SOURCE_SHA256 = 'f8a158c66d9df67d4a7613b4eb3d22f431807ff1854dd27893ae7fb6a349d597'
F8_SUFFIX = b"\n_qf_before_causal_indicators=QFExpressionPanel.populate_indicators\ndef _qf_decision_only_indicators(self,dataframe,metadata):\n    out=_qf_before_causal_indicators(self,dataframe,metadata)\n    inactive=~out['panel_rebalance'].astype(bool)\n    out.loc[inactive,'panel_score']=np.nan\n    out.loc[inactive,'panel_eligible_count']=0\n    out.loc[inactive,'panel_unavailable']=''\n    return out\nQFExpressionPanel.populate_indicators=_qf_decision_only_indicators\n"

def fixed_f8(original):
    """Rebuild the fixed experimental variant; no behavioral equivalence claim."""
    fixed_b(original)
    result=original+F8_SUFFIX
    if hashlib.sha256(result).hexdigest()!=F8_SOURCE_SHA256:
        raise ValueError('expression_f8_source_changed')
    return result
