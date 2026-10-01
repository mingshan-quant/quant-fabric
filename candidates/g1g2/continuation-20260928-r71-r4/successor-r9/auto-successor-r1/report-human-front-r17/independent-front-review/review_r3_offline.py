"""Affected R3 recheck; R1/R2 outputs immutable, no product writes or network."""
import ast
import contextlib
import copy
from datetime import datetime, timezone
from decimal import Decimal
import difflib
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import runpy
import shutil
import sys
import traceback
from unittest.mock import patch

OUT = Path(__file__).resolve().parent
SOURCE = OUT.parent
RAW = OUT / 'R3'
sys.dont_write_bytecode = True


def guard(event, args):
    if event.startswith('socket.') or event in ('subprocess.Popen', 'os.system', 'os.exec', 'os.posix_spawn'):
        raise RuntimeError('OFFLINE_EXTERNAL_EXECUTION_FORBIDDEN')
    if event == 'open' and isinstance(args[0], (str, bytes, os.PathLike)):
        path = Path(os.fsdecode(args[0])).resolve()
        mode, flags = args[1:3]
        write = (mode and any(c in mode for c in 'wax+')) or flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC)
        if write and not path.is_relative_to(RAW):
            raise RuntimeError('WRITE_OUTSIDE_R3_RAW: ' + str(path))
        if path.is_relative_to(Path('/opt/quant-fabric')):
            raise OSError('PRODUCTION_READ_FORBIDDEN')
    if event == 'os.mkdir' and not Path(args[0]).resolve().is_relative_to(RAW):
        raise RuntimeError('MKDIR_OUTSIDE_R3_RAW')


sys.addaudithook(guard)
RAW.mkdir(exist_ok=True)
paths = [SOURCE / name for name in (
    'r2-fix/10_scripts/operating_report.py', 'r2-fix/verify_r2.py',
    'candidate/10_scripts/operating_report.py', 'evidence/live-current-20261001.py',
    'preimage/10_scripts/operating_report.py', 'preimage/10_scripts/reporting_snapshot.py',
    'preimage/10_scripts/reporting_dimensions.py', 'preimage/04_reports/0001.json',
    'preimage/04_reports/0001.md', 'test_human_front.py',
    'independent-front-review/REPORT.md', 'independent-front-review/R2_REPORT.md',
    'independent-front-review/review_r2_offline.py')]
paths += [p for p in sorted((OUT / 'R2').rglob('*')) if p.is_file()]


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


pins = {str(path.relative_to(SOURCE)): sha(path) for path in paths}
assert pins['r2-fix/10_scripts/operating_report.py'] == 'da49d3a3edc3114c6e3d47ef55aba183c6b413d38cf56501b73fe9b4920aeefd', 'R3_IDENTITY_DRIFT'
assert sha(RAW / 'reviewed-R2-operating-report.py') == '2e1ae5d8697bd20c5ae4c26d1b7858cace875b6b9ad3f2b6fff0d137c26fb95b'
shutil.copyfile(SOURCE / 'r2-fix/10_scripts/operating_report.py', RAW / 'reviewed-R3-operating-report.py')
shutil.copyfile(SOURCE / 'r2-fix/verify_r2.py', RAW / 'reviewed-verify.py')
stream = io.StringIO()
sys.argv = [str(SOURCE / 'r2-fix/verify_r2.py')]
with contextlib.redirect_stdout(stream), contextlib.redirect_stderr(stream):
    try:
        runpy.run_path(sys.argv[0], run_name='__main__')
    except SystemExit as exc:
        verify_exit = exc.code
(RAW / 'verify-raw.txt').write_text(stream.getvalue(), encoding='utf-8')
R = sys.modules['operating_report']
spec = importlib.util.spec_from_file_location('independent_R1_front', SOURCE / 'candidate/10_scripts/operating_report.py')
R1 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(R1)
cases = []
HEADINGS = ['经济结果与实盘', '改法采用与后效', '当前阻塞与后继',
            'Jev与模型成本', '资源与本人动作', '知识覆盖与接受']
# Reuse the same independent measurement method, without executing the R2 runner.
tree = ast.parse((OUT / 'review_r2_offline.py').read_bytes())
fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'measure')
exec(compile(ast.Module(body=[fn], type_ignores=[]), '<R2-measure-reused>', 'exec'))
for path in sorted((OUT / 'R2').glob('*-input.json')):
    measure('replay-' + path.stem.removesuffix('-input'), json.loads(path.read_bytes()))

