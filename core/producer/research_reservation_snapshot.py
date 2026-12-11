"""Append-only evidence of reserved windows for native input publication.

The caller uses the original input lock. This module never updates a cursor,
starts a child, modifies a policy, or signs a result.
"""
from pathlib import Path
import json
import re
import supply_core as S
import continuing_plan as C

HEX = re.compile(r'^[0-9a-f]{64}$')


def _regular(path):
    if path.is_symlink() or not path.is_file() or path.stat().st_nlink != 1:
        raise ValueError('research_reservation_source_identity')
    return path.read_bytes()


def _intervals(profile):
    result = list(profile.get('reserved_intervals', []))
    sprint = profile.get('comparison_sprint', {})
    if sprint.get('state') == 'FROZEN_METHOD_NOT_RANKING' and 'data' in sprint:
        interval = sprint['data'].get('sealed_interval_utc')
        C._sprint_interval(interval)
        result.append('/'.join(interval))
    return result


def _entries(root):
    root = Path(root)
    result = {}
    folder = root / 'freeze/research_configs'
    if folder.is_symlink():
        raise ValueError('research_reservation_directory_identity')
    if not folder.exists():
        paths = []
    else:
        paths = sorted(folder.iterdir())
    for path in paths:
        if not HEX.fullmatch(path.stem) or path.suffix != '.json':
            raise ValueError('research_reservation_file_name')
        raw = _regular(path)
        if S.digest(raw) != path.stem:
            raise ValueError('research_reservation_file_changed')
        profile = C.research_configuration(json.loads(raw))
        result[str(path.relative_to(root))] = {'sha256':path.stem,
                                              'reserved':_intervals(profile),
                                              'sealed':[x for x in _intervals(profile) if '/' in x]}
    # A frozen input embeds its own configuration; a missing separate frozen
    # config file must not make its reserved window disappear.
    for subdir in ('state/native_input_versions', 'data/input_versions'):
        parent = root/subdir
        if parent.is_symlink():
            raise ValueError('research_reservation_directory_identity')
        if not parent.exists():
            continue
        for directory in sorted(parent.iterdir()):
            if directory.is_symlink() or not directory.is_dir() or not HEX.fullmatch(directory.name):
                raise ValueError('research_reservation_version_identity')
            path = directory/'MANIFEST.json'
            raw = _regular(path)
            manifest = json.loads(raw)
            identity = manifest.get('identity')
            if (manifest.get('version') != directory.name or type(identity) is not dict
                    or S.digest(identity) != directory.name):
                raise ValueError('research_reservation_version_identity')
            reference = identity.get('research_configuration')
            reserved = []
            if reference is not None:
                if type(reference) is not dict or set(reference) != {'sha256','value'}:
                    raise ValueError('research_reservation_profile_identity')
                value = C.research_configuration(reference['value'])
                if S.digest(S.canonical(value)+b'\n') != reference['sha256']:
                    if value['schema_version'] != 1:
                        raise ValueError('research_reservation_profile_identity')
                    # Legacy manifests pin the original profile file bytes.
                    # Recover its reservations only after both the raw hash
                    # and the embedded profile match the frozen file.
                    try:
                        value = C.frozen_research(root, manifest)
                    except (OSError, ValueError) as exc:
                        raise ValueError('research_reservation_profile_identity') from exc
                reserved = _intervals(value)
            result[str(path.relative_to(root))] = {'sha256':S.digest(raw), 'reserved':reserved,
                                                 'sealed':[x for x in reserved if '/' in x]}
    # The original strategy rules carry a separate out-of-sample reservation,
    # including versions which predate embedded research configurations.
    rule_paths = [(root/'freeze/rules.json', None)]
    for relative in list(result):
        if relative.endswith('/MANIFEST.json'):
            manifest_path = root/relative
            manifest = json.loads(_regular(manifest_path))
            expected = manifest.get('rules_file_sha256')
            if type(expected) is not str or not HEX.fullmatch(expected):
                raise ValueError('research_reservation_rules_identity')
            rule_paths.append((manifest_path.with_name('rules.json'), expected))
    for path, expected in rule_paths:
        if expected is None and not path.exists():
            continue
        raw = _regular(path)
        digest = S.digest(raw)
        if expected is not None and digest != expected:
            raise ValueError('research_reservation_rules_identity')
        rules = json.loads(raw)
        interval = rules.get('ranges', {}).get('out_of_sample_reserved')
        if type(interval) is not str or not re.fullmatch(r'\d{8}-\d{8}', interval):
            raise ValueError('research_reservation_rules_identity')
        result[str(path.relative_to(root))] = {'sha256':digest, 'reserved':[interval], 'sealed':[]}
    return result


def _protected_windows(root, entries):
    # Respect exactly the current queue's declared reserved intervals and
    # seals. Historical private OOS is provenance, not a new global rule;
    # an explicit frozen comparison seal remains protected.
    windows = C.research_reserved_windows(root)
    for record in entries.values():
        for interval in record['sealed']:
            windows[interval] = C._sprint_interval(interval.split('/'))
    return windows


def protected_windows(root):
    """Read verified global reservations for one planning pass."""
    return _protected_windows(root, _entries(root))


def assert_no_overlap(root, span, *, initial=None):
    """Re-enumerate rather than assuming previously listed files are complete."""
    entries = _entries(root)
    if initial is not None:
        for path, record in initial.items():
            if entries.get(path) != record:
                raise ValueError('research_reservation_original_changed')
    if C.research_reserved_overlap(_protected_windows(root, entries), [span]) is not None:
        raise ValueError('research_reserved_overlap')
    return entries


