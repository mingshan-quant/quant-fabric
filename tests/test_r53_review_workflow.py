"""Static regression guard only; never executes PR code or workflow commands."""
import hashlib
import re
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
TARGET = ROOT / '.github/workflows/r53-review-receipt.yml'
# Exact frozen target bytes. The new Owner TEST variable bindings are pending
# Claude; this regression pin asserts neither a review nor runtime acceptance.
TARGET_SHA256 = '0545b264f608a6e451b9608b1c2c53bfd53da55b9045de96645f7ad6af3c50a7'

# Exact reviewed control program allowlist: the target may only inspect PR data.
# Unknown commands or inline Python changes require review; no PR code is run.
APPROVED_RUN_BODY = '          set -euo pipefail\n          [[ "$CONTROL_REF" =~ ^[0-9a-f]{40}$ ]]\n          [[ "$CHECKER_SHA" =~ ^[0-9a-f]{64}$ ]]\n          [[ "$EXPECTED_BASE" =~ ^[0-9a-f]{40}$ ]]\n          [[ "$EXPECTED_HEAD" =~ ^[0-9a-f]{40}$ ]]\n          python3 -I -B -S - <<\'PY\'\n          import json, os, urllib.request\n          assert os.environ[\'BASE_REF\'] == \'main\'\n          assert os.environ[\'BASE_REPOSITORY\'] == \'aba415319ming/quant-fabric\'\n          url = \'https://api.github.com/repos/aba415319ming/quant-fabric/git/ref/heads/main\'\n          request = urllib.request.Request(url, headers={\'Authorization\': \'Bearer \' + os.environ[\'GH_READ_TOKEN\'], \'Accept\': \'application/vnd.github+json\'})\n          with urllib.request.urlopen(request, timeout=15) as response:\n              current = json.loads(response.read(65537))\n          assert current[\'object\'][\'sha\'] == os.environ[\'EXPECTED_BASE\'], \'PR_BASE_TIP_CHANGED_REVIEW_REQUIRED\'\n          PY\n          gate="$RUNNER_TEMP/r53-frozen-gate.py"\n          git show --no-textconv "${CONTROL_REF}:tools/r53_review_receipt_gate.py" > "$gate"\n          printf \'%s  %s\\n\' "$CHECKER_SHA" "$gate" | sha256sum --check --strict\n          python3 -I -B -S "$gate" verify-tiers --repo "$GITHUB_WORKSPACE" --head "$EXPECTED_HEAD" --expected-base "$EXPECTED_BASE" --trusted-checker-sha256 "$CHECKER_SHA"\n'


def target_contract(raw):
    text = raw.decode('utf-8')
    required = (
        '  pull_request_target:\n', '  contents: read\n',
        '          persist-credentials: false\n', '          fetch-depth: 0\n',
        '          submodules: false\n', '          lfs: false\n',
        'CONTROL_REF: ${{ vars.R53_REVIEW_GATE_CONTROL_COMMIT }}',
        'CHECKER_SHA: ${{ vars.R53_REVIEW_GATE_SHA256 }}',
        'EXPECTED_BASE: ${{ github.event.pull_request.base.sha }}',
        'EXPECTED_HEAD: ${{ github.event.pull_request.head.sha }}',
        'R55_TEST_AUTHORIZED_HEAD: ${{ vars.R55_TEST_AUTHORIZED_HEAD }}',
        'R55_TEST_OWNER_AUTHORIZATION_SHA256: ${{ vars.R55_TEST_OWNER_AUTHORIZATION_SHA256 }}',
        'PR_BASE_TIP_CHANGED_REVIEW_REQUIRED',
        'git show --no-textconv "${CONTROL_REF}:tools/r53_review_receipt_gate.py" > "$gate"',
        "printf '%s  %s\\n' \"$CHECKER_SHA\" \"$gate\" | sha256sum --check --strict",
        'python3 -I -B -S "$gate" verify-tiers --repo "$GITHUB_WORKSPACE"',
        '--expected-base "$EXPECTED_BASE"', '--trusted-checker-sha256 "$CHECKER_SHA"',
    )
    if '  pull_request:\n' in text or '  workflow_dispatch:' in text or '  push:' in text:
        raise ValueError('TARGET_TRIGGER_NOT_PRIVILEGED_DATA_ONLY')
    if text.count('          persist-credentials: false\n') != 1 or 'persist-credentials: true' in text:
        raise ValueError('PERSISTED_CREDENTIALS_FORBIDDEN')
    if re.search(r'(?ms)^permissions:\n(.*?)^(?:concurrency|jobs):', text).group(1) != '  contents: read\n':
        raise ValueError('TARGET_PERMISSIONS_NOT_READ_ONLY')
    if any(part not in text for part in required):
        raise ValueError('EXTERNAL_PIN_OR_TARGET_INVARIANT_MISSING')
    # The exact pin also rejects appended steps, local/composite actions, source
    # setup hooks, or new PR-controlled arguments. Checkout is only data input.
    if text.count('      - uses:') != 2 or text.count('        run: |') != 1:
        raise ValueError('FROZEN_TARGET_STEP_SET')
    if text.split('        run: |\n', 1)[1] != APPROVED_RUN_BODY:
        raise ValueError('UNREVIEWED_TARGET_COMMAND_OR_PR_EXECUTION')
    actions = re.findall(r'(?m)^      - uses: (.+)$', text)
    if actions != ['actions/checkout@11bd71901bbe5b1630ceea73d27597364c9af683', 'actions/setup-python@a26af69be951a213d495a4c3e4e4022e16d87065']:
        raise ValueError('UNPINNED_OR_NEW_TARGET_ACTION')
    return True



