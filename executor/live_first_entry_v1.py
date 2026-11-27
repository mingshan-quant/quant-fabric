"""Identity of a rolling candidate. Identity comparison does not grant admission."""

import ast
import hashlib
import json
import re


_PAYLOADS = {'FROZEN_EXPORTS', 'COMMISSION_OBSERVATIONS', 'MODEL_VALID_UNTIL',
             'EXECUTION_COMMISSION_READ'}
_MODEL_RECIPE = ('algorithm', 'configuration_sha256', 'sources', 'features', 'targets',
                 'input_dtype', 'output_dtype', 'support')
_SCOPE = ('environment', 'exchange', 'account_id', 'account_policy', 'entry_sizing')
_HEX = re.compile(r'[0-9a-f]{64}\Z')


def _hash(value):
    raw = json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()
    return hashlib.sha256(raw).hexdigest()


def rolling_checkpoint_identity(manifest, files, record):
    """Read verified package bytes without evaluating its Python.

    Compare this identity only to a separately trusted incumbent. An outbox
    statement, a PREPARED row, or an equal digest is never that authority.
    """
    evidence = json.loads(files['evidence.json'])
    if evidence.get('qualification') != 'TEST_VALIDATION_NOT_ECONOMIC_QUALIFICATION':
        return None
    trial = evidence.get('origin_trial_record_id')
    experiment = evidence.get('experiment_id')
    if type(trial) is not str or not _HEX.fullmatch(trial) or type(experiment) is not str or not experiment:
        return None

    fragment = json.loads(files['config_fragment.json'])
    scope = record['account_gate_scope']
    pairs = fragment['pairs']
    if (record.get('mode') != 'LIVE' or scope.get('environment') != 'LIVE'
            or scope.get('entry_sizing') != 'VENUE_MINIMUM' or record.get('pairs') != pairs
            or record.get('producer_id') != manifest['producer_id']
            or record.get('strategy_class') != manifest['strategy_class']):
        return None

    try:
        tree = ast.parse(files['strategy.py'])
        payloads = {}
        for node in tree.body:
            if (not isinstance(node, ast.Assign) or len(node.targets) != 1
                    or not isinstance(node.targets[0], ast.Name) or node.targets[0].id not in _PAYLOADS):
                continue
            name = node.targets[0].id
            if name in payloads:
                return None
            payloads[name] = ast.literal_eval(node.value)
            node.value = ast.Constant(value=None)
        if set(payloads) not in (_PAYLOADS, _PAYLOADS - {'EXECUTION_COMMISSION_READ'}):
            return None
        if any(type(value) is not dict for value in payloads.values()):
            return None
        if any(set(payloads[key]) != set(pairs) for key in ('FROZEN_EXPORTS', 'MODEL_VALID_UNTIL',
                                                          'COMMISSION_OBSERVATIONS')):
            return None
        recipes, checkpoints = {}, {}
        for pair, model in payloads['FROZEN_EXPORTS'].items():
            recipe = {key: model[key] for key in _MODEL_RECIPE}
            if (model['pair'] != pair or recipe['algorithm'] != 'sklearn.Ridge'
                    or type(model['trained_timestamp']) is not int or model['trained_timestamp'] <= 0
                    or type(recipe['configuration_sha256']) is not str or not _HEX.fullmatch(recipe['configuration_sha256'])):
                return None
            for kind in ('feature_scaler', 'label_scaler'):
                recipe[kind] = {key: model[kind][key] for key in ('clip', 'inverse_clips', 'feature_range')}
            recipes[pair] = recipe
            checkpoints[pair] = {'trained_at': model['trained_timestamp'], 'sha256': _hash(model),
                                 'valid_until': payloads['MODEL_VALID_UNTIL'][pair]}
        commission = payloads.get('EXECUTION_COMMISSION_READ')
        if commission != record.get('execution_commission_read'):
            return None
        fee_scope = {k: v for k, v in commission.items() if k != 'model_valid_until'} if commission else None
        identity = dict(origin=trial, experiment=experiment, engine=evidence['freqtrade_version'],
                        producer=manifest['producer_id'], strategy=manifest['strategy_class'],
                        ast=ast.dump(tree, include_attributes=False), fragment=fragment,
                        parameters=hashlib.sha256(files['params.json']).hexdigest(), recipes=recipes,
                        fee_scope=fee_scope, account_scope={k: scope[k] for k in _SCOPE},
                        execution_profile=record['execution_profile_sha256'])
        digest = _hash(identity)
    except (KeyError, TypeError, ValueError, SyntaxError, RecursionError):
        return None
    return {'sha256': digest, 'checkpoints': checkpoints}


def is_forward_checkpoint(candidate, incumbent):
    if candidate is None or incumbent is None or candidate['sha256'] != incumbent['sha256']:
        return False
    previous, current = incumbent['checkpoints'], candidate['checkpoints']
    if current.keys() != previous.keys():
        return False
    advanced = False
    for pair, model in current.items():
        old = previous[pair]
        if model['trained_at'] < old['trained_at']:
            return False
        if model['trained_at'] == old['trained_at'] and model != old:
            return False
        advanced |= model['trained_at'] > old['trained_at']
    return advanced
