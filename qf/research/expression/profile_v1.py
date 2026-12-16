"""Build an unregistered expression input identity from pinned research originals.

This is not a native plan, a writer reservation, a diagnostic receipt, or authority.
"""
import hashlib
import json
from producer import expression_inputs_v1 as Inputs, expression_pit_lineage_v1 as Pit, expression_settlement_v1 as Settlement


def _sha(raw):
    return hashlib.sha256(raw).hexdigest()


def build(manifest_path, packet_bytes, futures_bytes, pit_gzip, original_source,
          variant_source, settlement_index, funding_files, config_bytes, *, pins, engine):
    """Revalidate underlying originals before deriving a distinct source/data identity."""
    keys = {'manifest','packet','pit','original_source','variant_source','variant_suffix',
            'settlement_index','execution_config'}
    if type(pins) is not dict or set(pins) != keys or engine != '2026.11':
        raise ValueError('expression_profile_identity_inputs')
    if type(config_bytes) is not bytes or not config_bytes or _sha(config_bytes) != pins['execution_config']:
        raise ValueError('expression_profile_config_changed')
    config = Inputs._json(config_bytes)
    if type(config) is not dict:
        raise ValueError('expression_profile_config_shape')
    source = Pit.bind_variant(original_source, variant_source, original_sha256=pins['original_source'],
                              suffix_sha256=pins['variant_suffix'], variant_sha256=pins['variant_source'])
    lineage = Pit.validate(manifest_path, packet_bytes, futures_bytes, pit_gzip, original_source,
        manifest_sha256=pins['manifest'], packet_sha256=pins['packet'], pit_sha256=pins['pit'],
        strategy_sha256=pins['original_source'])
    settlement = Settlement.validate(packet_bytes, settlement_index, funding_files,
        packet_sha256=pins['packet'], index_sha256=pins['settlement_index'])
    body = dict(schema='qf.expression-profile-inputs.v1', engine=engine, pins=dict(pins),
                pit_lineage_sha256=lineage['lineage_sha256'],
                settlement_events_sha256=settlement['event_values_sha256'],
                source_relation=source, state='PREPARED_UNREGISTERED',
                manifest_authority='UNVERIFIED', input_fingerprint_authority='UNVERIFIED',
                settlement_authority='UNVERIFIED', variant_semantics='UNVERIFIED',
                original_writer='NOT_CONNECTED', diagnostic_receipts='NOT_EXECUTED',
                economic_qualification='NOT_GRANTED')
    encoded=json.dumps(body,sort_keys=True,separators=(',',':'),allow_nan=False).encode()
    return dict(profile_id=_sha(encoded), **body)