def entry_contract(raw):
    text=raw.decode('utf-8')
    for path in ('tools/r53_review_receipt_gate.py','tests/test_r53_review_receipt_gate.py','tests/test_r55_review_tiers_a.py','tests/test_r55_owner_test_adoption.py','tests/test_r53_review_render_v2.py','tests/test_r53_review_workflow.py','.github/workflows/r53-review-receipt.yml'):
        if text.count("      - '"+path+"'\n")!=1:raise ValueError('ENTRY_TRIGGER_MISSING_OR_DUPLICATE')
    commands=[line.strip()for line in text.splitlines()]
    for path in ('tests/test_r53_review_receipt_gate.py','tests/test_r55_review_tiers_a.py','tests/test_r55_owner_test_adoption.py','tests/test_r53_review_render_v2.py'):
        for flags in ('-I -B -S','-I -B -O -S'):
            if commands.count('python3 '+flags+' '+path+' -v')!=1:raise ValueError('ENTRY_REAL_NORMAL_O_COMMAND')
    if commands.count('python3 -I -B -S tests/test_r53_review_workflow.py -v')!=1:raise ValueError('ENTRY_WORKFLOW_GUARD_COMMAND')
    if '  contents: read\n'not in text or 'persist-credentials: false'not in text or 'fetch-depth: 0'not in text:raise ValueError('ENTRY_READONLY_HISTORY_CONTRACT')
    return True

class Workflow(unittest.TestCase):
    def test_frozen_target_checks_external_source_and_hash_without_running_pr(self):
        self.assertTrue(target_contract(TARGET.read_bytes()))
        self.assertEqual(hashlib.sha256(TARGET.read_bytes()).hexdigest(), TARGET_SHA256)

    def test_pr_trigger_or_persisted_token_or_write_scope_refused(self):
        raw = TARGET.read_bytes()
        for old, new in ((b'pull_request_target:', b'pull_request:'),
                         (b'persist-credentials: false', b'persist-credentials: true'),
                         (b'contents: read', b'contents: write')):
            self.assertIn(old, raw)
            with self.subTest(change=old), self.assertRaises(ValueError):
                target_contract(raw.replace(old, new))

    def test_extra_pr_source_execution_refused(self):
        raw = TARGET.read_bytes() + b'      - run: python3 tools/r53_review_receipt_gate.py verify\n'
        with self.assertRaises(ValueError):
            target_contract(raw)

    def test_external_pin_cannot_be_replaced_by_pr_head_or_unchecked_source(self):
        raw = TARGET.read_bytes()
        for old, new in ((b'vars.R53_REVIEW_GATE_CONTROL_COMMIT', b'github.event.pull_request.head.sha'),
                         (b'vars.R55_TEST_AUTHORIZED_HEAD', b'github.event.pull_request.head.sha'),
                         (b'vars.R55_TEST_OWNER_AUTHORIZATION_SHA256', b'github.event.pull_request.title'),
                         (b'sha256sum --check --strict', b'cat'),
                         (b'python3 -I -B -S "$gate"', b'python3 tools/r53_review_receipt_gate.py')):
            self.assertIn(old, raw)
            with self.subTest(change=old), self.assertRaises(ValueError):
                target_contract(raw.replace(old, new))

    def test_entry_runs_gate_workflow_and_board_regressions(self):
        self.assertTrue(entry_contract((ROOT / '.github/workflows/entry-contract.yml').read_bytes()))
        text = (ROOT / '.github/workflows/entry-contract.yml').read_text()
        for path in ('tests/test_r53_review_receipt_gate.py',
                     'tests/test_r53_review_workflow.py',
                     'tests/test_r40_windows_board.py'):
            with self.subTest(path=path):
                self.assertIn("      - '" + path + "'", text)
                self.assertTrue(('python3 -I -B -S ' + path + ' -v') in text
                                or ('python3 -I -B ' + path + ' -v') in text)



    def test_new_tier_entry_cannot_revert_or_skip_frozen_pin(self):
        raw=TARGET.read_bytes()
        for old,new in ((b'"$gate" verify-tiers',b'"$gate" verify'),(b'git show --no-textconv',b'git show'),(b'--expected-base "$EXPECTED_BASE"',b'')):
            self.assertIn(old,raw)
            with self.subTest(change=old),self.assertRaises(ValueError):target_contract(raw.replace(old,new))

    def test_entry_new_suite_trigger_and_normal_o_commands_cannot_be_removed(self):
        raw=(ROOT/'.github/workflows/entry-contract.yml').read_bytes()
        for old in (b"      - 'tests/test_r55_review_tiers_a.py'\n",b'python3 -I -B -S tests/test_r55_review_tiers_a.py -v',b'python3 -I -B -O -S tests/test_r55_review_tiers_a.py -v',b"      - 'tests/test_r55_owner_test_adoption.py'\n",b'python3 -I -B -S tests/test_r55_owner_test_adoption.py -v',b'python3 -I -B -O -S tests/test_r55_owner_test_adoption.py -v'):
            self.assertIn(old,raw)
            with self.subTest(change=old),self.assertRaises(ValueError):entry_contract(raw.replace(old,b''))

if __name__ == '__main__':
    unittest.main()
