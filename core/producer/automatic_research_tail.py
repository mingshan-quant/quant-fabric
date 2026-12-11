"""Derive a deterministic research tail from an explicitly frozen queue rule.

This module is used only by the input loop while holding its original lock. It
never submits an order, changes a signing policy, or resolves an unknown child.
"""
from datetime import timedelta, timezone
import json
from pathlib import Path
import re
import continuing_plan as C
import research_reservation_snapshot as R
import supply_core as S

HEX = re.compile(r'^[0-9a-f]{64}$')
PREFIX = 'state/research_queue_snapshots/'
SHARD_PREFIX = 'state/research_tail_shards/'
PREFIXES = (PREFIX, SHARD_PREFIX)


def _canonical(value):
    return S.canonical(value) + b'\n'


def load_previous(root, static_slot, previous_identity):
    """Use the prior input's original content-addressed snapshot, if any."""
    sources = previous_identity.get('sources', {})
    found = [(key, value) for key, value in sources.items()
             if key.startswith(PREFIXES) and key.endswith('.json')]
    if len(found) > 1:
        raise ValueError('research_tail_snapshot_multiple')
    if not found:
        return static_slot
    relative, expected = found[0]
    if relative.startswith(SHARD_PREFIX):
        import research_tail_shards as shards
        raw, current = C._read_research_slot(root)
        if current != static_slot or relative != SHARD_PREFIX+expected+'.json':
            raise ValueError('research_tail_snapshot_changed')
        return shards.restore(root, raw, expected)
    path = Path(root)/relative
    if (not HEX.fullmatch(expected) or relative != PREFIX+expected+'.json'
            or path.is_symlink() or not path.is_file() or S.file_hash(path) != expected):
        raise ValueError('research_tail_snapshot_changed')
    slot = json.loads(path.read_bytes())
    initial = C._profile_queue(static_slot)
    queue = C._profile_queue(slot)
    if (slot.get('automatic_tail') != static_slot.get('automatic_tail')
            or queue[:len(initial)] != initial):
        raise ValueError('research_tail_snapshot_prefix')
    return slot


def generate(root, static_slot, slot, at, *, previous_identity=None):
    """Create one snapshot; reuse a matching seed or use the original downloader."""
    import input_versions as I
    rule = static_slot.get('automatic_tail')
    if (type(rule) is not dict or set(rule) not in ({'schema','template','first_end','step_days'}, {'schema','template','first_end','step_days','storage'})
            or rule['schema'] != 'closed_seeded_tail_v1'
            or rule.get('storage','full_v1') not in ('full_v1','linked_v1')
            or type(rule['step_days']) is not int or not 1 <= rule['step_days'] <= 366):
        raise ValueError('research_tail_rule')
    profile = C.research_configuration(rule['template'])
    days = profile.get('minimum_training_days')
    if (profile.get('training_clock') != 'FIXED_CLOSED_UTC_WINDOW'
            or type(days) is not int or days < 1 or profile['preheat_hours'] % 24):
        raise ValueError('research_tail_template')
    base = C._profile_queue(static_slot)
    prior = C._profile_queue(slot)
    if prior[:len(base)] != base:
        raise ValueError('research_tail_snapshot_prefix')
    end = I.day(rule['first_end'])
    if len(prior) > len(base):
        end = I.day(prior[-1]['value']['training_interval'].split('-')[1]) + timedelta(days=rule['step_days'])
    closed = at.astimezone(timezone.utc).replace(hour=0,minute=0,second=0,microsecond=0)
    seed_dir = Path(root)/'state/native_input_seeds'
    if seed_dir.is_symlink():
        raise ValueError('research_tail_seed_directory')
    if end > closed:
        return None
    reserved = R.protected_windows(root)
    while end <= closed:
        start = end-timedelta(days=days)
        left = start-timedelta(hours=profile['preheat_hours'])
        if C.research_reserved_overlap(reserved, [(left, end)]) is not None:
            end += timedelta(days=rule['step_days'])
            continue
        timerange = left.strftime('%Y%m%d')+'-'+end.strftime('%Y%m%d')
        value = dict(profile, training_interval=start.strftime('%Y%m%d')+'-'+end.strftime('%Y%m%d'))
        # The candidate's own OOS and explicit frozen seals stay protected.
        try:
            R.check_profile_seals(value, (left,end))
        except ValueError as exc:
            if str(exc) != 'research_reserved_overlap':
                raise
            end += timedelta(days=rule['step_days'])
            continue
        value = C.research_configuration(value)
        pin = S.digest(_canonical(value))
        if any(entry['sha256'] == pin for entry in prior):
            end += timedelta(days=rule['step_days'])
            continue
        seed = None
        if seed_dir.exists():
            for directory in sorted(seed_dir.iterdir()):
                if directory.is_symlink() or not directory.is_dir() or not HEX.fullmatch(directory.name):
                    raise ValueError('research_tail_seed_identity')
                path = directory/'MANIFEST.json'
                if path.is_symlink() or not path.is_file():
                    raise ValueError('research_tail_seed_identity')
                raw = path.read_bytes()
                if S.digest(raw) != directory.name:
                    raise ValueError('research_tail_seed_identity')
                manifest = json.loads(raw)
                if manifest.get('download_timerange') == timerange:
                    expected = set(I.input_names({'identity':{'research_configuration':{'value':value}}}))
                    if set(manifest.get('files',{})) == expected:
                        seed = directory.name
                        break
        # A window can be sealed after the scan starts. Revalidate before
        # writing a snapshot or a linked shard; publication checks it again.
        reserved = R.protected_windows(root)
        if C.research_reserved_overlap(reserved, [(left, end)]) is not None:
            end += timedelta(days=rule['step_days'])
            continue
        result = json.loads(S.canonical(slot))
        result['profiles'].append({'value':value,'sha256':pin})
        if seed is not None:
            result.setdefault('archive_seeds',{})[pin] = seed
        C._profile_queue(result)
        if rule.get('storage') == 'linked_v1':
            import research_tail_shards as shards
            static_raw, checked_slot = C._read_research_slot(root)
            if checked_slot != static_slot:
                raise ValueError('research_tail_snapshot_changed')
            sources = (previous_identity or {}).get('sources', {})
            previous = [(key, value) for key,value in sources.items() if key.startswith(SHARD_PREFIX)]
            if len(previous) > 1:
                raise ValueError('research_tail_snapshot_multiple')
            if previous:
                parent = previous[0][1]
                if previous[0][0] != SHARD_PREFIX+parent+'.json' or shards.restore(root,static_raw,parent) != slot:
                    raise ValueError('research_tail_snapshot_changed')
            else:
                if slot != static_slot:
                    raise ValueError('research_tail_migration_requires_original')
                parent = shards.create_root(root, static_raw)
            snapshot_hash = shards.append(root,parent,result['profiles'][-1],seed)
            relative = SHARD_PREFIX+snapshot_hash+'.json'
        else:
            raw = _canonical(result)
            snapshot_hash = S.digest(raw)
            relative = PREFIX+snapshot_hash+'.json'
            S.exclusive(Path(root)/relative, raw, single_link=True)
        return result, relative, snapshot_hash
    return None
