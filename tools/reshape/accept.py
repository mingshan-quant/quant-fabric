"""Snapshot once, then check independent invariants. Never mutates GitHub or a live node."""
import argparse
import base64
import datetime as dt
import hashlib
import json
from pathlib import Path
import re
import subprocess

REPO = 'quant-fabric-labs/quant-fabric'
NUMBER = 1400728485
BOT = 'qf-main[bot]'
JST = dt.timezone(dt.timedelta(hours=9))
NOTICE = '重塑期：除 qf-main 外各席不推分支、不开 PR、不发评论，至 docs/RESHAPE_DONE.md 标完成；重塑指令点名的验收动作除外'
ASSIGNMENT = '重塑期本机和云端各施工席按 docs/RESHAPE_DONE.md 分工，用本人已核身份推自己的分支、开 PR。仅改本人写域，必检全绿后仅 qf-main 合入。'


def verify(cond, what):
    if not cond:
        raise ValueError(what)
    print("PASS", what, flush=True)


def data(path):
    return json.loads(path.read_bytes())


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def api(path):
    return json.loads(subprocess.check_output(['gh', 'api', 'repos/' + REPO + path], timeout=60))


def snapshot(root):
    names = ['baseline.json', 'triage.csv', 'raw/pin.json', 'raw/repo.json', 'raw/branches.json',
             'raw/pulls.json', 'raw/issues.json', 'raw/hub-main.json', 'raw/hub-independent.json',
             'raw/pause.json', 'zero2/first', 'zero2/original', 'zero2/AGENTS.md',
             'zero2/heads', 'zero2/extra-receipts', 'zero2/writers-source-1304']
    baseline = data(root / 'baseline.json')
    verify(baseline['triage_sha256'] == sha(root / 'triage.csv'), 'original triage hash')
    verify(baseline['main'] == data(root / 'raw/pin.json')[0], 'original pin')
    with (root / 'zero2/snapshot.json').open('x') as out:
        json.dump({name: sha(root / name) for name in names}, out, indent=2)


def frozen(root):
    pins = data(root / 'zero2/snapshot.json')
    verify(all(k in pins for k in ('triage.csv', 'baseline.json', 'raw/pin.json')) and
           all(sha(root / k) == v for k, v in pins.items()), 'snapshot immutable')
    source = (root / 'zero2/original').read_bytes()
    verify((root / 'zero2/AGENTS.md').read_bytes() == (NOTICE + '\n').encode() + source,
           'exactly one new first line')


def loaded(root):
    evidence = data(root / 'review/reshape-live-bound/result.json')
    digest, name = (root / 'zero2/check-main').read_text().split()
    receipt, second = evidence['result'].splitlines()
    other, witness = second.split()
    verify(receipt == 'GO' and evidence['calls'] == [['Bash', True]] and evidence['denied'] == 0
           and evidence['rc'] == 0 and not evidence['error'] and name != witness
           and name.startswith('zero2/main-') and witness.startswith('zero2/witness-')
           and not (root / name).samefile(root / witness)
           and digest == other == sha(root / name) == sha(root / witness), 'two independent Hub reads')
    s = data(root / name)
    verify(sha(Path(__file__).with_name('hub_inventory.py')) == (root / 'zero2/program').read_text().strip()
           and s['ordinary'] > 0 and re.fullmatch('[a-f0-9]{64}', s['loaded_sha256'])
           and s['beyond'] == s['beyond_live'] + s['beyond_test'] + s['beyond_unknown'],
           'bound inventory, loaded engine and successor census')
    expiry = dt.datetime.fromisoformat(s['first_expiry']).astimezone(JST)
    print('JST first expiry', expiry.isoformat(), 'revision', s['revision'], 'eligible upper bound',
          s['possible_prepared'], 'receipts', digest)
    verify(dt.datetime.now(JST) < expiry, 'inventory still in term, renew or record interruption before expiry')


def remote():
    meta = api('')
    verify((meta['id'], meta['full_name'], meta['default_branch'], meta['visibility']) ==
           (NUMBER, REPO, 'main', 'public'), 'GitHub repository')
    pin = api('/git/ref/heads/main')['object']['sha']
    verify(re.fullmatch('[a-f0-9]{40}', pin), 'main ' + pin)
    return pin


