"""Verify kept trainer originals separately from a submitted strategy archive."""

import errno
import json
import os
from pathlib import Path
import re
import shutil
import stat
import tempfile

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


def _protected_directory(path, owner):
    identity = path.lstat()
    if (not stat.S_ISDIR(identity.st_mode) or identity.st_uid != owner
            or identity.st_mode & 0o022 or path != path.resolve()):
        raise ContractError('live_renewal_original_custody')


def _store(directory, owner, observer_pin=None):
    root = Path(directory) / 'native_fit_originals'
    _protected_directory(root, owner)
    pins = strict_json(protected(root / 'source_pins.json', owner=owner, maximum=2048))
    if (type(pins) is not dict or set(pins) != _POLICY
            or type(pins['schema_version']) is not int or pins['schema_version'] != 1
            or not all(type(pins[k]) is str and _HEX.fullmatch(pins[k]) for k in _POLICY - {'schema_version'})
            or observer_pin is not None and pins['observer_source_sha256'] != observer_pin):
        raise ContractError('live_renewal_training_source_pins')
    return root, pins


def _bundle(root, export, pins):
    pin = export['export_sha256']
    if (not _HEX.fullmatch(pin)
            or export['sources']['freqai/QFMultiTargetRegressor.py'] != pins['trainer_source_sha256']):
        raise ContractError('live_renewal_training_source_pins')
    return root / pin


def _read_bundle(bundle, owner):
    _protected_directory(bundle, owner)
    return (protected(bundle / 'export.json', owner=owner, maximum=64_000),
            protected(bundle / 'metadata.json', owner=owner, maximum=1_000_000))


def retain_trainer_originals(directory, owner, captures, *, expected_sha256=None):
    """Publish already captured native originals from the trusted trainer reader.

    The installed policy is input to this publisher. Neither an incoming
    package nor a new bundle can install or update that policy.
    """
    from executor.engineering_source_v1 import write_once

    if owner != os.geteuid() or not captures:
        raise ContractError('live_renewal_original_custody')
    root, pins = _store(directory, owner)
    verified = {}
    original_refs = {}
    for pair, (raw_export, raw_meta) in captures.items():
        if (type(raw_export) is not bytes or not 0 < len(raw_export) <= 64_000
                or type(raw_meta) is not bytes or not 0 < len(raw_meta) <= 1_000_000):
            raise ContractError('live_renewal_training_original_changed')
        export = json.loads(raw_export)
        bundle = _bundle(root, export, pins)
        if export['pair'] != pair:
            raise ContractError('live_renewal_trainer_checkpoint_changed')
        verified_fit(raw_meta, export, observer_source_sha256=pins['observer_source_sha256'])
        verified[pair] = (bundle, export)
        original_refs[pair] = {'export_sha256': sha256(raw_export), 'metadata_sha256': sha256(raw_meta)}

    original_sha = sha256(canonical({'source_pins': pins, 'originals': original_refs}))
    if expected_sha256 is not None and original_sha != expected_sha256:
        raise ContractError('live_renewal_expected_original')

    for pair, (bundle, _) in verified.items():
        original = captures[pair]
        try:
            before = _read_bundle(bundle, owner)
        except FileNotFoundError:
            before = None
        if before is None and not os.path.lexists(bundle):
            stage = Path(tempfile.mkdtemp(prefix='.fit-stage-', dir=root))
            try:
                write_once(stage / 'export.json', original[0])
                write_once(stage / 'metadata.json', original[1])
                try:
                    stage.rename(bundle)  # An existing complete bundle is nonempty and cannot be replaced.
                except OSError as exc:
                    if exc.errno not in (errno.EEXIST, errno.ENOTEMPTY):
                        raise
                finally:
                    descriptor = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
                    try:
                        os.fsync(descriptor)
                    finally:
                        os.close(descriptor)
            finally:
                if stage.exists():
                    shutil.rmtree(stage)
            before = _read_bundle(bundle, owner)
        if before != original:
            raise ContractError('live_renewal_original_conflict')
    readback = original_training_sha256(directory, owner, {pair: value[1] for pair, value in verified.items()})
    if readback != original_sha:
        raise ContractError('live_renewal_training_original_changed')
    return readback


def original_training_sha256(directory, owner, exports, *, observer_pin=None):
    """Hash exact export and fit metadata bytes from the separate local store."""
    try:
        if not exports:
            raise ContractError('live_renewal_original_custody')
        root, pins = _store(directory, owner, observer_pin)
        originals = {}
        for pair, export in sorted(exports.items()):
            raw_export, raw_metadata = _read_bundle(_bundle(root, export, pins), owner)
            if json.loads(raw_export) != export:
                raise ContractError('live_renewal_export_original_changed')
            verified_fit(raw_metadata, export, observer_source_sha256=pins['observer_source_sha256'])
            originals[pair] = {'export_sha256': sha256(raw_export), 'metadata_sha256': sha256(raw_metadata)}
        return sha256(canonical({'source_pins': pins, 'originals': originals}))
    except ContractError:
        raise
    except FileNotFoundError:
        raise ContractError('live_renewal_training_original_missing') from None
    except (OSError, RecursionError, TypeError, ValueError, KeyError, AttributeError, IndexError):
        raise ContractError('live_renewal_training_original_changed') from None
