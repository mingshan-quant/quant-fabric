"""Mechanical forward original issuer resource consumer assembly, no execute.

Source file is private; its protected reads/issuance are never invoked here.
The caller uses the resulting source through normal Root/RUN review/adoption.
"""
import ast
from pathlib import Path
from qf_typed_engine_r1.source import need, read_source
SOURCE_SHA='0745a2ccb696b79c656f3e3f18dbd9a9044f9b8776a7b295e3b08141ae5bcbc6'
SOURCE_PATH=Path(__file__).absolute().parents[2]/'upstream/research_deterministic_grant_original.py'

def assemble():
    raw=read_source(SOURCE_PATH,SOURCE_SHA)
    text=raw.decode('utf-8');tree=ast.parse(raw)
    original=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='fresh_resource')
    body=ast.get_source_segment(text,original)
    replacements=(
      ("'temporary_peak_bytes', 'outstanding_task_ids', 'source_identity'}",
       "'temporary_peak_bytes', 'outstanding_task_ids', 'source_identity', 'd_retained_growth_reservation_bytes'}"),
      ("resource['schema_version'] == 'worker_deterministic_resources_v1'",
       "resource['schema_version'] == 'worker_deterministic_resources_v3'"),
      ("'d_project_net_growth_bytes', 'active_compute_processes', 'temporary_peak_bytes'):",
       "'d_project_net_growth_bytes', 'active_compute_processes', 'temporary_peak_bytes', 'd_retained_growth_reservation_bytes'):"),
      ("peak = max(resource['temporary_peak_bytes'], limits['temporary_peak_bytes'])",
       "peak = resource['temporary_peak_bytes'] + limits['temporary_peak_bytes']"),
      ("resource['d_project_net_growth_bytes'] + reserved + additional",
       "resource['d_project_net_growth_bytes'] + resource['d_retained_growth_reservation_bytes'] + reserved + additional"),
    )
    for before,after in replacements:
        need(body.count(before)==1,'resource_consumer_original_fragment_changed')
        body=body.replace(before,after,1)
    # Exact source byte span by line offsets, preserving all other 50 functions.
    lines=text.splitlines(keepends=True)
    start=sum(map(len,lines[:original.lineno-1]));end=sum(map(len,lines[:original.end_lineno]))
    result=text[:start]+body+'\n'+text[end:]
    ast.parse(result);read_source(SOURCE_PATH,SOURCE_SHA)
    return result.encode('utf-8')