def freeze_receipt(pin):
    manual = api('/contents/AGENTS.md?ref=' + pin)
    verify(base64.b64decode(manual['content']).splitlines()[0] == ASSIGNMENT.encode(),
           'Main alone integrates assigned PRs')
    # Keep the original freeze evidence independently of the active division of work.
    record = api('/contents/docs/RESHAPE_DONE.md?ref=' + pin)
    text = base64.b64decode(record['content']).decode()
    verify(all(t in text for t in ('关闭 #1417', '5860980180', '云端 Codex', '云端 Claude Code')),
           'red PR receipt and role assignments')
    for row in api('/commits?sha=' + pin + '&path=AGENTS.md&per_page=100'):
        change = api('/commits/' + row['sha'])
        if not any('+' + NOTICE in f.get('patch', '').splitlines() for f in change['files']):
            continue
        prs = api('/commits/' + row['sha'] + '/pulls')
        for item in prs:
            if item['base']['ref'] != 'main' or item.get('merge_commit_sha') != row['sha']:
                continue
            pr = api('/pulls/' + str(item['number']))
            verify(pr['merged'] and pr['user']['login'] == BOT and pr['merged_by']['login'] == BOT
                   and pr['changed_files'] == pr['additions'] == 1 and pr['deletions'] == 0,
                   'qf-main freeze PR ' + pr['html_url'])
            runs = api('/actions/runs?event=pull_request&head_sha=' + pr['head']['sha'])['workflow_runs']
            for workflow in ('baseline-gate', 'money-path-tests'):
                attempts = [r for r in runs if r['name'] == workflow and r['head_sha'] == pr['head']['sha']]
                latest = max(attempts, key=lambda r: r['id'], default={})
                verify(latest.get('conclusion') == 'success', workflow + ' ' + latest.get('html_url', 'UNKNOWN'))
            return
    raise ValueError('no verified freeze PR')


def check_rules(rules, required):
    enabled = [r for r in rules if r['enforcement'] == 'active' and r['target'] == 'branch']
    restricted, = [r for r in enabled if r['id'] == 29616557]
    green, = [r for r in enabled if r['name'] == 'main 必绿']
    for r in (restricted, green):
        cond = r['conditions']['ref_name']
        verify(cond['include'] == ['refs/heads/main'] and not cond['exclude'], 'only main ' + r['name'])
    verify(restricted['rules'] == [{'type': 'update'}] and restricted['bypass_actors'] == [
        {'actor_id': 6069464, 'actor_type': 'Integration', 'bypass_mode': 'pull_request'}],
        'only qf-main via PR')
    verify(not green['bypass_actors'], 'no bypass on required checks')
    policy = {r['type']: r.get('parameters', {}) for r in green['rules']}
    verify('pull_request' in policy, 'PR required')
    if 'merge_queue' in policy:
        queue = policy['merge_queue']
        verify(queue['grouping_strategy'] == 'ALLGREEN' and queue['merge_method'] == 'SQUASH',
               'all queued revisions must be green before squash')
    else:
        verify(policy['required_status_checks']['strict_required_status_checks_policy'],
               'require an up-to-date branch while the queue is inactive')
    checks = policy['required_status_checks']['required_status_checks']
    verify(set(required) <= {r['context'] for r in checks if r.get('integration_id') == 15368},
           'required GitHub Actions checks')


def check_owner(root, restricted):
    # Capture the owner's readback just once, before switching local git and gh to per-seat identities.
    actor = data(root / 'baseline.json')['gh'][1]
    path = root / 'A/owner-readback.json'
    identity = (restricted['id'], restricted['updated_at'])
    if path.exists():
        receipt = data(path)
        verify((receipt['id'], receipt['updated_at']) == identity and receipt['actor_id'] == actor
               and receipt['current_user_can_bypass'] == 'never', 'owner receipt for this revision')
        return
    current = int(subprocess.check_output(['gh', 'api', 'user', '--jq', '.id'], timeout=60))
    verify(current == actor and restricted.get('current_user_can_bypass') == 'never',
           'original shared user cannot bypass')
    with path.open('x') as out:
        json.dump(dict(id=identity[0], updated_at=identity[1], actor_id=current,
                       current_user_can_bypass=restricted['current_user_can_bypass']), out)


