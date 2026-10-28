"""Offline AF6 future observation documents; no installer, actuator or CLI.

The returned unit file is a declaration of the original fixed evidence to read,
not a claim that this Mac possesses or has verified those Root originals.
"""
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
from producer import cost_quote_window_v2 as Q, cost_quote_units_v2 as U

HERE = Path(__file__).resolve().parent
PACKAGE = 'f70eefd8ac507dd6b4043e9b5a6d963b759551228c7ad3c846c24ad513825fc6'
RUN = 'dry-fa4f2ad1abc175d95d5e1c42e05223d7'
START = '2026-10-27T07:35:00Z'
END = '2026-10-27T08:30:00Z'
WINDOW_ID = 'r44-af6-cost-20261027T0735Z'
RULE_ID = 'r44-eth-history-cost-sensitivity-af6-0735-v1'
RULE_FILE = 'cost_decision_rule_v1.json'
CONFIG_FILE = 'cost_quote_v2_config.json'
UNIT_FILE = U.EVIDENCE_FILE
ORIGINAL_PINS = {
 'R44_098_COST_RULE_1456.json': (3212,'ba4c58cde37ee4584b62f10b1f8934438b16bcda99fc2cd09c3a52e47ad4ae93'),
 'R44_098_COST_CONFIG_1456.json': (931,'59f763983cfc93542dd51dd90c08bc7d40fb70d9d231a79ddf7114b08a419f47')}


def encoded(value):
    return Q.canonical(value) + b'\n'


def _build(frozen_at):
    """Pure fixture seam; production-facing freeze_now supplies the real clock."""
    frozen = Q.stamp(frozen_at)
    if not frozen < Q.stamp(START):
        raise ValueError('FUTURE_WINDOW_MISSED_NO_BACKDATE')
    originals = {}
    for name,pin in ORIGINAL_PINS.items():
        raw = (HERE/'original'/name).read_bytes()
        if (len(raw),hashlib.sha256(raw).hexdigest()) != pin:
            raise ValueError('ORIGINAL_FROZEN_RULE_OR_CONFIG_CHANGED')
        originals[name] = json.loads(raw)
    original = originals['R44_098_COST_RULE_1456.json']
    config = originals['R44_098_COST_CONFIG_1456.json']
    old = config['window']['body']
    window = Q.freeze_window(window_id=WINDOW_ID,run_id=RUN,package_sha256=PACKAGE,
        strategy_class=old['strategy_class'],pair=old['pair'],frozen_at=frozen_at,
        starts_at=START,ends_at=END,max_pre_fill_age_ms=old['max_pre_fill_age_ms'],
        max_http_elapsed_ms=old['max_http_elapsed_ms'])
    rule = deepcopy(original)
    rule['rule_id'] = RULE_ID
    rule['declared_at'] = Q.at(frozen_at)
    for name in ('window_id','run_id','package_sha256','starts_at','ends_at'):
        rule['source'][name] = window['body'][name]
    rule['source']['policy_sha256'] = window['policy_sha256']
    # No formula, target, minimum, side, unit or qualification change.
    config['window'] = window
    config['decision_rule_sha256'] = Q.raw_hash(encoded(rule))
    run = {'mode':'DRYRUN','package_sha256':PACKAGE,'run_id':RUN,
           'strategy_class':'QFDiagShort1mV3','pairs':['ETH/USDT:USDT']}
    unit = {'schema_version':2,'kind':U.EVIDENCE_KIND,'binding':U._binding(run,window),
            'frozen_at':Q.at(frozen_at),'metadata':deepcopy(U.METADATA_PIN),
            'sources':deepcopy(list(U.SOURCE_PINS))}
    return {RULE_FILE:encoded(rule),CONFIG_FILE:encoded(config),UNIT_FILE:encoded(unit)}


def freeze_now():
    """Real UTC sampled now; return bytes only, without writing any destination."""
    return _build(datetime.now(timezone.utc).isoformat().replace('+00:00','Z'))


def validate_before_main_adoption(documents, *, now):
    """Offline exact candidate check; not a substitute for Root custody/health."""
    if set(documents) != {RULE_FILE,CONFIG_FILE,UNIT_FILE}:
        raise ValueError('EXACT_THREE_DOCUMENTS_REQUIRED')
    rule = json.loads(documents[RULE_FILE])
    if documents != _build(rule['declared_at']):
        raise ValueError('FIXED_CANDIDATE_BYTES_CHANGED')
    if not Q.stamp(rule['declared_at']) <= Q.stamp(now) < Q.stamp(START):
        raise ValueError('PHYSICAL_INSTALL_STILL_MUST_BE_FUTURE')
    return {'state':'CANDIDATE_VALID_NOT_ROOT_CUSTODY','runtime_changes':False,
            'trading_authority':False,'G2':'NOT_GRANTED','applied':0}