def profile_seals(profile):
    sprint = profile.get('comparison_sprint', {})
    if sprint.get('state') != 'FROZEN_METHOD_NOT_RANKING' or 'data' not in sprint:
        return []
    return [C._sprint_interval(sprint['data'].get('sealed_interval_utc'))]


def check_profile_seals(profile, span):
    # A new candidate's own OOS and explicit seal are never silently reused.
    for interval in _intervals(profile):
        if '/' in interval:
            left,right = C._sprint_interval(interval.split('/'))
        else:
            left,right = (C.datetime.strptime(v, '%Y%m%d').replace(tzinfo=C.timezone.utc)
                          for v in interval.split('-'))
        if span[0] < right and left < span[1]:
            raise ValueError('research_reserved_overlap')



CHAIN_PREFIX = 'state/research_reservation_shards/'
CHAIN_SCHEMA = 'research_reservation_shard_v1'


def _chain_path(root, pin):
    if type(pin) is not str or not HEX.fullmatch(pin):
        raise ValueError('research_reservation_chain_identity')
    return C._safe(root, CHAIN_PREFIX + pin + '.json')


def _chain_load(root, head):
    records = {}; seen = set(); cursor = head; blocks = []
    while cursor is not None:
        if cursor in seen:
            raise ValueError('research_reservation_chain_cycle')
        seen.add(cursor); path = _chain_path(root, cursor); raw = _regular(path)
        if len(raw) > S.MAX_STATE or S.digest(raw) != cursor:
            raise ValueError('research_reservation_chain_changed')
        value = json.loads(raw)
        if (type(value) is not dict or set(value) != {'schema','parent','entries'}
                or value['schema'] != CHAIN_SCHEMA or type(value['entries']) is not dict):
            raise ValueError('research_reservation_chain_schema')
        if S.canonical(value)+b'\n' != raw:
            raise ValueError('research_reservation_chain_schema')
        blocks.append(value['entries']); cursor = value['parent']
    for block in reversed(blocks):
        for path, record in block.items():
            if path in records:
                raise ValueError('research_reservation_chain_duplicate')
            records[path] = record
    return records


def _chain_append(root, parent, entries):
    keys = sorted(entries)
    # File-size bound belongs to each immutable chunk, not a cap on total work.
    groups = [keys[i:i+128] for i in range(0, len(keys), 128)] or ([[]] if parent is None else [])
    for group in groups:
        node = {'schema':CHAIN_SCHEMA,'parent':parent,'entries':{key:entries[key] for key in group}}
        raw = S.canonical(node)+b'\n'
        if len(raw) > S.MAX_STATE:
            raise ValueError('research_reservation_chain_chunk_bound')
        parent = S.digest(raw)
        S.exclusive(_chain_path(root,parent),raw,single_link=True)
    return parent


def capture(root, plan, *, linked=False, previous_identity=None):
    """Bind original evidence before the caller computes immutable plan ID."""
    left, right = plan['download_timerange'].split('-')
    span = tuple(C.datetime.strptime(v, '%Y%m%d').replace(tzinfo=C.timezone.utc)
                 for v in (left, right))
    initial = assert_no_overlap(root, span)
    identity = plan['identity']
    check_profile_seals(identity['research_configuration']['value'], span)
    if 'research_reservation_snapshot' in identity or 'research_reservation_chain' in identity:
        raise ValueError('research_reservation_duplicate_snapshot')
    if linked:
        previous_identity = previous_identity or {}
        parent = previous_identity.get('research_reservation_chain')
        if parent is not None and previous_identity.get('sources', {}).get(CHAIN_PREFIX+str(parent)+'.json') != parent:
            raise ValueError('research_reservation_chain_identity')
        old = _chain_load(root,parent) if parent is not None else previous_identity.get('research_reservation_snapshot',{})
        if type(old) is not dict or any(initial.get(path) != value for path,value in old.items()):
            raise ValueError('research_reservation_original_changed')
        # On migration from legacy snapshots, embed their still-verified records
        # in the first shard. Later shards contain only new immutable sources.
        delta = initial if parent is None else {path:value for path,value in initial.items() if path not in old}
        head = _chain_append(root,parent,delta)
        identity['research_reservation_chain'] = head
        identity['sources'][CHAIN_PREFIX+head+'.json'] = head
        return
    for path, record in initial.items():
        existing = identity['sources'].get(path)
        if existing is not None and existing != record['sha256']:
            raise ValueError('research_reservation_source_conflict')
        identity['sources'][path] = record['sha256']
    identity['research_reservation_snapshot'] = initial


def verify_for_publication(root, plan):
    """Rehash all original source files, including sources in old shards."""
    identity = plan['identity']
    if 'research_reservation_chain' in identity:
        head = identity['research_reservation_chain']
        if identity['sources'].get(CHAIN_PREFIX+str(head)+'.json') != head:
            raise ValueError('research_reservation_chain_identity')
        initial = _chain_load(root,head)
    else:
        initial = identity['research_reservation_snapshot']
        if type(initial) is not dict:
            raise ValueError('research_reservation_snapshot_identity')
        for path, record in initial.items():
            if type(record) is not dict or identity['sources'].get(path) != record.get('sha256'):
                raise ValueError('research_reservation_snapshot_identity')
    left, right = plan['download_timerange'].split('-')
    span = tuple(C.datetime.strptime(v, '%Y%m%d').replace(tzinfo=C.timezone.utc)
                 for v in (left, right))
    assert_no_overlap(root, span, initial=initial)
    check_profile_seals(identity['research_configuration']['value'], span)
