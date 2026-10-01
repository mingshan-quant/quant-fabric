"""Five bounded official HTTP reads; append-only local evidence, no Hub access."""
import ast
import base64
import datetime as dt
import hashlib
import json
from pathlib import Path
import urllib.parse
import urllib.request

HERE = Path(__file__).resolve().parent
PRIOR = HERE.parents[1] / 'g1g2-ascent-20260926/upgrade'
API = 'https://api.github.com/repos/NousResearch/hermes-agent'
TARGET = 'f97608f178d1ffeca59860195ab7da295f7c8e5f'
KERNEL_SHA = 'c918f806b7145f37f2bb0daf61e3ce56e9e95379ecd9df5208dc23376a38a057'
FILES = ('pyproject.toml', 'hermes_cli/__init__.py', 'hermes_cli/subcommands/_shared.py',
         'hermes_cli/subcommands/gateway.py', 'gateway/platforms/qqbot/adapter.py',
         'gateway/platforms/qqbot/__init__.py', 'gateway/platforms/qqbot/constants.py',
         'gateway/platforms/qqbot/utils.py', 'tools/process_registry.py',
         'hermes_state_common.py', 'hermes_state_schema.py')


def save(path, raw):
    with path.open('xb') as handle:
        handle.write(raw)


def main():
    run = HERE / ('official-' + dt.datetime.now(dt.timezone.utc).strftime('%Y%m%dT%H%M%SZ'))
    run.mkdir()
    receipts = {}
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    def get(name, suffix):
        url = API + suffix
        req = urllib.request.Request(url, headers={'Accept': 'application/vnd.github+json',
            'User-Agent': 'quant-fabric-bounded-official-review', 'Cache-Control': 'no-cache'})
        with opener.open(req, timeout=20) as response:
            if not response.url.startswith(API + '/'):
                raise ValueError('NONOFFICIAL_REDIRECT')
            raw = response.read(524289)
            if len(raw) > 524288:
                raise ValueError('OFFICIAL_RESPONSE_CAP')
            receipts[name] = {'url': url, 'http_date': response.headers.get('Date'),
                'sha256': hashlib.sha256(raw).hexdigest(), 'bytes': len(raw)}
        save(run / (name + '.json'), raw)
        return json.loads(raw)
    release = get('release', '/releases/latest')
    assert not release['draft'] and not release['prerelease']
    ref = get('ref', '/git/ref/tags/' + urllib.parse.quote(release['tag_name'], safe=''))
    assert ref['object']['type'] == 'tag'
    tag = get('tag', '/git/tags/' + ref['object']['sha'])
    assert tag['object']['type'] == 'commit' and tag['tag'] == release['tag_name']
    commit = get('commit', '/git/commits/' + tag['object']['sha'])
    assert commit['sha'] == tag['object']['sha']
    version = get('version', '/contents/hermes_cli/__init__.py?ref=' + commit['sha'])
    raw = base64.b64decode(version['content'], validate=False)
    assert hashlib.sha1(b'blob ' + str(len(raw)).encode() + b'\0' + raw).hexdigest() == version['sha']
    constants = {n.targets[0].id: ast.literal_eval(n.value) for n in ast.parse(raw).body
                 if isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Name)
                 and n.targets[0].id in ('__version__', '__release_date__')}
    summary = {'observed_at': dt.datetime.now(dt.timezone.utc).isoformat(),
        'status': 'TARGET_NOT_DEPLOYED', 'tag': release['tag_name'], 'tag_object': tag['sha'],
        'commit': commit['sha'], 'version': constants['__version__'],
        'published_at': release['published_at'], 'prerelease': release['prerelease'],
        'draft': release['draft'], 'release_immutable': release.get('immutable'),
        'tag_verification': tag.get('verification'), 'commit_verification': commit.get('verification'),
        'release_url': release['html_url'], 'http_evidence': receipts,
        'prior_sources_reusable': commit['sha'] == TARGET}
    save(run / 'summary.json', (json.dumps(summary, indent=2) + '\n').encode())
    assert summary['prior_sources_reusable'], 'TARGET_MOVED_REVIEW_NEW_SOURCE_BEFORE_SMOKE'
    old = json.loads((PRIOR / 'official-evidence.json').read_bytes())
    extra = json.loads((PRIOR / 'contract-sources-evidence.json').read_bytes())
    rows = dict(old['files'], **extra['files'])
    pins = {'old_commit': old['old_commit'], 'target_commit': TARGET, 'files': {}}
    for name in FILES:
        pins['files'][name] = {}
        for which in ('old', 'new'):
            row = rows[name][which]
            if row is None:
                continue
            content = (PRIOR / 'sources' / which / name).read_bytes()
            assert hashlib.sha256(content).hexdigest() == row['sha256']
            pins['files'][name][which] = row['sha256']
    assert hashlib.sha256(raw).hexdigest() == pins['files']['hermes_cli/__init__.py']['new']
    kernel = (PRIOR / 'offline_contracts.py').read_bytes()
    assert hashlib.sha256(kernel).hexdigest() == KERNEL_SHA
    save(run / 'source-pins.json', (json.dumps(pins, indent=2) + '\n').encode())
    save(run / 'contract_kernel.py', kernel)
    print(json.dumps({'directory': str(run), 'tag': summary['tag'], 'commit': summary['commit'],
                      'version': summary['version'], 'reused_source_files': len(FILES)}))


if __name__ == '__main__':
    main()
