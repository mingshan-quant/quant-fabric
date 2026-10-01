"""Final finite affected-recheck, using preserved R2/R3 inputs only."""
import ast
import contextlib
import copy
from datetime import datetime, timezone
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
RAW = OUT / 'R4'
sys.dont_write_bytecode = True


def guard(event, args):
    if event.startswith('socket.') or event in ('subprocess.Popen', 'os.system', 'os.exec', 'os.posix_spawn'):
        raise RuntimeError('OFFLINE_EXTERNAL_EXECUTION_FORBIDDEN')
    if event == 'open' and isinstance(args[0], (str, bytes, os.PathLike)):
        path = Path(os.fsdecode(args[0])).resolve()
        mode, flags = args[1:3]
        write = (mode and any(c in mode for c in 'wax+')) or flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC)
        if write and not path.is_relative_to(RAW):
            raise RuntimeError('WRITE_OUTSIDE_R4_RAW: ' + str(path))
        if path.is_relative_to(Path('/opt/quant-fabric')):
            raise OSError('PRODUCTION_READ_FORBIDDEN')
    if event == 'os.mkdir' and not Path(args[0]).resolve().is_relative_to(RAW):
        raise RuntimeError('MKDIR_OUTSIDE_R4_RAW')


sys.addaudithook(guard)
RAW.mkdir(exist_ok=True)
paths = [SOURCE / name for name in (
    'r3-fix/10_scripts/operating_report.py', 'r3-fix/verify_r2.py',
    'r2-fix/10_scripts/operating_report.py', 'r2-fix/verify_r2.py',
    'candidate/10_scripts/operating_report.py', 'evidence/live-current-20261001.py',
    'preimage/10_scripts/operating_report.py', 'preimage/10_scripts/reporting_snapshot.py',
    'preimage/10_scripts/reporting_dimensions.py', 'preimage/04_reports/0001.json',
    'preimage/04_reports/0001.md', 'test_human_front.py',
    'independent-front-review/REPORT.md', 'independent-front-review/R2_REPORT.md',
    'independent-front-review/R3_REPORT.md', 'independent-front-review/review_r2_offline.py')]
paths += [p for directory in ('R2', 'R3') for p in sorted((OUT / directory).rglob('*')) if p.is_file()]


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


pins = {str(path.relative_to(SOURCE)): sha(path) for path in paths}
assert pins['r3-fix/10_scripts/operating_report.py'] == '026cc17ec05172422f70a6fd18539a5ac448eb34c873a6a3cd1c30a73d795f69', 'R4_IDENTITY_DRIFT'
shutil.copyfile(SOURCE / 'r3-fix/10_scripts/operating_report.py', RAW / 'reviewed-operating-report.py')
shutil.copyfile(SOURCE / 'r3-fix/verify_r2.py', RAW / 'reviewed-verify.py')
stream = io.StringIO()
sys.argv = [str(SOURCE / 'r3-fix/verify_r2.py')]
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
tree = ast.parse((OUT / 'review_r2_offline.py').read_bytes())
fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'measure')
exec(compile(ast.Module(body=[fn], type_ignores=[]), '<R2-measure-reused>', 'exec'))


def check(name, data):
    measure(name, data)
    row = cases[-1]
    if not row['ok']:
        return
    text = (RAW / (name + '.md')).read_text()
    row['current_observed_at_retained'] = str(data['current_state']['observed_at'])[:32] in text
    names = [str(d['name'])[:12] for d in (data.get('seven_dimensions') or {}).get('dimensions', [])[:7]]
    positions = [text.find('- ' + n + '：') for n in names]
    row['seven_dimensions_order_retained'] = len(names) == 7 and all(p >= 0 for p in positions) and positions == sorted(positions)
    row['account_and_final_acceptance_remain_unknown'] = (
        '已实现净收益 UNKNOWN' in text and '最终接受/accepted_at UNKNOWN' in text)
    row['complete_json_entry_retained'] = '完整入口：`04_reports/operating_daily/' in text
    economic_checks = []
    for event in [e for e in data.get('changes', []) if e.get('kind') == 'research_run'][-2:]:
        prefix = '- ' + str(event['identity']['task_id'])[:76] + ' ['
        line = next((line for line in text.splitlines() if line.startswith(prefix)), '')
        economic = event['economic']
        expected = (f"{str(economic['trades'])[:12]}笔；成本后 {str(economic['net_usdt'])[:32]} USDT／"
                    f"压力后 {str(economic['stress_net_usdt'])[:32]}；非账户收益。")
        economic_checks.append(expected in line)
    row['displayed_economic_numbers_exact'] = all(economic_checks)
    batch = (data.get('seven_dimensions') or {}).get('batch_capacity')
    if isinstance(batch, dict) and '净减少' in text:
        row['batch_five_numbers_exact'] = all(part in text for part in (
            f"U0={batch['u0']}B", f"U1={batch['u1']}B", f"净减少{batch['net_reduction_bytes']}B",
            f"目标{batch['target_bytes']}B", f"短差{batch['shortfall_bytes']}B"))


