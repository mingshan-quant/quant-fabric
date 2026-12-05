"""Formal field-check routing under a synthetic GitHub response."""
import importlib.util
import unittest
from unittest.mock import patch

from tools import macos_claude_launch as L


class FormalFieldCheck(unittest.TestCase):
    def test_adopted_field_check_reads_formal_repository_with_historical_queue_anchor(self):
        spec = importlib.util.spec_from_file_location("formal_claude_launch", L.__file__)
        formal = importlib.util.module_from_spec(spec)
        with patch.dict(L.os.environ, {"QF_CLAUDE_GITHUB_REPOSITORY": "quant-fabric-labs/quant-fabric"}):
            spec.loader.exec_module(formal)
        queue = {"body": "现役互督入口：https://github.com/aba415319ming/quant-fabric/issues/949"}
        with patch.object(formal, "_json_command", return_value=queue) as command:
            self.assertEqual(formal.current_issue(), 949)
        self.assertIn("repos/quant-fabric-labs/quant-fabric/issues/233", command.call_args.args[0])
        self.assertIn('owner:"quant-fabric-labs"', formal.COMMENT_QUERY)

