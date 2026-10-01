import copy
import json
from pathlib import Path
import unittest
from assess import assess

ROOT=Path(__file__).resolve().parent
PROOF=json.loads((ROOT/'signed-readonly-result.json').read_text())
CONFIGS=json.loads((ROOT/'fresh-inspection.json').read_text())['configs']


class BoundedProofTests(unittest.TestCase):
    def test_actual_evidence_no_permission_promotion(self):
        result=assess(PROOF,CONFIGS)
        self.assertTrue(result['authenticated_read_proven'])
        self.assertFalse(result['ready_for_trading'])
        self.assertFalse(result['api_key_trade_permission_proven'])
        self.assertEqual(len(result['isolated_config_incompatibility_paths']),3)

    def test_retries_rejected(self):
        p=copy.deepcopy(PROOF);p['result']['counts']['/fapi/v1/accountConfig']=2
        with self.assertRaises(ValueError):assess(p,CONFIGS)

    def test_boolean_count_rejected(self):
        p=copy.deepcopy(PROOF);p['result']['counts']['/fapi/v1/time']=True
        with self.assertRaises(ValueError):assess(p,CONFIGS)

    def test_mutating_method_rejected(self):
        p=copy.deepcopy(PROOF);p['result']['requests'][1]['method']='POST'
        with self.assertRaises(ValueError):assess(p,CONFIGS)

    def test_redirect_or_failure_rejected(self):
        for field,value in [('redirects_allowed',True),('http_status',418)]:
            p=copy.deepcopy(PROOF);p['result']['requests'][1][field]=value
            with self.assertRaises(ValueError):assess(p,CONFIGS)

    def test_missing_account_mode_rejected(self):
        p=copy.deepcopy(PROOF);p['result']['requests'][1]['account_metadata'].pop('multiAssetsMargin')
        with self.assertRaises(ValueError):assess(p,CONFIGS)


if __name__=='__main__':unittest.main(verbosity=2)
