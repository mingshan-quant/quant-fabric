"""Verify kept trainer originals separately from a submitted strategy archive."""

import json
from pathlib import Path
import re
import stat

from executor.native_prepare_profile import protected
from producer.contract_v1 import ContractError, canonical, sha256, strict_json
from producer.freqai_fit_observation import verified_fit


_HEX = re.compile(r'[0-9a-f]{64}\Z')
_POLICY = {'schema_version', 'observer_source_sha256', 'trainer_source_sha256'}


def capture_trainer_originals(registry, pairs, *, owner, trainer_source_sha256, observer_source_sha256):
    """Read the registered checkpoints on the trainer's separate, read-only mount.

    This capture reads trainer files by native registry identity. It never accepts
    paths or bytes from an incoming strategy package and never writes a receipt.
    """
    registry = Path(registry)
    pairs = tuple(pairs)
    try:
        snapshot = json.loads(protected(registry, owner=owner, maximum=64_000))
        originals = {}
        for pair in pairs:
            loaded = snapshot[pair]
            folder = Path(loaded['data_path'])
            version = loaded['model_filename']
            if (folder.parent != registry.parent or not folder.name.startswith('sub-train-')
                    or not version or Path(version).name != version):
                raise ContractError('live_renewal_trainer_registry_path')
            raw_export = protected(folder / (version + '_qf_affine_export.json'), owner=owner, maximum=64_000)
            export = json.loads(raw_export)
            if (export['pair'] != pair or export['model_version'] != version
                    or export['trained_timestamp'] != loaded['trained_timestamp']
                    or export['sources']['freqai/QFMultiTargetRegressor.py'] != trainer_source_sha256):
                raise ContractError('live_renewal_trainer_checkpoint_changed')
            raw_meta = protected(folder / (version + '_metadata.json'), owner=owner, maximum=1_000_000)
            verified_fit(raw_meta, export, observer_source_sha256=observer_source_sha256)
            originals[pair] = (raw_export, raw_meta)
        current = json.loads(protected(registry, owner=owner, maximum=64_000))
        identities = ('data_path', 'model_filename', 'trained_timestamp')
        if not originals or any(current[pair][k] != snapshot[pair][k] for pair in pairs for k in identities):
            raise ContractError('live_renewal_trainer_registry_changed')
        return originals
    except ContractError:
        raise
    except FileNotFoundError:
        raise ContractError('live_renewal_trainer_checkpoint_missing') from None
    except (OSError, RecursionError, TypeError, ValueError, KeyError, AttributeError, IndexError) as exc:
        raise ContractError('live_renewal_trainer_fit_unverified') from exc


def original_training_sha256(directory, owner, exports, *, observer_pin=None):
    """Hash exact export and fit metadata bytes from the separate local store."""
    directory = Path(directory)
    root = directory / 'native_fit_originals'
    try:
        identity = root.lstat()
        if (not stat.S_ISDIR(identity.st_mode) or identity.st_uid != owner
                or identity.st_mode & 0o022 or root != root.resolve() or not exports):
            raise ContractError('live_renewal_original_custody')
        pins = strict_json(protected(root / 'source_pins.json', owner=owner, maximum=2048))
        if (type(pins) is not dict or set(pins) != _POLICY
                or type(pins['schema_version']) is not int or pins['schema_version'] != 1
                or not all(type(pins[k]) is str and _HEX.fullmatch(pins[k]) for k in _POLICY - {'schema_version'})
                or observer_pin is not None and pins['observer_source_sha256'] != observer_pin):
            raise ContractError('live_renewal_training_source_pins')
        originals = {}
        for pair, export in sorted(exports.items()):
            export_pin = export['export_sha256']
            metadata_pin = export['native_files']['metadata']['sha256']
            if (not _HEX.fullmatch(export_pin) or not _HEX.fullmatch(metadata_pin)
                    or export['sources']['freqai/QFMultiTargetRegressor.py'] != pins['trainer_source_sha256']):
                raise ContractError('live_renewal_training_source_pins')
            raw_export = protected(root / f'{export_pin}.export.json', owner=owner, maximum=64_000)
            if json.loads(raw_export) != export:
                raise ContractError('live_renewal_export_original_changed')
            raw_metadata = protected(root / f'{metadata_pin}.metadata.json', owner=owner, maximum=1_000_000)
            verified_fit(raw_metadata, export, observer_source_sha256=pins['observer_source_sha256'])
            originals[pair] = {'export_sha256': sha256(raw_export), 'metadata_sha256': sha256(raw_metadata)}
        return sha256(canonical({'source_pins': pins, 'originals': originals}))
    except ContractError:
        raise
    except FileNotFoundError:
        raise ContractError('live_renewal_training_original_missing') from None
    except (OSError, RecursionError, TypeError, ValueError, KeyError, AttributeError, IndexError):
        raise ContractError('live_renewal_training_original_changed') from None
