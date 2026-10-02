"""Docs-only checks; no project imports, network or production effects."""
from pathlib import Path
import hashlib
import re
import unittest
ROOT = Path(__file__).resolve().parents[1]

class CurrentEntry(unittest.TestCase):
    def test_sop_exact_identity(self):
        raw = (ROOT / 'docs/sop/OPERATING_PROFILE_SOP-2.16.md').read_bytes()
        self.assertEqual(len(raw), 37119)
        self.assertEqual(hashlib.sha256(raw).hexdigest(),
            'f5675939c00903a0c6587a0e1ac1f459d36001d695f5881b67ea0626e93a854e')
    def test_local_links(self):
        for name in ('README.md', 'AGENTS.md', 'docs/OPERATING_BOUNDARIES.md', 'docs/CURRENT_STATE.md'):
            for target in re.findall(r'\[[^\]]+\]\(([^)]+)\)', (ROOT / name).read_text()):
                if '://' in target or target.startswith('#'):
                    continue
                path = ((ROOT / name).parent / target.split('#', 1)[0]).resolve()
                self.assertTrue(path.is_relative_to(ROOT), (name, target))
                self.assertTrue(path.is_file(), (name, target))
    def test_current_homepage(self):
        text = (ROOT / 'README.md').read_text()
        self.assertIn('1400728485', text)
        self.assertNotIn('1400610610', text)
        for phrase in ('G1', 'G2', 'O1', 'SOP-2.16', '当前架构', '当前状态'):
            self.assertIn(phrase, text)
    def test_history_not_permanent(self):
        for name in ('README.md', 'AGENTS.md', 'docs/OPERATING_BOUNDARIES.md'):
            text = (ROOT / name).read_text()
            for phrase in ('历史', '不是永久规则', 'SOP-2.16'):
                self.assertIn(phrase, text)
    def test_no_cloud_or_acceptance_preclaim(self):
        text = (ROOT / 'docs/CURRENT_STATE.md').read_text()
        for phrase in ('Draft', 'UNKNOWN', '未取得task ID', '不声称后台执行', '正式签署', '经济结果尚为0'):
            self.assertIn(phrase, text)
        self.assertIn('290b0b8ac468702343aa8d0246984c8b76ca1c4a', text)
    def test_gates_preserved(self):
        text = (ROOT / 'AGENTS.md').read_text()
        for phrase in ('不自签', '平台拒绝', '不重置', '不复活', '不代写', '不猜',
                '不自行配资本', '冻结研究', '不执行全仓库测试发现', '06:00', '06:05'):
            self.assertIn(phrase, text)

if __name__ == '__main__':
    unittest.main()
