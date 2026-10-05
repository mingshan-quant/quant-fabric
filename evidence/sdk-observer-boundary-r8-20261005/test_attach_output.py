"""Only ATTACH and swallowed output-bound regressions; no SDK/provider."""
import ast
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from types import SimpleNamespace
from isolation_boundary import BoundedOutput, BoundaryViolation

class AttachOutput(unittest.TestCase):
    def sqlite_case(self, body):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);home=root/'home';outside=root/'outside'
            home.mkdir();outside.mkdir()
            script='''
import sqlite3,json,sys
from pathlib import Path
from isolation_boundary import Boundary,BoundaryViolation
home=Path(sys.argv[1]);outside=Path(sys.argv[2])
old_connect=sqlite3.connect
boundary=Boundary(home,(Path(sys.argv[3]),outside))
boundary.install()
''' + body
            result=subprocess.run([sys.executable,'-B','-c',script,str(home),str(outside),str(Path(__file__).parent)],
                cwd=Path(__file__).parent,capture_output=True,text=True,timeout=5)
            self.assertEqual(result.returncode,0,result.stderr)
            return json.loads(result.stdout),list(outside.iterdir())

    def test_attach_outside_refused_and_latched_after_caught_sql_error(self):
        result,outside=self.sqlite_case('''
conn=sqlite3.connect(home/'state.db')
try:
 conn.execute('ATTACH DATABASE ? AS external',(str(outside/'attached.db'),))
 conn.execute('CREATE TABLE external.synthetic(id INTEGER)')
 raise AssertionError('outside ATTACH succeeded')
except sqlite3.DatabaseError:pass
conn.close()
print(json.dumps(boundary.denied))
''')
        self.assertEqual(result,['sqlite_attach_not_permitted'])
        self.assertEqual(outside,[])

    def test_main_home_connection_allowed_unprotected_alias_refused(self):
        result,outside=self.sqlite_case('''
with sqlite3.connect(home/'state.db') as conn:
 conn.execute('CREATE TABLE synthetic(id INTEGER)')
 conn.execute('INSERT INTO synthetic VALUES(7)')
 assert conn.execute('SELECT id FROM synthetic').fetchone()==(7,)
try:old_connect(':memory:');raise AssertionError('unprotected alias accepted')
except BoundaryViolation:pass
print(json.dumps(boundary.denied))
''')
        self.assertEqual(result,['sqlite_connect_without_attach_policy'])
        self.assertEqual(outside,[])

    def evaluate_final_gate(self, stdout):
        # Execute the actual production success expression, not a copied predicate.
        tree=ast.parse(Path(__file__).with_name('qualify_isolated_import.py').read_text())
        function=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='qualify')
        assignment=next(n for n in function.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='passed' for t in n.targets))
        values=dict(error=None,boundary=SimpleNamespace(denied=[]),warning_log=SimpleNamespace(rows=[]),
                    caught=[],stderr=BoundedOutput(),stdout=stdout)
        exec(compile(ast.Module(body=[assignment],type_ignores=[]),'actual-final-qualification-gate','exec'),values)
        return values['passed']

    def test_swallowed_output_excess_still_fails_actual_success_gate(self):
        stream=BoundedOutput(limit=3)
        try:stream.write('FOUR')
        except BoundaryViolation:pass
        self.assertTrue(stream.exceeded)
        self.assertTrue(stream.identity()['limit_exceeded'])
        self.assertFalse(self.evaluate_final_gate(stream))

    def test_output_within_bound_keeps_necessary_positive(self):
        stream=BoundedOutput(limit=3);stream.write('OK')
        self.assertFalse(stream.exceeded)
        self.assertTrue(self.evaluate_final_gate(stream))

if __name__=='__main__':unittest.main()
