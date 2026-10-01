"""Fetch exactly the already authenticated original raw body; read-only Hub."""
import base64
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
sys.dont_write_bytecode=True
HERE=Path(__file__).resolve().parent
C=HERE.parents[1]
spec=importlib.util.spec_from_file_location('readonly_context',C/'context.py')
context=importlib.util.module_from_spec(spec);spec.loader.exec_module(context)
PIN='85248ced79b860ab9341da34c397b4354caab011ba81a2af3de513be221e9ba1'
code=r'''
import base64,hashlib,json
from pathlib import Path
p=Path('/opt/quant-fabric/03_evidence/inbox/2026-09-20T05-26-37_local-01_053492f58d9e_freqtrade_min_backtest_local-01_20260920T052632Z.json')
with p.open('rb') as stream: raw=stream.read(2*1024*1024+1)
if len(raw)>2*1024*1024 or hashlib.sha256(raw).hexdigest()!='85248ced79b860ab9341da34c397b4354caab011ba81a2af3de513be221e9ba1':raise ValueError('original_raw_pin')
print(json.dumps({'sha256':hashlib.sha256(raw).hexdigest(),'base64':base64.b64encode(raw).decode()}))
'''
value=context.run(code,30);raw=base64.b64decode(value['base64'],validate=True)
if hashlib.sha256(raw).hexdigest()!=PIN:raise ValueError('local_pin')
p=HERE/'original-hub-raw.json'
with p.open('xb') as stream:stream.write(raw)
print(json.dumps({'path':str(p),'sha256':PIN,'bytes':len(raw)}))