def check_rejection(root, required):
    refusal = data(root / 'A/refusal.json')
    # A stale head or a draft can independently prevent merging a red PR.
    verify(refusal['actor'] == BOT and refusal['http'] in (403, 405)
           and refusal['type'] == 'required_check_failed' and refusal['blocked_check'] in required,
           'required check rejected merge')
    suite = api('/rulesets/rule-suites/' + str(int(refusal['rule_suite'])))
    verify(suite['actor_name'] == BOT and suite['result'] == 'fail' and
           suite['repository_id'] == NUMBER and suite['ref'] == 'refs/heads/main' and
           suite['before_sha'] == refusal['base'] and
           any(r['enforcement'] == 'active' and r['result'] == 'fail' and
               r['rule_type'] == 'required_status_checks' for r in suite['rule_evaluations']),
           'GitHub evaluated the mandatory checks and rejected the update')
    pr = api('/pulls/' + str(int(refusal['pr'])))
    verify(not pr['merged'] and not pr['draft'] and pr['base']['ref'] == 'main' and
           pr['base']['sha'] == refusal['base'] and pr['head']['sha'] == refusal['sha'] and
           pr['user']['login'] == BOT, 'refusal bound to unmerged PR and both commits')
    checks = api('/commits/' + refusal['sha'] + '/check-runs')['check_runs']
    verify(any(c['id'] == refusal['check_id'] and c['head_sha'] == refusal['sha']
               and c['name'] == refusal['blocked_check'] and c['conclusion'] == 'failure'
               and c['app']['id'] == 15368 for c in checks), 'actual red control')


def check_seats(root):
    draft = None
    for login in ('qf-main', 'qfl-mini-ant-dev', 'qfl-mini-oai-dev'):
        seat = data(root / 'A' / (login + '.json'))
        verify(seat['repos'] == [NUMBER] and seat['stale_entry_count'] == 0, login + ' scope and active entries')
        if draft is None:
            draft = int(seat['pr'])
            pr = api('/pulls/' + str(draft))
            verify(pr['user']['login'] == BOT and pr['state'] == 'closed' and pr['draft']
                   and not pr['merged'] and pr['base']['repo']['id'] == pr['head']['repo']['id'] == NUMBER,
                   'closed Main identity draft')
        comment = api('/issues/comments/' + str(int(seat['comment_id'])))
        verify(int(seat['pr']) == draft and comment['user']['login'] == login + '[bot]'
               and comment['issue_url'] == f'https://api.github.com/repos/{REPO}/issues/{draft}',
               login + ' comment on that draft')


def rules(root, through):
    required = {'layout', 'fast-tests', 'money-path'}
    ids = [r['id'] for r in api('/rulesets?per_page=100') if r['source'] == REPO]
    rules = [api('/rulesets/' + str(i)) for i in ids]
    verify(any(r['name'] == 'main 必绿' for r in rules), 'independent required-check ruleset')
    check_rules(rules, required)
    restricted, = [r for r in rules if r['id'] == 29616557]
    check_owner(root, restricted)
    green, = [r for r in rules if r['name'] == 'main 必绿' and r['enforcement'] == 'active']
    applied = api('/rules/branches/main')
    effective = {(r['ruleset_id'], r['type']) for r in applied}
    verify((restricted['id'], 'update') in effective and (green['id'], 'pull_request') in effective
           and {r['ruleset_id'] for r in applied if r['type'] == 'merge_queue'} ==
           ({green['id']} if any(r['type'] == 'merge_queue' for r in green['rules']) else set()),
           'effective PR, update and queue rules on main')
    actual = {c['context'] for r in applied
              if r['type'] == 'required_status_checks' and r['ruleset_id'] == green['id']
              for c in r['parameters']['required_status_checks'] if c.get('integration_id') == 15368}
    verify(required <= actual, 'all three checks effective on main')
    check_rejection(root, required)
    check_seats(root)
    if through in 'DEFG7':
        raise ValueError('D matrix receipts required')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('kind', choices=('snapshot', 'invariant'))
    parser.add_argument('step', choices=('0', 'A', 'B'))
    parser.add_argument('--evidence', type=Path, required=True)
    parser.add_argument('--through', choices=list('ABCDEFG7'))
    args = parser.parse_args()
    root = args.evidence.resolve(strict=True)
    if args.kind == 'snapshot' and args.step == '0':
        return snapshot(root)
    if args.kind != 'invariant':
        parser.error('only step zero takes an initial snapshot')
    if args.step == '0':
        frozen(root)
        loaded(root)
        pin = remote()
        freeze_receipt(pin)
        verify(api('/git/ref/heads/main')['object']['sha'] == pin, 'same main at finish')
    elif args.step == 'A':
        remote()
        rules(root, args.through or 'A')
    else:
        raise ValueError('B requires a frozen judge, raw decisions and verified downstream receipts')


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as exc:
        raise SystemExit('BLOCKED ' + str(exc))
