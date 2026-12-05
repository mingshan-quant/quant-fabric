from pathlib import Path
import runpy
runpy.run_path('tests/evidence/r297/R297_BUILD.py')
p=Path('executor/r297_candidate.py');s=p.read_text()
needle="            key = (intent['pair'], intent['boundary'])\n            if os.path.lexists(path) or key not in self._claim_priors:"
replace="""            stage_path = self.state_dir / ('closed_history_stage_' + intent['request_id'] + '.json')
            if read_fixed(stage_path, os.geteuid(), 4096) != {'request_id':intent['request_id'],'phase':'NOT_SENT_COMPLETE'}:
                return False
            key = (intent['pair'], intent['boundary'])
            if os.path.lexists(path) or key not in self._claim_priors:"""
assert s.count(needle)==1;s=s.replace(needle,replace)
needle="            marker = self.state_dir / 'closed_history_uncertain.json'\n            try: current = read_fixed(marker, os.geteuid(), 4096)"
replace="""            stage_path = self.state_dir / ('closed_history_stage_' + intent['request_id'] + '.json')
            if read_fixed(stage_path, os.geteuid(), 4096) != {'request_id':intent['request_id'],'phase':'NOT_SENT_COMPLETE'}:
                return False
            marker = self.state_dir / 'closed_history_uncertain.json'
            try: current = read_fixed(marker, os.geteuid(), 4096)"""
assert s.count(needle)==1;s=s.replace(needle,replace)
Path('executor/r300_candidate.py').write_text(s)
