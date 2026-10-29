"""Static regression guard only; never executes PR code or workflow commands."""
import hashlib
import re
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
TARGET = ROOT / '.github/workflows/r53-review-receipt.yml'
# Exact, already reviewed target workflow. Intentional edits need a new high-risk
# review and this regression pin updated together, not a claim of platform trust.
TARGET_SHA256 = '0d01ab443279aca05c58801201dfa7633b6ec2e50cb082457cde466a68308990'

# Exact reviewed control program allowlist: the target may only inspect PR data.
# Unknown commands or inline Python changes require review; no PR code is run.
APPROVED_RUN_BODY = '          set -euo pipefail\n          [[ "$CONTROL_REF" =~ ^[0-9a-f]{40}$ ]]\n          [[ "$CHECKER_SHA" =~ ^[0-9a-f]{64}$ ]]\n          [[ "$EXPECTED_BASE" =~ ^[0-9a-f]{40}$ ]]\n          [[ "$EXPECTED_HEAD" =~ ^[0-9a-f]{40}$ ]]\n          python3 -I -B -S - <<\'PY\'\n          import json, os, urllib.request\n          assert os.environ[\'BASE_REF\'] == \'main\'\n          assert os.environ[\'BASE_REPOSITORY\'] == \'aba415319ming/quant-fabric\'\n          url = \'https://api.github.com/repos/aba415319ming/quant-fabric/git/ref/heads/main\'\n          request = urllib.request.Request(url, headers={\'Authorization\': \'Bearer \' + os.environ[\'GH_READ_TOKEN\'], \'Accept\': \'application/vnd.github+json\'})\n          with urllib.request.urlopen(request, timeout=15) as response:\n              current = json.loads(response.read(65537))\n          assert current[\'object\'][\'sha\'] == os.environ[\'EXPECTED_BASE\'], \'PR_BASE_TIP_CHANGED_REVIEW_REQUIRED\'\n          PY\n          gate="$RUNNER_TEMP/r53-frozen-gate.py"\n          git show "${CONTROL_REF}:tools/r53_review_receipt_gate.py" > "$gate"\n          printf \'%s  %s\\n\' "$CHECKER_SHA" "$gate" | sha256sum --check --strict\n          receipt_dir=$(python3 -I -B -S -c \'import json,os,re,stat; p="docs/ops/r53-review-pointer.json"; fd=os.open(p,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK); s=os.fstat(fd); bad=not(stat.S_ISREG(s.st_mode) and s.st_nlink==1 and s.st_size<=4096); b=os.read(fd,4097) if not bad else b""; os.close(fd); d=json.loads(b); ok=set(d)=={"receipt_dir"} and re.fullmatch("docs/reviews/r53/[a-z0-9][a-z0-9-]{7,63}",d["receipt_dir"]); print(d["receipt_dir"]) if ok else (_ for _ in ()).throw(ValueError("pointer"))\')\n          python3 -I -B -S "$gate" verify --repo "$GITHUB_WORKSPACE" --head "$EXPECTED_HEAD" --expected-base "$EXPECTED_BASE" --receipt-dir "$receipt_dir" --trusted-checker-sha256 "$CHECKER_SHA"\n'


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
        'PR_BASE_TIP_CHANGED_REVIEW_REQUIRED',
        'git show "${CONTROL_REF}:tools/r53_review_receipt_gate.py" > "$gate"',
        "printf '%s  %s\\n' \"$CHECKER_SHA\" \"$gate\" | sha256sum --check --strict",
        'python3 -I -B -S "$gate" verify --repo "$GITHUB_WORKSPACE"',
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
                         (b'sha256sum --check --strict', b'cat'),
                         (b'python3 -I -B -S "$gate"', b'python3 tools/r53_review_receipt_gate.py')):
            self.assertIn(old, raw)
            with self.subTest(change=old), self.assertRaises(ValueError):
                target_contract(raw.replace(old, new))

    def test_entry_runs_gate_workflow_and_board_regressions(self):
        text = (ROOT / '.github/workflows/entry-contract.yml').read_text()
        for path in ('tests/test_r53_review_receipt_gate.py',
                     'tests/test_r53_review_workflow.py',
                     'tests/test_r40_windows_board.py'):
            with self.subTest(path=path):
                self.assertIn("      - '" + path + "'", text)
                self.assertTrue(('python3 -I -B -S ' + path + ' -v') in text
                                or ('python3 -I -B ' + path + ' -v') in text)


if __name__ == '__main__':
    unittest.main()
