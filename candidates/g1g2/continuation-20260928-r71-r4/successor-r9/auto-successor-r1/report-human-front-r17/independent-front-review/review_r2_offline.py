"""R2 isolated display review; preserve all R1 reports, inputs and outputs."""
import ast
import contextlib
import copy
import difflib
from datetime import datetime, timezone
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import runpy
import sys
import traceback
from unittest.mock import patch

OUT = Path(__file__).resolve().parent
SOURCE = OUT.parent
RAW = OUT / 'R2'
sys.dont_write_bytecode = True


def guard(event, args):
    if event.startswith('socket.') or event in ('subprocess.Popen', 'os.system', 'os.exec', 'os.posix_spawn'):
        raise RuntimeError('OFFLINE_EXTERNAL_EXECUTION_FORBIDDEN')
    if event == 'open' and isinstance(args[0], (str, bytes, os.PathLike)):
        path = Path(os.fsdecode(args[0])).resolve()
        mode, flags = args[1:3]
        write = (mode and any(c in mode for c in 'wax+')) or flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC)
        if write and not path.is_relative_to(RAW):
            raise RuntimeError('WRITE_OUTSIDE_R2_RAW: ' + str(path))
        if path.is_relative_to(Path('/opt/quant-fabric')):
            raise OSError('PRODUCTION_READ_FORBIDDEN')
    if event == 'os.mkdir' and not Path(args[0]).resolve().is_relative_to(RAW):
        raise RuntimeError('MKDIR_OUTSIDE_R2_RAW')


sys.addaudithook(guard)
RAW.mkdir(exist_ok=True)
paths = [SOURCE / name for name in (
    'r2-fix/10_scripts/operating_report.py', 'r2-fix/verify_r2.py',
    'candidate/10_scripts/operating_report.py', 'evidence/live-current-20261001.py',
    'preimage/10_scripts/operating_report.py', 'preimage/10_scripts/reporting_snapshot.py',
    'preimage/10_scripts/reporting_dimensions.py', 'preimage/04_reports/0001.json',
    'preimage/04_reports/0001.md', 'test_human_front.py', 'human-front-r17.patch',
    'independent-front-review/REPORT.md', 'independent-front-review/review-results.json',
    'independent-front-review/one-result-bounded-pause-blocker-input.json',
    'independent-front-review/two-results-bounded-pause-blocker-input.json')]


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


pins = {str(path.relative_to(SOURCE)): sha(path) for path in paths}
expected = '2e1ae5d8697bd20c5ae4c26d1b7858cace875b6b9ad3f2b6fff0d137c26fb95b'
assert pins['r2-fix/10_scripts/operating_report.py'] == expected, 'R2_IDENTITY_DRIFT'
stream = io.StringIO()
sys.argv = [str(SOURCE / 'r2-fix/verify_r2.py')]
with contextlib.redirect_stdout(stream), contextlib.redirect_stderr(stream):
    try:
        runpy.run_path(sys.argv[0], run_name='__main__')
    except SystemExit as exc:
        verify_exit = exc.code
(RAW / 'verify-r2-raw.txt').write_text(stream.getvalue(), encoding='utf-8')
R = sys.modules['operating_report']
spec = importlib.util.spec_from_file_location('independent_R1_front', SOURCE / 'candidate/10_scripts/operating_report.py')
R1 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(R1)
cases = []
HEADINGS = ['经济结果与实盘', '改法采用与后效', '当前阻塞与后继',
            'Jev与模型成本', '资源与本人动作', '知识覆盖与接受']


def measure(name, data):
    before = copy.deepcopy(data)
    captured = {}

    def trace(frame, event, arg):
        if event == 'exception' and frame.f_code.co_name == '_compact_operating_markdown':
            text = frame.f_locals.get('result')
            if isinstance(text, str):
                captured['text'] = text
        return trace

    row = {'case': name}
    try:
        sys.settrace(trace)
        with patch.object(R, '_publication_status_line', side_effect=AssertionError('EXTERNAL_READ')):
            text = R.render_markdown(data)
        row.update(ok=True, characters=len(text), bounded=len(text) <= 3900,
                   six_headings=all(text.count('### ' + h + '\n') == 1 for h in HEADINGS))
        (RAW / (name + '.md')).write_text(text, encoding='utf-8')
    except Exception as exc:
        row.update(ok=False, error=type(exc).__name__ + ': ' + str(exc))
        (RAW / (name + '-exception.txt')).write_text(traceback.format_exc(), encoding='utf-8')
        if captured:
            row['attempted_characters'] = len(captured['text'])
            (RAW / (name + '-overflow.txt')).write_text(captured['text'], encoding='utf-8')
    finally:
        sys.settrace(None)
    row['input_unchanged'] = data == before
    row['front_facts_same_as_R1_except_headings'] = (
        [line for line in R._owner_first_screen(data) if not line.startswith('### ')]
        == R1._owner_first_screen(data))
    content = captured.get('text') if not row['ok'] else text
    if isinstance(content, str):
        batch = (data.get('seven_dimensions') or {}).get('batch_capacity')
        if batch is not None:
            row['batch_net_still_displayed'] = '冻结批次 BATCH_NET' in content
        if (data.get('current_state') or {}).get('research_supply', {}).get('pause'):
            row['pause_conditions_still_displayed'] = '恢复条件' in content
        if (data.get('current_state') or {}).get('research_supply', {}).get('blocker'):
            row['unlock_conditions_still_displayed'] = '解除条件' in content
    (RAW / (name + '-input.json')).write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    cases.append(row)