worst = json.loads((OUT / 'R2/long-all-valid-batch-input.json').read_bytes())
for total_padding in (68, 69):
    boundary = copy.deepcopy(worst)
    remaining = total_padding
    for event in boundary['changes']:
        for key in ('net_usdt', 'stress_net_usdt'):
            value = str(event['economic'][key])
            padding = min(remaining, max(0, 32 - len(value)))
            event['economic'][key] = value + '0' * padding
            remaining -= padding
    assert remaining == 0
    measure(f'worst-equivalent-decimals-padding-{total_padding}', boundary)
    cases[-1]['economic_numeric_values_unchanged'] = all(
        Decimal(str(event['economic'][key])) == Decimal(str(worst['changes'][index]['economic'][key]))
        for index, event in enumerate(boundary['changes']) for key in ('net_usdt', 'stress_net_usdt'))
numeric = copy.deepcopy(worst)
for event in numeric['changes']:
    for key in ('net_usdt', 'stress_net_usdt'):
        value = str(event['economic'][key])
        event['economic'][key] = value + '0' * max(0, 32 - len(value))
measure('worst-equal-economic-values-32-char-decimals', numeric)
long_ids = copy.deepcopy(numeric)
long_ids['changes'][0]['identity']['task_id'] += '-independent-review'
measure('worst-decimals-long-first-task', long_ids)
receipt = copy.deepcopy(long_ids)
state = receipt['current_state']
state['research_supply']['task_id'] = 'bound-task'
state['active_tasks'] = [{'task_id': 'bound-task', 'status': 'running',
    'status_at': '2026-09-29T21:59:00Z', 'target_node': 'cloud-hub-01-bounded-research-worker-alpha'}]
measure('worst-decimals-long-task-valid-receipt', receipt)
precision = copy.deepcopy(worst)
value = str(precision['changes'][0]['economic']['net_usdt'])
precision['changes'][0]['economic']['net_usdt'] = value + '0' * max(0, 32 - len(value))
measure('isolated-decimal-width', precision)
missing = copy.deepcopy(worst)
missing['seven_dimensions']['cost_observation']['projection'] = {}
missing['seven_dimensions']['capacity_observation'] = {}
measure('worst-cost-resource-unknown', missing)

# Verify shortening marks from an individual display field, not header claims.
marker = copy.deepcopy(worst)
marker['current_state']['research_supply']['blocker']['cause'] = '原因标记' * 40
measure('explicit-omission-marker', marker)
rendered_marker = R.render_markdown(marker)
cause_line = next(line for line in rendered_marker.splitlines() if line.startswith('- 已知原因（有源）'))


def without_renderers(path):
    tree = ast.parse(path.read_bytes())
    names = {'_owner_first_screen', '_compact_operating_markdown'}
    return [ast.dump(n, include_attributes=False) for n in tree.body if not isinstance(n, ast.FunctionDef) or n.name not in names]


old = RAW / 'reviewed-R2-operating-report.py'
new = RAW / 'reviewed-R3-operating-report.py'
delta = ''.join(difflib.unified_diff(old.read_text().splitlines(True), new.read_text().splitlines(True), fromfile='R2/operating_report.py', tofile='R3/operating_report.py'))
(RAW / 'R2-to-R3.patch').write_text(delta, encoding='utf-8')
summary = {
    'authority': 'INDEPENDENT_R3_AFFECTED_RECHECK_NOT_HERMES_OR_PRODUCTION_ACCEPTANCE',
    'reviewed_at': datetime.now(timezone.utc).isoformat(), 'verify_exit': verify_exit,
    'input_pins_sha256': pins,
    'all_protected_inputs_and_R2_outputs_unchanged': all(sha(p) == pins[str(p.relative_to(SOURCE))] for p in paths),
    'R2_nonrenderer_AST_unchanged': without_renderers(old) == without_renderers(new),
    'replayed_R2_inputs': len(list((OUT / 'R2').glob('*-input.json'))),
    'cases': cases, 'render_cases': len(cases), 'render_failures': sum(not r['ok'] for r in cases),
    'shortened_cause_line': cause_line,
    'shortened_cause_has_ellipsis': '...' in cause_line or '\u2026' in cause_line,
}
(RAW / 'results.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
print(json.dumps({k: v for k, v in summary.items() if k not in ('cases', 'input_pins_sha256')}, ensure_ascii=False, indent=2))
print(json.dumps([r for r in cases if not r['case'].startswith('replay-')], ensure_ascii=False, indent=2))
