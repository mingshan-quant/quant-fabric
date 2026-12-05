from pathlib import Path
src=Path('executor/account_native_ordinary.py').read_text()
src='class DefinitelyNotSent(Exception):\n    pass\n\n'+src
needle='    @contextmanager\n    def _request_lease(self):'
assert src.count(needle)==1
methods='''    def _write_not_sent_proof(self, intent):
        if self.state_dir is None:
            return False
        try:
            path = self.state_dir / 'closed_history_not_sent.json'
            key = (intent['pair'], intent['boundary'])
            if os.path.lexists(path) or key not in self._claim_priors:
                return False
            if read_fixed(self.state_dir / 'closed_history_uncertain.json', os.geteuid(), 4096) != intent:
                return False
            claim_path = self.state_dir / ('closed_history_attempt_' + h(intent['pair']) + '.json')
            if read_fixed(claim_path, os.geteuid(), 4096) != {'pair':intent['pair'],'boundary':intent['boundary']}:
                return False
            proof = {'intent':intent, 'intent_sha256':h(intent), 'prior':self._claim_priors[key]}
            atomic_bytes(path, encoded(proof).encode(), maximum=8192)
            return True
        except Exception:
            return False

    def _recover_not_sent_proof(self):
        if self.state_dir is None:
            return False
        path = self.state_dir / 'closed_history_not_sent.json'
        if not os.path.lexists(path):
            return True
        try:
            proof = read_fixed(path, os.geteuid(), 8192)
            if type(proof) is not dict or set(proof) != {'intent','intent_sha256','prior'}:
                return False
            intent, prior = proof['intent'], proof['prior']
            if (type(intent) is not dict or set(intent) != {'pair','boundary','revision_sha256','required','since','request_id'}
                    or proof['intent_sha256'] != h(intent) or intent['pair'] not in self.markets
                    or type(intent['boundary']) is not int or intent['boundary'] <= 0 or intent['boundary'] % 3600000
                    or type(intent['request_id']) is not str or not re.fullmatch('[0-9a-f]{32}',intent['request_id'])
                    or (prior is not None and (type(prior) is not dict or set(prior) != {'pair','boundary'}
                        or prior['pair'] != intent['pair'] or type(prior['boundary']) is not int
                        or prior['boundary'] <= 0 or prior['boundary'] % 3600000 or prior['boundary'] >= intent['boundary']))):
                return False
            marker = self.state_dir / 'closed_history_uncertain.json'
            try: current = read_fixed(marker, os.geteuid(), 4096)
            except FileNotFoundError: current = None
            if current is not None and current != intent:
                return False
            claim_path = self.state_dir / ('closed_history_attempt_' + h(intent['pair']) + '.json')
            try: claim = read_fixed(claim_path, os.geteuid(), 4096)
            except FileNotFoundError: claim = None
            expected = {'pair':intent['pair'], 'boundary':intent['boundary']}
            if claim == expected and current == intent:
                if prior is None:
                    claim_path.unlink()
                    fd = os.open(self.state_dir, os.O_RDONLY | getattr(os, 'O_DIRECTORY', 0))
                    try: os.fsync(fd)
                    finally: os.close(fd)
                else:
                    atomic_bytes(claim_path, encoded(prior).encode(), maximum=4096)
            elif claim != prior:
                return False
            if current is not None and not self._finish_uncertain(intent):
                return False
            path.unlink()
            fd = os.open(self.state_dir, os.O_RDONLY | getattr(os, 'O_DIRECTORY', 0))
            try: os.fsync(fd)
            finally: os.close(fd)
            return True
        except Exception:
            return False

'''
src=src.replace(needle,methods+needle)
needle="        if os.path.lexists(self.state_dir / 'closed_history_uncertain.json'):\n            return True"
assert src.count(needle)==1
src=src.replace(needle,"        if os.path.lexists(self.state_dir / 'closed_history_not_sent.json'):\n            return True\n"+needle)
needle="            path = self.state_dir / 'closed_history_uncertain.json'\n            if os.path.lexists(path):\n                intent = read_fixed(path, os.geteuid(), 4096)"
assert src.count(needle)==1
src=src.replace(needle,"            if os.path.lexists(self.state_dir / 'closed_history_not_sent.json'):\n                return {'state':'STATUS_UNAVAILABLE'}\n"+needle)
needle="        self._recover_uncertain_guard()\n        self._recover_uncertain_page()\n        self.restore(boundary)"
assert src.count(needle)==1
src=src.replace(needle,"        if not self._recover_not_sent_proof():\n            return\n"+needle)
needle="                self._claim_priors.pop((pair, boundary), None)\n                raw = self.fetch(symbol,since,self.limit)"
assert src.count(needle)==1
src=src.replace(needle,"                raw = self.fetch(symbol,since,self.limit)\n                self._claim_priors.pop((pair, boundary), None)")
needle="            except Exception as exc:\n                from urllib.error import HTTPError\n"
assert src.count(needle)==1
src=src.replace(needle,"""            except Exception as exc:
                if isinstance(exc, DefinitelyNotSent):
                    if self._write_not_sent_proof(intent) and self._recover_not_sent_proof():
                        with self._lock:
                            self._attempted.pop(key, None)
                    self._claim_priors.pop((pair, boundary), None)
                    break
                self._claim_priors.pop((pair, boundary), None)
                from urllib.error import HTTPError
""")
Path('executor/r297_candidate.py').write_text(src)
