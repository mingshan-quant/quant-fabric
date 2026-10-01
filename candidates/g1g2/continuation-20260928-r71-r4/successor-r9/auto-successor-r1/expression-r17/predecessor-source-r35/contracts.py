"""Pure R35 delta checks; no acceptance, IO, signing or production flags."""
import copy
from pathlib import Path

SOURCE = 'research_development_finite_allocation.py'
SOURCE_SHA = 'faea522e5393ae78e0b8eb7d8b0fd577bce411063dcef6cd588c48259a78238c'
OLD_SOURCE_SHA = '45a32f83b75a0c3ab49d5ab0a5c53184a58fba652f1b2fde88600e5867c873dc'
PRIOR_SHA = '7c6c178fd62d0c89bad3e98670bc4d3eea0f9e8c6cc80253e18afdb7ae0d415f'
MIGRATION_SHA = '7e62b0e5f6e72a67eb4795231425698741075993aded729dfc15bf2c7c7dc667'
MAX_REFS = 64

def require(ok, reason):
    if not ok:
        raise ValueError('r35:' + reason)

def scope_delta(old, new, original):
    before, after = old['replacement_source_pins'], new['replacement_source_pins']
    require(len(before) == 24 and original == before, 'current24_CAS_not_historical')
    require(before[SOURCE] == OLD_SOURCE_SHA, 'original_F')
    require(before['research_supply_migration.py'] == MIGRATION_SHA, 'current_M')
    require(set(before) == set(after), 'same_source_set')
    require({n for n in before if before[n] != after[n]} == {SOURCE}
            and after[SOURCE] == SOURCE_SHA, 'F_only_exact_delta')
    for name in before:
        require(Path(name).name == name and name.endswith('.py')
                and name[:-3].isidentifier(), 'safe_source_name')
    permitted = {'replacement_source_pins', 'replacement_descriptors'}
    require(set(old) == set(new) and all(old[k] == new[k] for k in old if k not in permitted),
            'unchanged_scope_authority_and_historical_pins')
    require(set(old['replacement_descriptors']) == set(new['replacement_descriptors']),
            'same_descriptor_set')

def descriptor_delta(value, before, after):
    result = copy.deepcopy(value)
    for row in result['sources']:
        name = Path(row['path']).name
        require(row['path'] == '10_scripts/' + name and row['sha256'] == before[name],
                'descriptor_current_source')
        if name == SOURCE:
            row['sha256'] = after[name]
    return result

def owner_delta(old, old_entry, new_entry, pin):
    result = copy.deepcopy(old)
    require(old_entry in result['entrypoints'] and new_entry not in result['entrypoints'],
            'old_owner_entry')
    result['entrypoints'].pop(old_entry)
    result['entrypoints'][new_entry] = pin
    return result

def bounded_refs(rows):
    require(0 < len(rows) <= MAX_REFS and len({r['path'] for r in rows}) == len(rows),
            'bounded_unique_minimal_refs')
    return rows
