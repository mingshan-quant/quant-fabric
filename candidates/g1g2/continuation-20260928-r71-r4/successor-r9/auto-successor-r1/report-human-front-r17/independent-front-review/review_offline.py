"""Independent, offline display review; all writes confined beside this file."""
import ast
import contextlib
import copy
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
REPLAY = OUT / 'offline-replay'
sys.dont_write_bytecode = True


def guard(event, args):
    if event.startswith('socket.') or event in ('subprocess.Popen', 'os.system', 'os.exec', 'os.posix_spawn'):
        raise RuntimeError('OFFLINE_REVIEW_FORBIDS_EXTERNAL_EXECUTION: ' + event)
    if event == 'open' and isinstance(args[0], (str, bytes, os.PathLike)):
        path = Path(os.fsdecode(args[0])).resolve()
        mode, flags = args[1:3]
        writing = (mode and any(c in mode for c in 'wax+')) or flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC)
        if writing and not path.is_relative_to(OUT):
            raise RuntimeError('WRITE_OUTSIDE_REVIEW: ' + str(path))
        if path.is_relative_to(Path('/opt/quant-fabric')):
            raise OSError('PRODUCTION_READ_FORBIDDEN')
    if event == 'os.mkdir' and not Path(args[0]).resolve().is_relative_to(OUT):
        raise RuntimeError('MKDIR_OUTSIDE_REVIEW')


sys.addaudithook(guard)
FILES = [
    'verify_candidate.py', 'test_human_front.py', 'human-front-r17.patch', 'HANDOFF.md',
    'candidate/10_scripts/operating_report.py',
    'preimage/10_scripts/operating_report.py',
    'preimage/10_scripts/reporting_dimensions.py',
    'preimage/10_scripts/reporting_snapshot.py', 'preimage/test_reporting.py',
    'preimage/04_reports/0001.json', 'preimage/04_reports/0001.md',
]


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


pins = {name: digest(SOURCE / name) for name in FILES}
for name in FILES:
    target = REPLAY / name
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(SOURCE / name, target)
sys.path.insert(0, str(REPLAY))
sys.argv = [str(REPLAY / 'verify_candidate.py')]
stream = io.StringIO()
with contextlib.redirect_stdout(stream), contextlib.redirect_stderr(stream):
    try:
        runpy.run_path(str(REPLAY / 'verify_candidate.py'), run_name='__main__')
    except SystemExit as exc:
        verify_exit = exc.code
(OUT / 'verify-raw.txt').write_text(stream.getvalue(), encoding='utf-8')
R = sys.modules['operating_report']
spec = importlib.util.spec_from_file_location('independent_preimage', REPLAY / 'preimage/10_scripts/operating_report.py')
OLD = importlib.util.module_from_spec(spec)
spec.loader.exec_module(OLD)
original = json.loads((REPLAY / 'preimage/04_reports/0001.json').read_bytes())
cases = []


def measure(name, data):
    row = {'case': name, 'candidate': {}, 'preimage': {}}
    for label, module in [('candidate', R), ('preimage', OLD)]:
        overflow = {}

        def trace(frame, event, arg):
            if event == 'exception' and frame.f_code.co_name == '_compact_operating_markdown':
                value = frame.f_locals.get('result')
                if isinstance(value, str):
                    overflow['text'] = value
            return trace

        try:
            sys.settrace(trace)
            with patch.object(module, '_publication_status_line', return_value='- HISTORICAL_PUBLICATION_NOT_LIVE'):
                rendered = module.render_markdown(copy.deepcopy(data))
            row[label] = {'ok': True, 'characters': len(rendered), 'sha256': hashlib.sha256(rendered.encode()).hexdigest()}
            (OUT / (name + '-' + label + '.md')).write_text(rendered, encoding='utf-8')
        except Exception as exc:
            row[label] = {'ok': False, 'error': type(exc).__name__ + ': ' + str(exc)}
            (OUT / (name + '-' + label + '-exception.txt')).write_text(traceback.format_exc(), encoding='utf-8')
            if overflow:
                row[label]['attempted_characters'] = len(overflow['text'])
                (OUT / (name + '-' + label + '-overflow.txt')).write_text(overflow['text'], encoding='utf-8')
        finally:
            sys.settrace(None)
    cases.append(row)
    (OUT / (name + '-input.json')).write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


