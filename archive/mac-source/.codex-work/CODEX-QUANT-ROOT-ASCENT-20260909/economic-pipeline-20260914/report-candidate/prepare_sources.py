"""Copy only already-fetched report sources into this isolated Builder face."""
import hashlib
import json
from pathlib import Path
import shutil

B = Path(__file__).resolve().parent
N = B.parent


def main():
    row = json.loads((N/'delivery-code.json').read_bytes())[0]
    raw = row['text'].encode()
    remote = N/'audit-report/remote/10_scripts'
    assert row['path'] == '/opt/quant-fabric/10_scripts/operating_report.py'
    assert raw == (remote/'operating_report.py').read_bytes()
    for kind in ('preimage','candidate'):
        path = B/kind/'10_scripts/operating_report.py'
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open('xb') as handle:
            handle.write(raw)
    sources = {}
    for name in ('reporting_snapshot.py','reporting_dimensions.py','daily_report.sh','daily_report_v6.py'):
        path = B/'dependencies/10_scripts'/name
        path.parent.mkdir(parents=True, exist_ok=True)
        assert not path.exists()
        shutil.copyfile(remote/name, path)
        sources[name] = hashlib.sha256(path.read_bytes()).hexdigest()
    receipt = {'operating_report.py':hashlib.sha256(raw).hexdigest(), 'unchanged_dependencies':sources,
               'remote_execution':False, 'independent_acceptance':False}
    with (B/'source-receipt.json').open('x') as handle:
        json.dump(receipt,handle,indent=2)
    print(json.dumps(receipt))


if __name__ == '__main__':
    main()
