"""Current namespace stock only: conservative hard-link allocation inventory.

No ownership, reservation, write, first-adoption or admission capability. Original
single-link write guards remain required. Outside aliases are not enumerated or
declared absent; USN identity watchers must invalidate every observed alias page.
"""
SCHEMA = 'readonly_native_alias_stock_inventory_v1'
MAX_OBJECTS = 131072
MAX_LINKS = 1024
MAX_BYTES = 2**63 - 1
FIELDS = ('volume_id', 'file_id', 'directory', 'links', 'reparse', 'delete_pending',
          'allocated_bytes', 'logical_bytes', 'write_time', 'change_time')
CODES = frozenset(('alias_stock_shape_UNKNOWN', 'alias_stock_identity_UNKNOWN',
    'alias_stock_field_UNKNOWN', 'alias_stock_reparse_FORBIDDEN',
    'alias_stock_delete_pending_FORBIDDEN', 'alias_stock_links_UNQUALIFIED',
    'alias_stock_allocation_UNKNOWN', 'alias_stock_count_BOUND',
    'alias_stock_identity_metadata_CHANGED', 'alias_stock_directory_alias_FORBIDDEN',
    'alias_stock_namespace_multiplicity_UNPROVEN', 'alias_stock_total_BOUND',
    'alias_stock_volume_CHANGED'))


def need(ok, code):
    if not ok:
        raise ValueError(code)


def record(info):
    need(type(info) is dict and all(k in info for k in FIELDS),
         'alias_stock_shape_UNKNOWN')
    fid = info['file_id']
    need(type(info['volume_id']) is str and 0 < len(info['volume_id']) <= 32768,
         'alias_stock_identity_UNKNOWN')
    need(type(fid) is str and len(fid) == 32 and fid[16:] == '0'*16
         and all(c in '0123456789abcdef' for c in fid), 'alias_stock_identity_UNKNOWN')
    need(all(type(info[k]) is bool for k in ('directory', 'reparse', 'delete_pending'))
         and all(type(info[k]) is int for k in
                 ('links', 'allocated_bytes', 'logical_bytes', 'write_time', 'change_time')),
         'alias_stock_field_UNKNOWN')
    need(info['reparse'] is False, 'alias_stock_reparse_FORBIDDEN')
    need(info['delete_pending'] is False, 'alias_stock_delete_pending_FORBIDDEN')
    need(0 <= info['allocated_bytes'] <= MAX_BYTES and
         0 <= info['logical_bytes'] <= MAX_BYTES, 'alias_stock_allocation_UNKNOWN')
    need(info['links'] >= 0 and (info['directory'] or
         1 <= info['links'] <= MAX_LINKS), 'alias_stock_links_UNQUALIFIED')
    return {k: info[k] for k in FIELDS}


def summarize(records):
    """Input is a complete set of native namespace occurrences, never task data.

    Every namespace occurrence charges its allocation to the upper bound. The
    lower bound counts each physical identity once. Repeated file identities
    require identical held-handle facts and namespace count <= native link count.
    Repeated directories refuse. Stream allocation is added by the caller to the
    upper bound only; file ADS qualification remains in the original reader.
    """
    need(type(records) is list and len(records) <= MAX_OBJECTS,
         'alias_stock_count_BOUND')
    unique = {}; counts = {}; upper = 0; volume = None
    for raw in records:
        value = record(raw); fid = value['file_id']
        if volume is None:
            volume = value['volume_id']
        need(value['volume_id'] == volume, 'alias_stock_volume_CHANGED')
        if fid in unique:
            need(value == unique[fid], 'alias_stock_identity_metadata_CHANGED')
            need(value['directory'] is False, 'alias_stock_directory_alias_FORBIDDEN')
        else:
            unique[fid] = value
        counts[fid] = counts.get(fid, 0) + 1
        need(value['directory'] or counts[fid] <= value['links'],
             'alias_stock_namespace_multiplicity_UNPROVEN')
        upper += value['allocated_bytes']
        need(upper <= MAX_BYTES, 'alias_stock_total_BOUND')
    lower = sum(r['allocated_bytes'] for r in unique.values())
    return {'schema': SCHEMA, 'allocated_lower_bound_bytes': lower,
        'allocated_namespace_upper_bound_bytes': upper,
        'unique_object_count': len(unique), 'namespace_occurrence_count': len(records),
        'multiple_link_object_count': sum(not r['directory'] and r['links'] > 1
                                          for r in unique.values()),
        'external_alias_namespace_coverage': 'UNOBSERVED',
        'physical_write_ownership_proven': False, 'all_writer_fence_proven': False,
        'admission_issued': False, 'execution_eligible': False}