sealed = json.loads((SOURCE / 'preimage/04_reports/0001.json').read_bytes())
one = json.loads((OUT / 'one-result-bounded-pause-blocker-input.json').read_bytes())
two = json.loads((OUT / 'two-results-bounded-pause-blocker-input.json').read_bytes())
measure('sealed', sealed)
measure('original-3926', one)
measure('original-4021', two)

# Extend just one existing display field before broad compound combinations.
long_reason = copy.deepcopy(two)
long_reason['current_state']['research_supply']['reason'] = one['current_state']['research_supply']['reason']
measure('two-compound-long-reason', long_reason)
for length in (40, 41):
    boundary = copy.deepcopy(two)
    boundary['current_state']['research_supply']['reason'] = one['current_state']['research_supply']['reason'][:length]
    measure(f'two-compound-reason-{length}-chars', boundary)
long_ids = copy.deepcopy(long_reason)
long_ids['changes'][1]['identity']['task_id'] = (
    'economic-loop-c01-finite-governed-successor-09-run-01-trial-001-independent-review')
measure('two-compound-long-reason-task', long_ids)
long_batch = copy.deepcopy(long_ids)
long_batch['seven_dimensions']['batch_capacity']['batch_id'] = 'C01-R48-continuation-frozen-batch-reviewed-20261001'
measure('two-compound-long-reason-task-batch', long_batch)
long_all = copy.deepcopy(long_batch)
supply = long_all['current_state']['research_supply']
supply['next_consumer'] = 'existing Hermes governance and observer_candidate_bridge; bounded same-contract repair evidence, independent regression and unchanged held-out result review'
supply['blocker']['receiver'] = 'existing Hermes governance and observer_candidate_bridge; bounded same-contract independent evidence reviewer'
supply['pause']['counts_dedupe'] = 'same task identity + claim identity + result identity + canonical payload hash + acceptance evidence hash'
supply['pause']['advances'][1]['task'] = 'economic-loop-c01-finite-governed-successor-09-run-01-trial-001-bounded-same-contract-repair'
measure('long-all-valid-batch', long_all)
for state in ('valid-shortfall', 'arithmetic-met', 'invalid-arithmetic', 'absent-unknown', 'absent'):
    for results in (1, 2):
        for auxiliaries in ('both', 'pause-only', 'blocker-only', 'neither'):
            data = copy.deepcopy(long_all)
            if results == 1:
                data['changes'] = copy.deepcopy(sealed['changes'])
                data['metrics']['economic_runs'] = copy.deepcopy(sealed['metrics']['economic_runs'])
            ext = data['seven_dimensions']
            batch = ext['batch_capacity']
            if state == 'arithmetic-met':
                batch.update(u1=batch['u0'] - batch['target_bytes'], net_reduction_bytes=batch['target_bytes'], shortfall_bytes=0)
            elif state == 'invalid-arithmetic':
                batch['net_reduction_bytes'] += 1
            elif state.startswith('absent'):
                ext.pop('batch_capacity')
                ext['batch_capacity_source'] = {'status': 'UNKNOWN', 'reason': 'BATCH_CAPACITY_SOURCE_NOT_BOUND'} if state == 'absent-unknown' else {}
            supply = data['current_state']['research_supply']
            if auxiliaries in ('blocker-only', 'neither'):
                supply.pop('pause', None)
            if auxiliaries in ('pause-only', 'neither'):
                supply.pop('blocker', None)
            measure(f'matrix-{state}-{results}-{auxiliaries}', data)


def parsed(path):
    return ast.parse(path.read_bytes())


oldtree = parsed(SOURCE / 'candidate/10_scripts/operating_report.py')
newtree = parsed(SOURCE / 'r2-fix/10_scripts/operating_report.py')
oldfunc = {n.name: ast.dump(n, include_attributes=False) for n in oldtree.body if isinstance(n, ast.FunctionDef)}
newfunc = {n.name: ast.dump(n, include_attributes=False) for n in newtree.body if isinstance(n, ast.FunctionDef)}
allowed = {'_owner_first_screen', '_compact_operating_markdown'}
nonrender_before = [ast.dump(n, include_attributes=False) for n in oldtree.body if not isinstance(n, ast.FunctionDef) or n.name not in allowed]
nonrender_after = [ast.dump(n, include_attributes=False) for n in newtree.body if not isinstance(n, ast.FunctionDef) or n.name not in allowed]
delta = ''.join(difflib.unified_diff(
    (SOURCE / 'candidate/10_scripts/operating_report.py').read_text().splitlines(True),
    (SOURCE / 'r2-fix/10_scripts/operating_report.py').read_text().splitlines(True),
    fromfile='R1/operating_report.py', tofile='R2/operating_report.py'))
(RAW / 'source-delta.patch').write_text(delta, encoding='utf-8')
summary = {
    'authority': 'INDEPENDENT_R2_LIMITED_OFFLINE_REVIEW_NOT_HERMES_OR_PRODUCTION_ACCEPTANCE',
    'reviewed_at': datetime.now(timezone.utc).isoformat(),
    'verify_r2_exit': verify_exit, 'input_pins_sha256': pins,
    'inputs_and_R1_report_unchanged': all(sha(path) == pins[str(path.relative_to(SOURCE))] for path in paths),
    'changed_functions': [name for name in oldfunc if oldfunc[name] != newfunc.get(name)],
    'nonrenderer_ast_identical': nonrender_before == nonrender_after,
    'render_cases': len(cases), 'render_failures': sum(not row['ok'] for row in cases),
    'cases': cases,
}
(RAW / 'results.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
print(json.dumps({key: value for key, value in summary.items() if key != 'cases'}, ensure_ascii=False, indent=2))
print(json.dumps(cases[:7], ensure_ascii=False, indent=2))
