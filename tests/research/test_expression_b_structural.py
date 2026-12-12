"""Syntax fingerprint experiments only; no semantic-equivalence or trade claim."""
import unittest
from producer import expression_b_structural_v1 as B

class Structure(unittest.TestCase):
 def test_comments_and_whitespace_are_normalized(self):
  one=b"if flag:\n    result = 2\nexec('x = 1')\n"
  two=b"# outer comment\nif flag :\n result=2\nexec('x = 1') #comment\n"
  self.assertEqual(B.structure(one),B.structure(two))
 def test_if_value_order_and_embedded_code_change_fingerprint(self):
  original=b"if flag:\n    result = 2\nexec('x = 1')\n"
  for changed in (original.replace(b'if flag',b'if not flag'),original.replace(b'= 2',b'= 3'),original.replace(b'x = 1',b'x = 2'),b"exec('x = 1')\nif flag:\n result = 2\n"):
   with self.subTest(changed=changed):self.assertNotEqual(B.structure(original),B.structure(changed))
 def test_invalid_source_and_unpinned_b_rejected(self):
  for raw in (b'if :',b'\xff',b''):
   with self.subTest(raw=raw),self.assertRaises(ValueError):B.structure(raw)
  with self.assertRaises(ValueError):B.fixed_b(b'print(1)')
