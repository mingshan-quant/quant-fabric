"""tools/loop/scan.sh must fail closed unless exactly one open loop-status issue exists."""
import json
import pathlib
import subprocess
import unittest

ROOT = next(path for path in pathlib.Path(__file__).resolve().parents if (path / 'AGENTS.md').is_file())
# New layout first, then the old-layout compatibility view (#1220).
INSTALL = next(ROOT / name for name in ('docs/CONTINUOUS_LOOP_INSTALL.md', 'tools/loop/INSTALL.md')
               if (ROOT / name).is_file())


class Scan(unittest.TestCase):
    """tools/loop/scan.sh with a stub gh: it must fail closed unless exactly one open
    loop-status issue exists (same rule as the launcher's current_issue)."""

    def _scan(self, issues):
        import json, os, tempfile
        d = pathlib.Path(tempfile.mkdtemp())
        (d / 'issues.json').write_text(json.dumps(issues))
        stub = d / 'gh'
        stub.write_text(f'''#!/usr/bin/env bash
args="$*"; q=""
while [ $# -gt 0 ]; do [ "$1" = --jq ] && q="$2"; shift; done
case "$args" in
  *loop-status*) f={d}/issues.json ;;
  *pulls*) exit 0 ;;
  *) echo "[]"; exit 0 ;;
esac
if [ -n "$q" ]; then jq -r "$q" "$f"; else cat "$f"; fi
''')
        stub.chmod(0o755)
        env = dict(os.environ, PATH=f'{d}:{os.environ["PATH"]}', GITHUB_REPOSITORY='o/r')
        return subprocess.run(['bash', str(ROOT / 'tools/loop/scan.sh')], env=env, capture_output=True, text=True)

    def test_one_status_issue_scans(self):
        r = self._scan([{"number": 949, 'labels': [{'name': 'loop-status'}]}])
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout), {'include': []})

    def test_two_status_issues_fail_closed(self):
        r = self._scan([{'number': 1300, 'labels': [{'name': 'loop-status'}, {'name': 'quota:codex'}]},
                        {'number': 949, 'labels': [{'name': 'loop-status'}]}])
        self.assertNotEqual(r.returncode, 0)
        self.assertNotIn('include', r.stdout)

    def test_no_status_issue_fails_closed(self):
        self.assertNotEqual(self._scan([]).returncode, 0)

    def test_install_reuses_the_unique_issue(self):
        text = INSTALL.read_text(encoding='utf-8')
        self.assertIn('复用当前唯一 open 的 `loop-status` 议题', text)
        self.assertNotIn('开一个议题，打标签 `loop-status`', text)
