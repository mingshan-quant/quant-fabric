from pathlib import Path
src=Path('executor/account_native_ordinary.py').read_text()
needle='                self._claim_priors.pop((pair, boundary), None)\n                raw = self.fetch(symbol,since,self.limit)'
assert src.count(needle)==1
src=src.replace(needle,'                raw = self.fetch(symbol,since,self.limit)\n                self._claim_priors.pop((pair, boundary), None)')
needle='            except Exception as exc:\n                from urllib.error import HTTPError\n'
assert src.count(needle)==1
replacement='''            except Exception as exc:
                if isinstance(exc, DefinitelyNotSent):
                    if self._finish_uncertain(intent):
                        self._release_unissued_claim(pair, boundary)
                        with self._lock:
                            self._attempted.pop(key, None)
                    break
                self._claim_priors.pop((pair, boundary), None)
                from urllib.error import HTTPError
'''
src=src.replace(needle,replacement)
# Experiment only; the marker and claim interfaces are the original methods.
src='class DefinitelyNotSent(Exception):\n    pass\n\n'+src
Path('executor/r295_candidate.py').write_text(src)