for directory in ('R2', 'R3'):
    for path in sorted((OUT / directory).glob('*-input.json')):
        check(directory + '-' + path.stem.removesuffix('-input'), json.loads(path.read_bytes()))
marker_results = []
for length in (63, 64, 65):
    data = json.loads((OUT / 'R3/explicit-omission-marker-input.json').read_bytes())
    data['current_state']['research_supply']['blocker']['cause'] = 'x' * length
    name = f'detail-cause-length-{length}'
    check(name, data)
    text = (RAW / (name + '.md')).read_text()
    line = next(line for line in text.splitlines() if line.startswith('- 已知原因（有源）：'))
    excerpt = line.removeprefix('- 已知原因（有源）：').removesuffix('。')
    expected = 'x' * length if length <= 64 else 'x' * 63 + '\u2026'
    marker_results.append({'input_length': length, 'display_length': len(excerpt), 'matches_expected': excerpt == expected, 'display': excerpt})


def functions(path):
    tree = ast.parse(path.read_bytes())
    return {n.name: ast.dump(n, include_attributes=False) for n in tree.body if isinstance(n, ast.FunctionDef)}


def other_ast(path):
    tree = ast.parse(path.read_bytes())
    return [ast.dump(n, include_attributes=False) for n in tree.body if not isinstance(n, ast.FunctionDef) or n.name not in {'_owner_first_screen', '_compact_operating_markdown'}]


old = OUT / 'R3/reviewed-R3-operating-report.py'
new = RAW / 'reviewed-operating-report.py'
before, after = functions(old), functions(new)
delta = ''.join(difflib.unified_diff(old.read_text().splitlines(True), new.read_text().splitlines(True), fromfile='R3/operating_report.py', tofile='R4/operating_report.py'))
(RAW / 'delta.patch').write_text(delta, encoding='utf-8')
summary = {
    'authority': 'INDEPENDENT_R4_FINAL_FINITE_DISPLAY_REVIEW_NOT_PRODUCTION_ACCEPTANCE',
    'reviewed_at': datetime.now(timezone.utc).isoformat(), 'verify_exit': verify_exit,
    'input_pins_sha256': pins,
    'all_protected_inputs_and_prior_outputs_unchanged': all(sha(p) == pins[str(p.relative_to(SOURCE))] for p in paths),
    'changed_functions_since_R3': [n for n in before if before[n] != after.get(n)],
    'nonrenderer_AST_unchanged': other_ast(old) == other_ast(new),
    'render_cases': len(cases), 'render_failures': sum(not r['ok'] for r in cases),
    'max_rendered_characters': max((r['characters'] for r in cases if r['ok']), default=0),
    'detail_boundary_checks': marker_results, 'cases': cases,
}
checks = ['bounded', 'six_headings', 'input_unchanged', 'front_facts_same_as_R1_except_headings',
          'current_observed_at_retained', 'seven_dimensions_order_retained', 'account_and_final_acceptance_remain_unknown',
          'complete_json_entry_retained', 'displayed_economic_numbers_exact', 'batch_five_numbers_exact',
          'pause_conditions_still_displayed', 'unlock_conditions_still_displayed']
summary['all_applicable_semantic_checks_pass'] = all(all(row.get(k, True) for k in checks) for row in cases)
summary['finite_review_pass'] = (verify_exit == 0 and summary['render_failures'] == 0
    and summary['all_applicable_semantic_checks_pass'] and all(r['matches_expected'] for r in marker_results)
    and summary['all_protected_inputs_and_prior_outputs_unchanged'] and summary['nonrenderer_AST_unchanged'])
(RAW / 'results.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
print(json.dumps({k: v for k, v in summary.items() if k not in ('cases', 'input_pins_sha256')}, ensure_ascii=False, indent=2))