measure('sealed-input', original)
two = copy.deepcopy(original)
second = copy.deepcopy(two['changes'][0])
second['identity'] = {'task_id': 'independent-second-development-run', 'claim_id': 'second-claim', 'run_id': 'second-run'}
second['event_id'] = 'independent-second-run'
second['event_time'] = '2026-09-29T02:00:00+00:00'
second['committed_at'] = second['received_at'] = '2026-09-29T02:01:00+00:00'
two['changes'].append(second)
two['metrics']['economic_runs'].update(value=2, observed_count=2, numerator=2)
measure('two-results', two)
bounded = copy.deepcopy(two)
supply = bounded['current_state']['research_supply']
supply['reopen_if'] = ['same-contract repair receipt verified before a new admission', 'same task identity and result hash joined to independent evidence']
supply['blocker'] = {
    'cause': '同合同修复尚未完成；负开发结果没有独立回归，尚不能新开同范围经济任务。' * 4,
    'unlock_conditions': ['同身份修复与回归证据绑定，未调优后续结果独立审查，不重复登记旧交付。' * 5],
    'receiver': 'existing Hermes governance and observer_candidate_bridge',
}
supply['pause'] = {
    'reason': '等待同合同修复回执，保留原调度责任，不新增预算或研究任务。' * 5,
    'resume_condition': ['修复结果完成独立审查并绑定原任务身份，旧窗补正不计作新执行。' * 5],
    'advances': [{'mode': 'scheduled_tick_natural'}, {'mode': 'agent_manual_ingest', 'task': 'bounded-repair-review'}],
    'counts_dedupe': 'same task + claim + result + evidence hash',
}
measure('two-results-bounded-pause-blocker', bounded)
one = copy.deepcopy(bounded)
one['changes'] = copy.deepcopy(original['changes'])
one['metrics']['economic_runs'] = copy.deepcopy(original['metrics']['economic_runs'])
one['current_state']['research_supply']['reason'] = (
    '同合同修复尚未完成；本窗开发结果为负，未取得独立回归及未调优后续结果，'
    '现有回执只能证明计划接收者名称；需按原任务身份绑定修复、回归、后效和解除条件，'
    '在既有调度下复查，未满足前不新增预算或研究任务。')
measure('one-result-bounded-pause-blocker', one)
for mode in ('missing', 'invalid', 'future', 'naive', 'wrong-task', 'pending'):
    data = copy.deepcopy(original)
    state = data['current_state']
    state['research_supply']['task_id'] = 'bound-task'
    row = {'task_id': 'bound-task', 'status': 'claimed', 'status_at': '2026-09-29T21:59:00Z', 'target_node': 'fixture-receiver'}
    if mode == 'missing':
        row.pop('status_at')
    elif mode == 'invalid':
        row['status_at'] = 'not-a-clock'
    elif mode == 'future':
        row['status_at'] = '2099-01-01T00:00:00Z'
    elif mode == 'naive':
        row['status_at'] = '2026-09-29T21:59:00'
    elif mode == 'wrong-task':
        row['task_id'] = 'different-task'
    elif mode == 'pending':
        row['status'] = 'pending'
    state['active_tasks'] = [row]
    front = '\n'.join(R._owner_first_screen(data))
    cases.append({'case': 'receipt-' + mode, 'actual_receipt_remains_unknown': '实际接收 UNKNOWN' in front})
    (OUT / ('receipt-' + mode + '.txt')).write_text(front + '\n', encoding='utf-8')


def functions(path):
    tree = ast.parse(path.read_bytes())
    return {n.name: ast.dump(n, include_attributes=False) for n in tree.body if isinstance(n, ast.FunctionDef)}


before = functions(SOURCE / 'preimage/10_scripts/operating_report.py')
after = functions(SOURCE / 'candidate/10_scripts/operating_report.py')
changed = [name for name in before if before[name] != after.get(name)]
diff = ''.join(difflib.unified_diff(
    (SOURCE / 'preimage/10_scripts/operating_report.py').read_text().splitlines(True),
    (SOURCE / 'candidate/10_scripts/operating_report.py').read_text().splitlines(True),
    fromfile='a/10_scripts/operating_report.py', tofile='b/10_scripts/operating_report.py'))
live_path = SOURCE / 'evidence/live-current-20261001.py'
live = {'status': 'NOT_AVAILABLE', 'note': 'No SSH or live host check performed by reviewer.'}
if live_path.is_file():
    shutil.copyfile(live_path, OUT / 'live-current-20261001.py')
    live = {
        'sha256': digest(live_path),
        'byte_identical_to_candidate': live_path.read_bytes() == (SOURCE / 'candidate/10_scripts/operating_report.py').read_bytes(),
        'matches_user_reported_hub_hash': digest(live_path) == '0ad85753a443399203e4a2d4a7d6600efbf70f469113d0ad5fc1bcd5692734ca',
        'authority': 'LOCAL_SAVED_SCP_ARTIFACT_BYTE_COMPARISON_NOT_REVIEWER_LIVE_HOST_VERIFICATION',
    }
summary = {
    'authority': 'INDEPENDENT_LIMITED_TECHNICAL_REVIEW_NOT_HERMES_SIGNATURE_OR_DELIVERY_OR_FINAL_ACCEPTANCE',
    'verify_exit': verify_exit,
    'verification': json.loads((REPLAY / 'evidence/VERIFICATION.json').read_bytes()),
    'input_pins_sha256': pins,
    'source_inputs_unchanged': all(digest(SOURCE / name) == value for name, value in pins.items()),
    'changed_existing_functions': changed,
    'added_functions': sorted(set(after) - set(before)),
    'patch_matches_exact_source_diff': diff == (SOURCE / 'human-front-r17.patch').read_text(),
    'saved_live_comparison': live,
    'cases': cases,
}
(OUT / 'review-results.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
print(json.dumps(summary, ensure_ascii=False, indent=2))
