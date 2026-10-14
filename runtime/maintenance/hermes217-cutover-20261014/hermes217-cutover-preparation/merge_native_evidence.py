"""Local exact-byte supplement binding. Does not rerun any native child."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
BASE = HERE.parent
SUPPLEMENT_SHA = '4d5d19f6f11a5d18318743f8f7aff025a93e28a736d7fe6e8b9f4d862e7f0fb0'
CURRENT_SHA = 'f19084ec28a783641be671f99074c99250ae35ce4686fef4d261f17779dc6739'
ACTUAL_REVIEW_SHA = '04a1b891a2a6377789ada66866809b7e5b411e684dd1fb79a36ac90a1ed7b558'


def need(ok, code):
    if not ok:
        raise ValueError(code)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def decode(raw):
    def pairs(rows):
        value = {}
        for key, item in rows:
            need(key not in value, 'duplicate_key')
            value[key] = item
        return value
    return json.loads(raw, object_pairs_hook=pairs,
                      parse_constant=lambda _: need(False, 'nonfinite_json'))


def artifact(row):
    raw = row['text'].encode()
    need(len(raw) == row['bytes'] and sha(raw) == row['sha256'], 'embedded_identity')
    return decode(raw)


def transport(record):
    need(record['returncode'] == 0 and record['signal'] is None, 'transport_held')
    return decode(record['stdout'])


def merge(supplement, checks, current):
    data = transport(supplement)
    need(set(data['files']) == {'INTENT.json', 'PID.json', 'PROBE_INTENT.json', 'PROBE_PID.json',
         'PROBE_CHILD_version.json', 'PROBE_CHILD_gateway_help.json', 'PROBE_CHILD_borrowed_version.json',
         'PROBE_CHILD_borrowed_gateway_help.json', 'PROBE_CHILD_runtime_command.json', 'PROBE_CHILD_imports.json'},
         'ten_fixed_existing_receipts_required')
    existing = []
    for name, row in sorted(data['files'].items()):
        artifact(row)
        existing.append({'name': name, 'bytes': row['bytes'], 'sha256': row['sha256']})
    children = []
    for check in checks['checks']:
        name = 'imports' if check['name'] == 'zero_network_imports' else check['name']
        row = data['files']['PROBE_CHILD_' + name + '.json']
        value = artifact(row)
        need(value['returncode'] == 0 and value['failure_type'] is None
             and value['owned_child_exit_proven'] is True and value['automatic_retry'] is False,
             'child_not_completed')
        need(0 <= value['elapsed_seconds'] < 35, 'child_deadline')
        for stream, observed in value['streams'].items():
            expected = check['streams'][stream]
            need(observed['limit_bytes'] == 65536
                 and observed['observed_prefix_bytes'] == observed['retained_bytes'] == expected['bytes']
                 and observed['observed_prefix_sha256'] == expected['sha256'], 'child_stream_binding')
        children.append({'name': name, 'receipt_sha256': row['sha256'],
                         'elapsed_seconds': value['elapsed_seconds'], 'owned_exit': True})
    need(len(children) == 6, 'six_child_receipts_required')
    units = []
    for block in data['unit'].strip().split('\n\n'):
        lines = block.splitlines()
        row = dict(line.split('=', 1) for line in lines)
        need(len(row) == len(lines), 'duplicate_unit_property')
        expected_bound = {'qf-hermes217-isolated-build-r5.service': '15min 20s',
                          'qf-hermes217-zero-network-probe-r5.service': '4min 5s'}
        need(row['Id'] in expected_bound and row['RuntimeMaxUSec'] == expected_bound[row['Id']], 'unit_scope_or_deadline')
        for key, expected in {'Result': 'success', 'ExecMainStatus': '0', 'MainPID': '0',
                              'SubState': 'exited', 'Restart': 'no', 'KillMode': 'control-group',
                              'TimeoutStopUSec': '5s', 'MemoryMax': '1073741824',
                              'MemorySwapMax': '268435456', 'CPUQuotaPerSecUSec': '500ms',
                              'TasksMax': '128'}.items():
            need(row[key] == expected, 'unit_property:' + key)
        need(-20 <= int(row['Nice']) <= 19, 'nice_property_domain')
        units.append({'properties_observed_after_exit': row,
                      'Nice': {'requested_in_submission': 10, 'systemctl_property_observed': int(row['Nice']),
                               'per_child_running_process_observation': 'NOT_SAMPLED',
                               'request_equals_observed_property': int(row['Nice']) == 10}})
    need(len(units) == 2 and len({item['properties_observed_after_exit']['Id'] for item in units}) == 2,
         'two_exact_units_required')
    fresh = transport(current)
    need(fresh['pointer']['target'].endswith('/final/hermes-agent')
         and fresh['install_stamp']['commit'] == '818c13be1dc4fd28987e1e881a9408224afd4535'
         and fresh['files']['gateway_wrapper']['sha256'] == '9996862d0e9098318ba988aa9bc1f7c988af13217f66fc8fb5b044b4c7cb87e3',
         'fresh_old_preimage_binding')
    return {'scope': 'LOCAL_EXACT_EXISTING_RECEIPT_BINDING_ONLY_NOT_CUTOVER_GO',
            'six_children': children, 'ten_existing_receipt_index': existing, 'unit_resource_notes': units,
            'mount_visibility': 'NOT_SAMPLED_NO_RECONSTRUCTION_OF_EXITED_PID',
            'prior_actual_review_sha256': ACTUAL_REVIEW_SHA,
            'old_source_commit': fresh['install_stamp']['commit'], 'old_PID_observed': fresh['service']['MainPID'],
            'fresh_observed_utc': fresh['observed_utc'],
            'new_runtime_selection': checks['selection_sha256'],
            'drain_or_production_adoption': 'NOT_PROVEN', 'reruns': 0}


def main():
    source = [('HERMES217_NATIVE_EXISTING_SUPPLEMENT.json', SUPPLEMENT_SHA),
              ('HERMES217_PRE_CUTOVER_CURRENT_IDENTITY.json', CURRENT_SHA)]
    records = []
    index = []
    for name, digest in source:
        raw = (BASE / name).read_bytes()
        need(len(raw) <= 65536 and sha(raw) == digest, 'original_receipt_pin')
        records.append(decode(raw))
        index.append({'path': str(BASE / name), 'bytes': len(raw), 'sha256': digest})
    raw = (BASE / 'HERMES217_LINUX_PROBE_FIRST_READBACK.json').read_bytes()
    need(sha(raw) == '8295ebda00b747b190b8068b82c6c5cc42b226d377d5f8b6739b3c2517cb7281', 'actual_probe_pin')
    checks = artifact(transport(decode(raw))['files']['LINUX_PROBE.json'])
    result = merge(records[0], checks, records[1])
    result['source_index'] = index
    result['prepared_utc'] = datetime.now(timezone.utc).isoformat()
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == '__main__':
    main()
