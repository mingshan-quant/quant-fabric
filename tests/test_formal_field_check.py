"""Formal field-check routing under a synthetic GitHub response."""
import importlib.util
import unittest
from unittest.mock import patch

from tools import macos_claude_launch as L


class FormalFieldCheck(unittest.TestCase):
    def test_adopted_field_check_finds_the_loop_status_issue_in_the_formal_repository(self):
        spec = importlib.util.spec_from_file_location("formal_claude_launch", L.__file__)
        formal = importlib.util.module_from_spec(spec)
        with patch.dict(L.os.environ, {"QF_CLAUDE_GITHUB_REPOSITORY": "quant-fabric-labs/quant-fabric"}):
            spec.loader.exec_module(formal)
        queue = [[{"number": 949}]]
        with patch.object(formal, "_json_command", return_value=queue) as command:
            self.assertEqual(formal.current_issue(), 949)
        self.assertIn("repos/quant-fabric-labs/quant-fabric/issues?labels=loop-status&state=open&per_page=100", command.call_args.args[0])
        self.assertIn('owner:"quant-fabric-labs"', formal.COMMENT_QUERY)

