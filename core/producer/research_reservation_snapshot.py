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
                                              'reserved':_intervals(profile)}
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
                    raise ValueError('research_reservation_profile_identity')
                reserved = _intervals(value)
            result[str(path.relative_to(root))] = {'sha256':S.digest(raw), 'reserved':reserved}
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
        result[str(path.relative_to(root))] = {'sha256':digest, 'reserved':[interval]}
    return result


def assert_no_overlap(root, span, *, initial=None):
    """Re-enumerate rather than assuming previously listed files are complete."""
    entries = _entries(root)
    if initial is not None:
        for path, record in initial.items():
            if entries.get(path) != record:
                raise ValueError('research_reservation_original_changed')
    # Fixed-window development may reuse released private holdouts; immutable
    # history above is provenance, not an automatic global exclusion. Only
    # explicit global seals and active frozen comparison seals block this input.
    _, slot = C._read_research_slot(root)
    if slot is not None:
        queue = C._profile_queue(slot)
        intervals = []
        if queue is not None:
            if 'sealed_interval_utc' in slot:
                intervals.append(C._sprint_interval(slot['sealed_interval_utc']))
            for entry in queue:
                intervals.extend(profile_seals(entry['value']))
        if any(span[0] < right and left < span[1] for left,right in intervals):
            raise ValueError('research_reserved_overlap')
    return entries


def profile_seals(profile):
    sprint = profile.get('comparison_sprint', {})
    if sprint.get('state') != 'FROZEN_METHOD_NOT_RANKING' or 'data' not in sprint:
        return []
    return [C._sprint_interval(sprint['data'].get('sealed_interval_utc'))]


def check_profile_seals(profile, span):
    if any(span[0] < right and left < span[1] for left,right in profile_seals(profile)):
        raise ValueError('research_reserved_overlap')


def capture(root, plan):
    """Bind evidence before the caller computes the immutable plan ID."""
    left, right = plan['download_timerange'].split('-')
    span = tuple(C.datetime.strptime(v, '%Y%m%d').replace(tzinfo=C.timezone.utc)
                 for v in (left, right))
    initial = assert_no_overlap(root, span)
    identity = plan['identity']
    check_profile_seals(identity['research_configuration']['value'], span)
    if 'research_reservation_snapshot' in identity:
        raise ValueError('research_reservation_duplicate_snapshot')
    for path, record in initial.items():
        existing = identity['sources'].get(path)
        if existing is not None and existing != record['sha256']:
            raise ValueError('research_reservation_source_conflict')
        identity['sources'][path] = record['sha256']
    identity['research_reservation_snapshot'] = initial


def verify_for_publication(root, plan):
    """Detect conflicts introduced after the original snapshot was frozen."""
    identity = plan['identity']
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
