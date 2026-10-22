"""Finite Windows custody candidate; no Source binding means refusal, not zero.

No Windows execution/qualification is claimed by this Source. A Job or SYSTEM
account does not establish an exclusive namespace writer. Actual policy pins,
Root admission and native adoption remain absent; no operation may bypass their
qualified factory gate. Held handles prevent alias/write/delete of held objects,
but are not claimed to be an atomic snapshot or a global all-writer fence.
"""
import ctypes
from ctypes import wintypes as w
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path, PureWindowsPath
import sys
import time

from .contract import PAIRS, SHA, digest, encoded, fixed_binding, need, source_ref, engine_schema

LIMITS_SCHEMA = 'deterministic_engine_limits_v3_owned_leaf'
INPUT_SPECS = {'BNB/USDT:USDT': {'schema': 'owned_leaf_fixed_historical_input_manifest_v1', 'pair': 'BNB/USDT:USDT', 'historical_selection_ref': {'path': 'MAIN_THREELEAF_D_INPUT_HISTORICAL_SELECTION_R1.json', 'bytes': 8214, 'sha256': '4570b91f9aceb644cc6320f9f6b22b97a0277d724531e9b1c33c28cd37366d53'}, 'files': [{'role': 'ohlcv', 'path': 'D:\\quant-fabric\\userdata\\data\\futures\\BNB_USDT_USDT-1h-futures.json', 'bytes': 594028, 'sha256': '6a0b973b3ce320c560815db1af28fb2fcb25f03b09a91c3e4b17b3952e99eb10'}, {'role': 'mark', 'path': 'D:\\quant-fabric\\userdata\\data\\futures\\BNB_USDT_USDT-1h-mark.json', 'bytes': 672916, 'sha256': '993bd8b2bc15bab4795f2575a23cbc9b7a5caeb27b5ec6242a932c431d24208e'}, {'role': 'funding', 'path': 'D:\\quant-fabric\\userdata\\data\\futures\\BNB_USDT_USDT-1h-funding_rate.json', 'bytes': 52445, 'sha256': '3eefe97f223535e8fe8c6afdcecb6282b5e095a83219b909c42b3c4916c61863'}], 'coverage_qualification_ref': {'path': '11_packages/research_programs/ft9-first-real-research-20261018-r1/owned-v2/threeleaf-source-r1/profile.json', 'bytes': 1156, 'sha256': 'acb7d20f8516172a0e3c5ca7bbb876d54e8faa370c1dd12abdf6bd3925efddd1'}, 'coverage': {'pair': 'BNB/USDT:USDT', 'timeframe': '1h', 'timerange': '20250601-20260712', 'warmup_candles': 240, 'cost_source_sha256': '463f76736629d1f249a1ea4f05e7426a00df15e559d23798217faa111025d2ca'}, 'current_native_custody_or_complete_range_proven': False, 'source_ref': {'path': '11_packages/research_programs/ft9-first-real-research-20261018-r1/owned-v2/threeleaf-source-r1/bnb.input.json', 'bytes': 1329, 'sha256': 'f35bc00e1b26305f1d61624e58d119f490df3f0b1d40c24ec79ff5d6ee204cf2'}, 'leaf_source_sha256': '33919c3cec863d83ce2ece1e2404ed2968253ff5fdbbdca9f98e9e53bc38a345', 'sealed_source_sha256': '9b815158d51c909a2134b6b657cd319d254fc1beffe8d0b05887050baa31684d'}, 'BTC/USDT:USDT': {'schema': 'owned_leaf_fixed_historical_input_manifest_v1', 'pair': 'BTC/USDT:USDT', 'historical_selection_ref': {'path': 'MAIN_THREELEAF_D_INPUT_HISTORICAL_SELECTION_R1.json', 'bytes': 8214, 'sha256': '4570b91f9aceb644cc6320f9f6b22b97a0277d724531e9b1c33c28cd37366d53'}, 'files': [{'role': 'ohlcv', 'path': 'D:\\quant-fabric\\userdata\\data\\futures\\BTC_USDT_USDT-1h-futures.json', 'bytes': 725101, 'sha256': 'fa4c7658a976515cc5bed023d5d5329942544e0f1a93e47ea3f54065d2e346c5'}, {'role': 'mark', 'path': 'D:\\quant-fabric\\userdata\\data\\futures\\BTC_USDT_USDT-1h-mark.json', 'bytes': 744872, 'sha256': 'c1683ba48b44f411b42e05a1a12e00fabea21b6c6017b8ef0f8b4ce65132c934'}, {'role': 'funding', 'path': 'D:\\quant-fabric\\userdata\\data\\futures\\BTC_USDT_USDT-1h-funding_rate.json', 'bytes': 60928, 'sha256': '9d4ff1532b43886ae60ee7f29c3a41a23503b809ba87a36b6eee76f919262eb2'}], 'coverage_qualification_ref': {'path': '11_packages/research_programs/ft9-first-real-research-20261018-r1/owned-v2/threeleaf-source-r1/profile.json', 'bytes': 1156, 'sha256': 'acb7d20f8516172a0e3c5ca7bbb876d54e8faa370c1dd12abdf6bd3925efddd1'}, 'coverage': {'pair': 'BTC/USDT:USDT', 'timeframe': '1h', 'timerange': '20250601-20260712', 'warmup_candles': 240, 'cost_source_sha256': '0ab5c4be7f5af960ad82f8f0e9dc53c1a4a626fd5032f6df07fe18ba19de9e28'}, 'current_native_custody_or_complete_range_proven': False, 'source_ref': {'path': '11_packages/research_programs/ft9-first-real-research-20261018-r1/owned-v2/threeleaf-source-r1/btc.input.json', 'bytes': 1329, 'sha256': 'd111ddcd3ae1e78a068ccfb04d5978d9b82b4b47a1df6c63402887055d158731'}, 'leaf_source_sha256': '1a0ccdad0f99373a23c229ca974948fe60d7d2793f791bb448bff8cfb70878e4', 'sealed_source_sha256': 'ac604c9a6ec83f8b97290f53fa52f74db4e22e2b7cdd36f638140e1a5a00a819'}, 'ETH/USDT:USDT': {'schema': 'owned_leaf_fixed_historical_input_manifest_v1', 'pair': 'ETH/USDT:USDT', 'historical_selection_ref': {'path': 'MAIN_THREELEAF_D_INPUT_HISTORICAL_SELECTION_R1.json', 'bytes': 8214, 'sha256': '4570b91f9aceb644cc6320f9f6b22b97a0277d724531e9b1c33c28cd37366d53'}, 'files': [{'role': 'ohlcv', 'path': 'D:\\quant-fabric\\userdata\\data\\futures\\ETH_USDT_USDT-1h-futures.json', 'bytes': 717342, 'sha256': '892cb5401c5d6605ee71a53852d981bec8065472525001a5e34c0a129266bc95'}, {'role': 'mark', 'path': 'D:\\quant-fabric\\userdata\\data\\futures\\ETH_USDT_USDT-1h-mark.json', 'bytes': 705869, 'sha256': 'ca5abd16ab93d2d6b20b9eabd8b1205bd762d7196fd900ef61431a1bd4ccec4b'}, {'role': 'funding', 'path': 'D:\\quant-fabric\\userdata\\data\\futures\\ETH_USDT_USDT-1h-funding_rate.json', 'bytes': 60962, 'sha256': 'a8698ddd60e52e8a137d64f060f2b90db730bc8305aef02814e19f0b50e99437'}], 'coverage_qualification_ref': {'path': '11_packages/research_programs/ft9-first-real-research-20261018-r1/owned-v2/threeleaf-source-r1/profile.json', 'bytes': 1156, 'sha256': 'acb7d20f8516172a0e3c5ca7bbb876d54e8faa370c1dd12abdf6bd3925efddd1'}, 'coverage': {'pair': 'ETH/USDT:USDT', 'timeframe': '1h', 'timerange': '20250601-20260712', 'warmup_candles': 240, 'cost_source_sha256': '7d9591145f11556416ed4eb555155a4364ef0c34b04cac0c13d6f2ad0a7bdd58'}, 'current_native_custody_or_complete_range_proven': False, 'source_ref': {'path': '11_packages/research_programs/ft9-first-real-research-20261018-r1/owned-v2/threeleaf-source-r1/eth.input.json', 'bytes': 1329, 'sha256': 'c29636772115fed3fde9db156ef146528ba073b4aaa64ffb0177952186ef089e'}, 'leaf_source_sha256': '78b3090fa4ad9323f0cf0b59a8edb86e60b0bf7b20115eec4769ba4178d7356f', 'sealed_source_sha256': '951ae11c9ed9c9fd79ceafd73da835643288e35492c7d7dcef977db880c8125e'}}
OUTPUT_SPECS = {'BNB/USDT:USDT': {'schema': 'owned_leaf_parent_only_output_namespace_Source_v1', 'Main_scope_ref': {'path': 'MAIN_FINITE_OWNED_OBJECT_POLICY_SCOPE_DECISION_R1.json', 'bytes': 3765, 'sha256': '2eb8481427ae222de083c9a35124f31b2d114083f0b7141c80901b0da59ebf7c'}, 'namespace_base': 'D:\\quant-fabric\\freqtrade-runtime', 'allowed_relative_files': ['capsule.evidence', 'inputs\\futures\\BNB_USDT_USDT-1h-funding_rate.json', 'inputs\\futures\\BNB_USDT_USDT-1h-futures.json', 'inputs\\futures\\BNB_USDT_USDT-1h-mark.json', 'metadata.json', 'native-cli-config.json', 'result.evidence', 'result.reference', 'strategies\\QFDevelopment02c69f57e5f3da9be6ce42e4.py', 'temp\\owned-slot'], 'parent_write_bindings': {'inputs\\futures\\BNB_USDT_USDT-1h-futures.json': {'bytes': 594028, 'sha256': '6a0b973b3ce320c560815db1af28fb2fcb25f03b09a91c3e4b17b3952e99eb10', 'allocated_reservation_bytes': 655360}, 'inputs\\futures\\BNB_USDT_USDT-1h-mark.json': {'bytes': 672916, 'sha256': '993bd8b2bc15bab4795f2575a23cbc9b7a5caeb27b5ec6242a932c431d24208e', 'allocated_reservation_bytes': 720896}, 'inputs\\futures\\BNB_USDT_USDT-1h-funding_rate.json': {'bytes': 52445, 'sha256': '3eefe97f223535e8fe8c6afdcecb6282b5e095a83219b909c42b3c4916c61863', 'allocated_reservation_bytes': 65536}, 'strategies\\QFDevelopment02c69f57e5f3da9be6ce42e4.py': {'bytes': 10128, 'sha256': 'b81e2a7a9de6c18ac70cb90a9db69f7fae1b7057e060a31fd602e624c11732e9', 'allocated_reservation_bytes': 65536}, 'metadata.json': {'bytes': 2545, 'sha256': '1ffa8c77106f3e4db79fe3603f5fd3cccfb89b7868a525fbf6e199e9adc7f063', 'allocated_reservation_bytes': 65536}}, 'roles': {'config': {'relative': 'native-cli-config.json', 'kind': 'pure_config_generator', 'max_bytes': 262144, 'allocated_reservation_bytes': 262144}, 'strategy': {'relative': 'strategies\\QFDevelopment02c69f57e5f3da9be6ce42e4.py', 'kind': 'static', 'max_bytes': 10128, 'allocated_reservation_bytes': 65536}, 'metadata': {'relative': 'metadata.json', 'kind': 'static', 'max_bytes': 2545, 'allocated_reservation_bytes': 65536}, 'capsule': {'relative': 'capsule.evidence', 'kind': 'owned_job_capture', 'max_bytes': 9437184, 'allocated_reservation_bytes': 9437184}, 'evidence': {'relative': 'result.evidence', 'kind': 'owned_job_capture', 'max_bytes': 262144, 'allocated_reservation_bytes': 262144}, 'result': {'relative': 'result.reference', 'kind': 'qualified_result_reference', 'max_bytes': 1048576, 'allocated_reservation_bytes': 1048576}}, 'current_native_namespace_exists': False, 'source_ref': {'path': '11_packages/research_programs/ft9-first-real-research-20261018-r1/owned-v2/threeleaf-source-r1/bnb.output.json', 'bytes': 2354, 'sha256': '845c2b3d50bf0262c63777fd95365a9759c5cf74d6bd5823c0d6a5c1324fdda8'}, 'leaf_source_sha256': '33919c3cec863d83ce2ece1e2404ed2968253ff5fdbbdca9f98e9e53bc38a345', 'sealed_source_sha256': '552b12ac1a70780d9b070e80af9702df6acca5fb9a6da9bf8d1013df9ab1de09'}, 'BTC/USDT:USDT': {'schema': 'owned_leaf_parent_only_output_namespace_Source_v1', 'Main_scope_ref': {'path': 'MAIN_FINITE_OWNED_OBJECT_POLICY_SCOPE_DECISION_R1.json', 'bytes': 3765, 'sha256': '2eb8481427ae222de083c9a35124f31b2d114083f0b7141c80901b0da59ebf7c'}, 'namespace_base': 'D:\\quant-fabric\\freqtrade-runtime', 'allowed_relative_files': ['capsule.evidence', 'inputs\\futures\\BTC_USDT_USDT-1h-funding_rate.json', 'inputs\\futures\\BTC_USDT_USDT-1h-futures.json', 'inputs\\futures\\BTC_USDT_USDT-1h-mark.json', 'metadata.json', 'native-cli-config.json', 'result.evidence', 'result.reference', 'strategies\\QFDevelopmentb898269feb1621e1cdeb381f.py', 'temp\\owned-slot'], 'parent_write_bindings': {'inputs\\futures\\BTC_USDT_USDT-1h-futures.json': {'bytes': 725101, 'sha256': 'fa4c7658a976515cc5bed023d5d5329942544e0f1a93e47ea3f54065d2e346c5', 'allocated_reservation_bytes': 786432}, 'inputs\\futures\\BTC_USDT_USDT-1h-mark.json': {'bytes': 744872, 'sha256': 'c1683ba48b44f411b42e05a1a12e00fabea21b6c6017b8ef0f8b4ce65132c934', 'allocated_reservation_bytes': 786432}, 'inputs\\futures\\BTC_USDT_USDT-1h-funding_rate.json': {'bytes': 60928, 'sha256': '9d4ff1532b43886ae60ee7f29c3a41a23503b809ba87a36b6eee76f919262eb2', 'allocated_reservation_bytes': 65536}, 'strategies\\QFDevelopmentb898269feb1621e1cdeb381f.py': {'bytes': 10128, 'sha256': 'a5e72eeb88321305d953f3c36078cb0e865b81f927567de3ec9057e065ffc156', 'allocated_reservation_bytes': 65536}, 'metadata.json': {'bytes': 2538, 'sha256': 'd5b8d3fe13ad292bcbf09b33db93cbcd92f74051a2a482b85db8efef15142162', 'allocated_reservation_bytes': 65536}}, 'roles': {'config': {'relative': 'native-cli-config.json', 'kind': 'pure_config_generator', 'max_bytes': 262144, 'allocated_reservation_bytes': 262144}, 'strategy': {'relative': 'strategies\\QFDevelopmentb898269feb1621e1cdeb381f.py', 'kind': 'static', 'max_bytes': 10128, 'allocated_reservation_bytes': 65536}, 'metadata': {'relative': 'metadata.json', 'kind': 'static', 'max_bytes': 2538, 'allocated_reservation_bytes': 65536}, 'capsule': {'relative': 'capsule.evidence', 'kind': 'owned_job_capture', 'max_bytes': 9437184, 'allocated_reservation_bytes': 9437184}, 'evidence': {'relative': 'result.evidence', 'kind': 'owned_job_capture', 'max_bytes': 262144, 'allocated_reservation_bytes': 262144}, 'result': {'relative': 'result.reference', 'kind': 'qualified_result_reference', 'max_bytes': 1048576, 'allocated_reservation_bytes': 1048576}}, 'current_native_namespace_exists': False, 'source_ref': {'path': '11_packages/research_programs/ft9-first-real-research-20261018-r1/owned-v2/threeleaf-source-r1/btc.output.json', 'bytes': 2354, 'sha256': '23dd0d2b4b266fe447c395d9cd6513ddc5452c1495533f7b475d5747a90e3407'}, 'leaf_source_sha256': '1a0ccdad0f99373a23c229ca974948fe60d7d2793f791bb448bff8cfb70878e4', 'sealed_source_sha256': '78c27f6c4fa489012fc7e812700806e3c9e1f1b4c6cb3c5d6f2843abf4ecf20f'}, 'ETH/USDT:USDT': {'schema': 'owned_leaf_parent_only_output_namespace_Source_v1', 'Main_scope_ref': {'path': 'MAIN_FINITE_OWNED_OBJECT_POLICY_SCOPE_DECISION_R1.json', 'bytes': 3765, 'sha256': '2eb8481427ae222de083c9a35124f31b2d114083f0b7141c80901b0da59ebf7c'}, 'namespace_base': 'D:\\quant-fabric\\freqtrade-runtime', 'allowed_relative_files': ['capsule.evidence', 'inputs\\futures\\ETH_USDT_USDT-1h-funding_rate.json', 'inputs\\futures\\ETH_USDT_USDT-1h-futures.json', 'inputs\\futures\\ETH_USDT_USDT-1h-mark.json', 'metadata.json', 'native-cli-config.json', 'result.evidence', 'result.reference', 'strategies\\QFDevelopment5333db4fe2a5386c8c3b91d0.py', 'temp\\owned-slot'], 'parent_write_bindings': {'inputs\\futures\\ETH_USDT_USDT-1h-futures.json': {'bytes': 717342, 'sha256': '892cb5401c5d6605ee71a53852d981bec8065472525001a5e34c0a129266bc95', 'allocated_reservation_bytes': 720896}, 'inputs\\futures\\ETH_USDT_USDT-1h-mark.json': {'bytes': 705869, 'sha256': 'ca5abd16ab93d2d6b20b9eabd8b1205bd762d7196fd900ef61431a1bd4ccec4b', 'allocated_reservation_bytes': 720896}, 'inputs\\futures\\ETH_USDT_USDT-1h-funding_rate.json': {'bytes': 60962, 'sha256': 'a8698ddd60e52e8a137d64f060f2b90db730bc8305aef02814e19f0b50e99437', 'allocated_reservation_bytes': 65536}, 'strategies\\QFDevelopment5333db4fe2a5386c8c3b91d0.py': {'bytes': 10128, 'sha256': 'd29d62e277135d96795d5b9b164465df1c20b133bb06906aaa1a8f2bb538db35', 'allocated_reservation_bytes': 65536}, 'metadata.json': {'bytes': 2542, 'sha256': '116d8e22adfb48bb25f0ed575130d4c537c0c3348549af659ca8c714b8a4b001', 'allocated_reservation_bytes': 65536}}, 'roles': {'config': {'relative': 'native-cli-config.json', 'kind': 'pure_config_generator', 'max_bytes': 262144, 'allocated_reservation_bytes': 262144}, 'strategy': {'relative': 'strategies\\QFDevelopment5333db4fe2a5386c8c3b91d0.py', 'kind': 'static', 'max_bytes': 10128, 'allocated_reservation_bytes': 65536}, 'metadata': {'relative': 'metadata.json', 'kind': 'static', 'max_bytes': 2542, 'allocated_reservation_bytes': 65536}, 'capsule': {'relative': 'capsule.evidence', 'kind': 'owned_job_capture', 'max_bytes': 9437184, 'allocated_reservation_bytes': 9437184}, 'evidence': {'relative': 'result.evidence', 'kind': 'owned_job_capture', 'max_bytes': 262144, 'allocated_reservation_bytes': 262144}, 'result': {'relative': 'result.reference', 'kind': 'qualified_result_reference', 'max_bytes': 1048576, 'allocated_reservation_bytes': 1048576}}, 'current_native_namespace_exists': False, 'source_ref': {'path': '11_packages/research_programs/ft9-first-real-research-20261018-r1/owned-v2/threeleaf-source-r1/eth.output.json', 'bytes': 2354, 'sha256': '8b8452b5d3fa78a1c0ff00c888ff3f1e10bc43b6f9241c9fe45827afe7d83366'}, 'leaf_source_sha256': '78b3090fa4ad9323f0cf0b59a8edb86e60b0bf7b20115eec4769ba4178d7356f', 'sealed_source_sha256': '18e5a63524735572e703524509d204d49ad6ae5e60766794dbfa36d687fb6657'}}
QUALIFIED_WRITER_POLICY_REF = None
CURRENT_WRITER_POLICY_REF = {'path': '11_packages/research_programs/ft9-first-real-research-20261018-r1/owned-v2/owned_leaf_native_writer_policy_v2.json', 'bytes': 914, 'sha256': '128a6b50930ce8c5132e367a71e787c4b141051b30f5a1e6811e69ca851de992'}
MAIN_OWNED_OBJECT_POLICY_SCOPE_REF = {
    'path': 'MAIN_FINITE_OWNED_OBJECT_POLICY_SCOPE_DECISION_R1.json', 'bytes': 3765,
    'sha256': '2eb8481427ae222de083c9a35124f31b2d114083f0b7141c80901b0da59ebf7c'}
MAX_MANIFEST_FILES = 64
GIB = 1024 ** 3


def _component(name):
    need(type(name) is str and name not in ('', '.', '..') and
         not any(c in name for c in '\\/:\x00') and name == name.rstrip(' .') and
         all(ord(c) >= 32 for c in name) and name.split('.')[0].upper() not in
         {'CON', 'PRN', 'AUX', 'NUL', *(f'COM{i}' for i in range(1, 10)),
          *(f'LPT{i}' for i in range(1, 10))}, 'NO_PATH_ALIAS_COMPONENT')
    return name


def _parts(path):
    need(type(path) is str, 'NATIVE_FIXED_D_PATH')
    value = PureWindowsPath(path)
    need(value.is_absolute() and value.drive.upper() == 'D:' and
         1 < len(value.parts) <= 24 and str(value) == path,
         'NATIVE_FIXED_D_PATH')
    for part in value.parts[1:]:
        _component(part)
    return value.parts[1:]


def _relative(path):
    need(type(path) is str, 'CLOSED_OUTPUT_NAME')
    value = PureWindowsPath(path)
    need(not value.is_absolute() and not value.drive and 0 < len(value.parts) <= 8
         and str(value) == path, 'CLOSED_OUTPUT_NAME')
    for part in value.parts:
        _component(part)
    return value.parts


def _spec(registry, leaf, key):
    if leaf.get("source_revision", {}).get("schema") == "r25_owned_worker_daily_execution_contract_v1":
        from . import daily_catalog
        return daily_catalog.spec(leaf, key)
    need(type(registry) is dict and set(registry) == set(PAIRS), 'CLOSED_SPEC_REGISTRY')
    value = registry[leaf['pair']]
    need(type(value) is dict, 'REAL_' + key.upper() + '_SOURCE_MISSING')
    source_ref(value.get('source_ref'))
    need(encoded(value['source_ref']) == encoded(leaf[key + '_ref']) and
         value.get('leaf_source_sha256') == leaf['sealed_source_sha256'] and
         value.get('sealed_source_sha256') == digest({k: v for k, v in value.items()
             if k != 'sealed_source_sha256'}), 'WHOLE_FIXED_' + key.upper() + '_SOURCE')
    return value


def _qualified_modules():
    from . import qualified, runner
    from qf_typed_engine_r1 import process_scope
    for module in (sys.modules[__name__], runner, process_scope):
        qualified.module(module)
    return qualified, runner


def _writer_policy(leaf, guard, host_occupation):
    """Qualified factories validate live native objects; dictionaries do not."""
    from qf_deterministic_preengine import engine2_budget, is_engine2_launch_guard
    current = leaf['resource_policy']['schema'] == 'owned_worker_job_fixed_leaf_namespace_resources_v3'
    ref = CURRENT_WRITER_POLICY_REF if current else QUALIFIED_WRITER_POLICY_REF
    need(type(ref) is dict, 'QUALIFIED_WRITER_POLICY_MISSING')
    source_ref(ref)
    need(encoded(leaf['actor_policy_ref']) == encoded(ref),
         'ACTUAL_LEAF_WRITER_POLICY_REF')
    qualified, runner = _qualified_modules()
    package_name = Path(ref['path']).name if current else ref['path']
    policy = json.loads(qualified._read(Path(__file__).absolute().parent/package_name,
        ref['bytes'], ref['sha256']))
    expected = {'schema': 'owned_leaf_native_writer_policy_v1',
        'Main_owned_object_scope_ref': MAIN_OWNED_OBJECT_POLICY_SCOPE_REF,
        'host_factory': 'runner.sealed_original_SYSTEM_host_claim',
        'input_custody': 'native_no_alias_shareREAD_whole_hash',
        'output_custody': 'create_only_owned_handles_fixed_role_parent_writer',
        'job_output': 'pipes_only_actual_owned_job_capture_after_active_zero',
        'commit': 'same_claim_held_input_identity_hash_owned_namespace_quota',
        'old_actor_policy': 'UNCHANGED',
        'global_OS_ACL_or_total_mutation_proof': 'NOT_ESTABLISHED'}
    if current:
        expected.update(schema='owned_leaf_native_writer_policy_v2',
            Main_initial_capture_ref=runner.INITIAL_CAPTURE_SCOPE_REF,
            host_factory='runner.sealed_current_SYSTEM_worker_claim')
    need(encoded(policy) == encoded(expected), 'SOURCE_WRITER_POLICY_CONTRACT')
    need(is_engine2_launch_guard(guard), 'ORIGINAL_SEALED_GUARD_REQUIRED')
    budget = engine2_budget(guard)
    need(budget['schema_version'] == engine_schema(leaf['resource_policy']) and
         budget['leaf_source_sha256'] == leaf['sealed_source_sha256'] and
         encoded(budget['resource_policy']) == encoded(leaf['resource_policy']),
         'SOURCE_WRITER_BUDGET_IDENTITY')
    guard()
    need(runner.is_host_claim_occupation(host_occupation, guard, leaf) is True,
         'ACTUAL_ORIGINAL_HOST_ATOMIC_OCCUPATION_MISSING')
    value = runner.host_claim_observation(host_occupation)
    if current:
        need(type(value) is dict and value.get('schema') == 'owned_leaf_current_worker_claim_occupation_v2'
            and value.get('canonical_runtime_pid') == budget['canonical_runtime_pid'] == os.getpid()
            and value.get('worker_pid') == os.getpid() and value.get('user_sid') == 'S-1-5-18'
            and value.get('node_id') == 'local-01' and all(value.get(k) == budget[k] for k in
                ('task_id','claim_id','worker_generation','runtime_source_hash'))
            and encoded(value.get('initial_capture_scope_ref')) == encoded(runner.INITIAL_CAPTURE_SCOPE_REF),
            'ACTUAL_CURRENT_WORKER_CLAIM_IDENTITY')
    else:
        need(type(value) is dict and value.get('schema') == 'owned_leaf_host_claim_occupation_v1'
         and value.get('node_id') == 'local-01' and value.get('user_sid') == 'S-1-5-18'
         and value.get('worker_pid') == os.getpid() and
         all(value.get(k) == budget[k] for k in ('task_id', 'claim_id',
             'worker_generation', 'runtime_source_hash')) and
         all(type(value.get(k)) is int and value[k] > 0 for k in
             ('host_pid', 'host_started_at', 'worker_started_at')) and
         all(type(value.get(k)) is str and value[k] for k in
             ('host_image', 'worker_image', 'occupation_id')), 'ACTUAL_HOST_CLAIM_IDENTITY')
    at = datetime.fromisoformat(value['observed_at'].replace('Z', '+00:00'))
    need(at.tzinfo is not None and 0 <= (datetime.now(timezone.utc)-at).total_seconds() <= 5,
         'FRESH_HOST_NATIVE_OBSERVATION')
    return value


def _checked(backend, handle, volume, *, directory=None):
    info = backend.info(handle)
    need(info['volume_id'] == volume['volume_id'] and not info['reparse'] and
         not info['delete_pending'] and (info['directory'] or info['links'] == 1),
         'NO_ALIAS_NATIVE_IDENTITY')
    need(directory is None or info['directory'] is directory, 'FIXED_OBJECT_KIND')
    need(all(type(info[k]) is int and info[k] >= 0 for k in
             ('allocated_bytes', 'logical_bytes')), 'ACTUAL_ALLOCATION_REQUIRED')
    return info


def _memory_and_cores(kernel):
    class Memory(ctypes.Structure):
        _fields_ = [('length', w.DWORD), ('load', w.DWORD)] + [
            (name, ctypes.c_ulonglong) for name in ('total_phys', 'avail_phys',
             'total_page', 'avail_page', 'total_virtual', 'avail_virtual', 'extended')]
    memory = Memory()
    memory.length = ctypes.sizeof(memory)
    kernel.GlobalMemoryStatusEx.argtypes = [ctypes.POINTER(Memory)]
    kernel.GlobalMemoryStatusEx.restype = w.BOOL
    kernel.GetActiveProcessorCount.argtypes = [w.WORD]
    kernel.GetActiveProcessorCount.restype = w.DWORD
    need(kernel.GlobalMemoryStatusEx(ctypes.byref(memory)) != 0,
         'GLOBAL_MEMORY_STATUS_UNKNOWN')
    cores = kernel.GetActiveProcessorCount(0xffff)
    need(0 < memory.avail_phys <= memory.total_phys and 0 < cores <= 65536,
         'ACTUAL_MEMORY_OR_CORE_COUNT_UNKNOWN')
    return memory.total_phys, memory.avail_phys, cores


def machine_resources():
    """Readonly producer, not a guard/permission; factory must pin this Source."""
    need(os.name == 'nt', 'NATIVE_WINDOWS_REQUIRED')
    from qf_d_storage.sampler import WindowsHandles
    backend, root, started = WindowsHandles(), None, time.monotonic()
    try:
        root = backend.open_volume('D:')
        volume = backend.volume(root)
        total, available, cores = _memory_and_cores(backend.k)
        need(time.monotonic() - started <= 5 and
             volume['filesystem'] in ('NTFS', 'ReFS') and volume['drive_type'] == 3
             and all(type(volume[k]) is int and volume[k] > 0 for k in
                     ('capacity_bytes', 'free_bytes')), 'ACTUAL_D_SPACE_UNKNOWN')
        return {'schema': 'owned_leaf_native_resources_v1',
            'observed_at': datetime.now(timezone.utc).isoformat(),
            'monotonic_at': time.monotonic(), 'physical_total_bytes': total,
            'physical_available_bytes': available, 'active_logical_cores': cores,
            'D_volume': volume, 'temperature': None,
            'temperature_probe_status': 'UNSUPPORTED_UNKNOWN',
            'legacy_obligations': None, 'legacy_status': 'UNKNOWN_RETAINED'}
    finally:
        if root is not None:
            backend.close(root)


class _NativeHandles:
    """Closed wrapper around the original Source-qualified sampler backend."""
    def __init__(self):
        need(os.name == 'nt', 'NATIVE_WINDOWS_REQUIRED')
        from qf_d_storage.sampler import WindowsHandles
        self.impl = WindowsHandles()
        self.impl.k.ReadFile.argtypes = [w.HANDLE, ctypes.c_void_p, w.DWORD,
                                        ctypes.POINTER(w.DWORD), ctypes.c_void_p]
        self.impl.k.ReadFile.restype = w.BOOL
        self.impl.k.SetFilePointerEx.argtypes = [w.HANDLE, ctypes.c_longlong,
                                               ctypes.c_void_p, w.DWORD]
        self.impl.k.SetFilePointerEx.restype = w.BOOL
        self.impl.k.WriteFile.argtypes = self.impl.k.ReadFile.argtypes
        self.impl.k.WriteFile.restype = w.BOOL
        self.impl.k.FlushFileBuffers.argtypes, self.impl.k.FlushFileBuffers.restype = [w.HANDLE], w.BOOL

    def __getattr__(self, key):
        return getattr(self.impl, key)

    def file_hash(self, handle, expected_bytes):
        need(self.impl.k.SetFilePointerEx(handle, 0, None, 0) != 0, 'HASH_SEEK_FAILED')
        value, total = hashlib.sha256(), 0
        buffer, got = ctypes.create_string_buffer(1048576), w.DWORD()
        while True:
            need(self.impl.k.ReadFile(handle, buffer, len(buffer), ctypes.byref(got),
                 None) != 0, 'HASH_READ_FAILED')
            if not got.value:
                break
            total += got.value
            need(total <= expected_bytes, 'WHOLE_INPUT_LENGTH_CHANGED')
            value.update(buffer.raw[:got.value])
        need(total == expected_bytes, 'WHOLE_INPUT_LENGTH_CHANGED')
        return value.hexdigest()

    def create_directory(self, parent, name):
        return self._create(parent, name, True)

    def create_file(self, parent, name):
        return self._create(parent, name, False)

    def _create(self, parent, name, directory):
        need(_relative(name) == (name,), 'ONE_NEW_COMPONENT_ONLY')
        class Unicode(ctypes.Structure):
            _fields_ = [('Length', w.USHORT), ('MaximumLength', w.USHORT), ('Buffer', w.LPWSTR)]
        class Attributes(ctypes.Structure):
            _fields_ = [('Length', w.ULONG), ('RootDirectory', w.HANDLE),
                ('ObjectName', ctypes.POINTER(Unicode)), ('Attributes', w.ULONG),
                ('SecurityDescriptor', ctypes.c_void_p), ('SecurityQualityOfService', ctypes.c_void_p)]
        class Status(ctypes.Structure):
            _fields_ = [('Status', ctypes.c_void_p), ('Information', ctypes.c_size_t)]
        buffer = ctypes.create_unicode_buffer(name)
        length = len(name.encode('utf-16-le'))
        text = Unicode(length, length + 2, ctypes.cast(buffer, w.LPWSTR))
        attrs = Attributes(ctypes.sizeof(Attributes), parent, ctypes.pointer(text),
                           0x1040, None, None)
        handle, status = w.HANDLE(), Status()
        call = self.impl.nt.NtCreateFile
        call.argtypes = [ctypes.POINTER(w.HANDLE), w.ULONG, ctypes.POINTER(Attributes),
            ctypes.POINTER(Status), ctypes.c_void_p, w.ULONG, w.ULONG, w.ULONG,
            w.ULONG, ctypes.c_void_p, w.ULONG]
        call.restype = w.LONG
        result = call(ctypes.byref(handle), 0x100081 if directory else 0x100083, ctypes.byref(attrs),
            ctypes.byref(status), None, 0x10 if directory else 0x80, 1, 2,
            0x00200021 if directory else 0x00200060, None, 0)
        if result < 0 or status.Information != 2:
            primary = ValueError('r19_owned_leaf_v2:CREATE_ONLY_NAMESPACE_FAILED')
            if result >= 0 and handle.value:
                self._cleanup_created(handle.value, primary)
            raise primary
        try:
            self.impl.initial[handle.value] = self.impl.raw_info(handle.value)
        except BaseException as primary:
            self._cleanup_created(handle.value, primary)
            raise
        return handle.value

    def _cleanup_created(self, handle, primary):
        try:
            self.impl.close(handle)
        except BaseException:
            unresolved = getattr(self, 'unresolved_handles', None)
            if unresolved is None:
                unresolved = self.unresolved_handles = []
            if handle not in unresolved:
                unresolved.append(handle)
            primary._qf_unresolved_native_cleanup = self
            primary.add_note('NATIVE_CREATED_HANDLE_CLOSE_UNRESOLVED_PRIMARY_PRESERVED')

    def write_file(self, handle, raw, gate):
        offset, wrote = 0, w.DWORD()
        while offset < len(raw):
            gate()
            chunk = ctypes.create_string_buffer(raw[offset:offset + 1048576])
            need(self.impl.k.WriteFile(handle, chunk, len(chunk) - 1, ctypes.byref(wrote),
                 None) != 0 and 0 < wrote.value < len(chunk), 'NATIVE_WRITE_UNCERTAIN')
            offset += wrote.value
        gate()
        need(self.impl.k.FlushFileBuffers(handle) != 0, 'NATIVE_FLUSH_UNCERTAIN')


class NativeBoundary:
    def __init__(self, leaf, launch_guard, *, host_occupation=None):
        from qf_deterministic_preengine import engine2_budget, is_engine2_launch_guard
        need(is_engine2_launch_guard(launch_guard), 'ORIGINAL_SEALED_GUARD_REQUIRED')
        need(type(leaf) is dict and encoded(fixed_binding(leaf.get('pair'), leaf.get('trial_task_id'))) ==
             encoded(leaf), 'FIXED_SOURCE_LEAF_ONLY')
        budget = engine2_budget(launch_guard)
        need(budget.get('schema_version') == engine_schema(leaf['resource_policy']) and
             budget.get('task_id') == leaf['trial_task_id'] and
             budget.get('leaf_source_sha256') == leaf['sealed_source_sha256'] and
             encoded(budget.get('resource_policy')) == encoded(leaf['resource_policy']),
             'SEALED_V3_LEAF_BUDGET_REQUIRED')
        launch_guard()
        self.host_observation = _writer_policy(leaf, launch_guard, host_occupation)
        self.host_occupation = host_occupation
        self.leaf, self.guard, self.budget = leaf, launch_guard, budget
        self.backend, self.handles, self.inputs, self.output_handles = _NativeHandles(), [], [], []
        self.input_ancestors = []
        try:
            self.root = self._hold(self.backend.open_volume('D:'))
            self.volume = self.backend.volume(self.root)
            need(self.volume['filesystem'] in ('NTFS', 'ReFS') and
                 self.volume['drive_type'] == 3, 'ACTUAL_FIXED_D_VOLUME_REQUIRED')
        except BaseException as primary:
            try:
                self.close()
            except BaseException:
                primary._qf_unresolved_native_cleanup = self
                primary.add_note('NATIVE_CONSTRUCTOR_CLOSE_UNRESOLVED_PRIMARY_PRESERVED')
            raise
        self.namespace = None
        self.namespace_path = None
        self.owned_outputs, self.output_identities, self.pending_writes = {}, {}, {}
        self.custody_started_at = datetime.now(timezone.utc).isoformat()

    def _hold(self, handle):
        self.handles.append(handle)
        return handle

    def _gate(self):
        self.guard()
        self.host_observation = _writer_policy(self.leaf, self.guard, self.host_occupation)

    def fresh_resources(self):
        self._gate()
        value = machine_resources()
        need(value['D_volume']['volume_id'] == self.volume['volume_id'], 'CURRENT_D_VOLUME_CHANGED')
        return value

    def _walk(self, path, *, input_custody=False):
        current = self.root
        parts = _parts(path)
        for index, part in enumerate(parts):
            self._gate()
            current = self._hold(self.backend.open_child(current, part))
            info = _checked(self.backend, current, self.volume,
                            directory=True if index + 1 < len(parts) else None)
            if input_custody and info['directory']:
                self.input_ancestors.append((current, info['volume_serial'], info['file_id']))
        return current

    def hold_inputs(self):
        self._gate()
        need(not self.inputs, 'INPUT_CUSTODY_ONCE')
        spec = _spec(INPUT_SPECS, self.leaf, 'input_manifest')
        source_ref(spec.get('coverage_qualification_ref'))
        files, coverage = spec.get('files'), spec.get('coverage')
        need(type(files) is list and 0 < len(files) <= MAX_MANIFEST_FILES and
             all(type(f) is dict for f in files) and
             type(coverage) is dict and coverage.get('pair') == self.leaf['pair'] and
             all(coverage.get(k) is not None for k in ('timeframe', 'timerange',
                 'warmup_candles', 'cost_source_sha256')), 'QUALIFIED_COVERAGE_MISSING')
        need({'ohlcv', 'mark', 'funding'} <= {f.get('role') for f in files},
             'THREE_MARKET_COMPONENTS_REQUIRED')
        seen = set()
        for item in files:
            need(type(item) is dict and type(item.get('bytes')) is int and
                 item['bytes'] > 0 and type(item.get('sha256')) is str and
                 SHA.fullmatch(item['sha256']) is not None, 'EXACT_INPUT_FILE_IDENTITY')
            handle = self._walk(item['path'], input_custody=True)
            info = _checked(self.backend, handle, self.volume, directory=False)
            key = (info['volume_serial'], info['file_id'])
            need(key not in seen and info['logical_bytes'] == item['bytes'] and
                 self.backend.file_hash(handle,
                     item['bytes']) == item['sha256'], 'WHOLE_HELD_INPUT_MISMATCH')
            if item.get('identity') is not None:
                need(encoded(item['identity']) == encoded({'volume_serial': key[0],
                     'file_id': key[1]}), 'PREVIOUS_NATIVE_IDENTITY_CHANGED')
            seen.add(key)
            self.inputs.append((handle, item, info))
        return {'files': len(self.inputs), 'coverage': coverage,
                'input_manifest_ref': spec['source_ref'], 'status': 'HELD_NOT_RUNTIME_ACCEPTED',
                'records': [{'path': item['path'], 'bytes': item['bytes'], 'sha256': item['sha256'],
                    'identity': {'volume_serial': info['volume_serial'], 'file_id': info['file_id']},
                    'allocated_bytes': info['allocated_bytes']} for _, item, info in self.inputs]}

    def create_namespace(self):
        self._gate()
        need(self.namespace is None and self.inputs, 'NEW_NAMESPACE_AFTER_HELD_INPUT')
        spec = _spec(OUTPUT_SPECS, self.leaf, 'output_namespace_authorization')
        source_ref(spec.get('Main_scope_ref'))
        need(encoded(spec['Main_scope_ref']) == encoded(self.leaf['Main_scope_ref']),
             'NAMESPACE_ACTUAL_MAIN_SCOPE')
        names = spec.get('allowed_relative_files')
        need(type(names) is list and len(names) == len(set(names)) and
             0 < len(names) <= self.leaf['resource_policy']['max_created_files'],
             'FINITE_OUTPUT_FILE_SET')
        for name in names:
            _relative(name)
        identity = {k: self.budget[k] for k in
                    ('task_id', 'claim_id', 'worker_generation', 'runtime_source_hash')}
        name = 'r19-' + digest({'Main': spec['Main_scope_ref'], **identity})
        parent = self._walk(spec['namespace_base'])
        _checked(self.backend, parent, self.volume, directory=True)
        self.pending_writes[''] = 'NAMESPACE_CREATE_REQUESTED_UNSETTLED_RETAINED'
        handle = self._hold(self.backend.create_directory(parent, name))
        self.namespace = (handle, spec, str(PureWindowsPath(spec['namespace_base']) / name))
        self.namespace_path = self.namespace[2]
        self._own_output('', handle, directory=True)
        need(not list(self.backend.entries(handle)), 'NEW_NAMESPACE_NOT_EMPTY')
        return self.namespace[2]

    def _own_output(self, relative, handle, *, directory):
        info = _checked(self.backend, handle, self.volume, directory=directory)
        need(relative not in self.owned_outputs, 'OWN_OUTPUT_CREATE_ONCE')
        self.owned_outputs[relative] = handle
        self.output_identities[relative] = (info['volume_serial'], info['file_id'])
        return info

    def _output_parent(self, parts):
        current, prefix = self.namespace[0], ''
        for part in parts[:-1]:
            self._gate()
            prefix = prefix + '\\' + part if prefix else part
            current = self.owned_outputs.get(prefix) or self._hold(self.backend.open_child(current, part))
            _checked(self.backend, current, self.volume, directory=True)
        return current

    def mkdir(self, name):
        self._gate()
        need(self.namespace is not None, 'NEW_NAMESPACE_REQUIRED')
        parts, allowed = _relative(name), self.namespace[1]['allowed_relative_files']
        need(any(p.startswith(name + '\\') for p in allowed), 'SOURCE_FIXED_OUTPUT_DIRECTORY')
        before = self.account_outputs()
        need(before['directories'] < self.leaf['resource_policy']['max_created_directories'], 'OUTPUT_DIRECTORY_BOUND')
        self.pending_writes[name] = 'DIRECTORY_CREATE_REQUESTED_UNSETTLED_RETAINED'
        handle = self._hold(self.backend.create_directory(self._output_parent(parts), parts[-1]))
        self._own_output(name, handle, directory=True)
        self.pending_writes[name] = 'CREATED_UNSETTLED_RETAINED'
        return self.account_outputs()

    def write_new(self, relative, raw):
        self._gate()
        need(self.namespace is not None, 'NEW_NAMESPACE_REQUIRED')
        parts, spec = _relative(relative), self.namespace[1]
        binding = spec.get('parent_write_bindings', {}).get(relative)
        need(relative in spec['allowed_relative_files'] and type(binding) is dict
             and all(v.get('relative') != relative or v.get('kind') == 'static'
                 for v in spec.get('roles', {}).values())
             and set(binding) == {'bytes', 'sha256', 'allocated_reservation_bytes'} and type(raw) is bytes
             and type(binding['bytes']) is int and binding['bytes'] == len(raw)
             and len(raw) <= self.leaf['resource_policy']['output_limit_bytes']
             and hashlib.sha256(raw).hexdigest() == binding['sha256'], 'FIXED_SOURCE_WRITE_BODY_MISSING')
        return self._write_body(relative, raw, binding['allocated_reservation_bytes'])

    def _role(self, role, kind):
        self._gate()
        need(self.namespace is not None, 'NEW_NAMESPACE_REQUIRED')
        need(role in ('config', 'strategy', 'metadata', 'capsule', 'evidence', 'result'),
             'CLOSED_NAMESPACE_ROLE')
        spec = self.namespace[1]
        value = spec.get('roles', {}).get(role)
        need(type(value) is dict and set(value) == {'relative', 'kind', 'max_bytes',
             'allocated_reservation_bytes'} and value['kind'] == kind and
             value['relative'] in spec['allowed_relative_files'] and
             type(value['max_bytes']) is int and 0 < value['max_bytes'] <=
             self.leaf['resource_policy']['output_limit_bytes'] and
             type(value['allocated_reservation_bytes']) is int and
             value['allocated_reservation_bytes'] >= value['max_bytes'], 'SOURCE_FIXED_ROLE_MISSING')
        _relative(value['relative'])
        return value

    def write_config(self):
        """Qualified pure Source generator; caller supplies neither path nor body."""
        role = self._role('config', 'pure_config_generator')
        _, runner = _qualified_modules()
        raw = runner.fixed_config_bytes(self.leaf, self.namespace_path)
        need(type(raw) is bytes and len(raw) <= role['max_bytes'], 'FIXED_CONFIG_GENERATOR_BOUND')
        return self._write_body(role['relative'], raw, role['allocated_reservation_bytes'])

    def _write_owned_result(self, role, raw, producer):
        """Post-Job producer identity and hash, never a future-result prerequisite."""
        self._gate()
        value = self._role(role, 'owned_job_capture')
        _, runner = _qualified_modules()
        need(runner.is_owned_job_capture(producer) is True, 'ACTUAL_OWNED_JOB_CAPTURE_MISSING')
        capture = runner.owned_job_capture_observation(producer)
        need(type(raw) is bytes and len(raw) <= value['max_bytes'] and
             capture.get('schema') == 'owned_job_capture_v2' and
             capture.get('occupation_id') == self.host_observation['occupation_id'] and
             all(capture.get(k) == self.budget[k] for k in ('task_id', 'claim_id',
                 'worker_generation', 'runtime_source_hash')) and
             capture.get('namespace_path') == self.namespace_path and capture.get('role') == role
             and capture.get('bytes') == len(raw) and
             capture.get('sha256') == hashlib.sha256(raw).hexdigest() and
             type(capture.get('job_pid')) is int and capture['job_pid'] > 0 and
             type(capture.get('process_started_at')) is int and capture['process_started_at'] > 0
             and type(capture.get('usage')) is dict and capture['usage'].get('status') == 'MEASURED'
             and capture['usage'].get('active_processes') == 0, 'SAME_OWNED_QUIESCENT_JOB_BODY')
        self.verify_retained()
        return self._write_body(value['relative'], raw, value['allocated_reservation_bytes'])

    def _write_body(self, relative, raw, reserve):
        self._gate()
        need(self.namespace is not None and type(raw) is bytes and
             relative in self.namespace[1]['allowed_relative_files'], 'FIXED_NAMESPACE_BODY')
        parts = _relative(relative)
        before, policy = self.account_outputs(), self.leaf['resource_policy']
        need(type(reserve) is int and len(raw) <= reserve and
             before['files'] < policy['max_created_files'] and
             before['logical_bytes'] + len(raw) <= policy['output_limit_bytes'] and
             before['allocated_bytes'] + reserve <= policy['persistent_limit_bytes'], 'FIXED_WRITE_RESERVATION')
        self.pending_writes[relative] = 'FILE_CREATE_REQUESTED_UNSETTLED_RETAINED'
        handle = self._hold(self.backend.create_file(self._output_parent(parts), parts[-1]))
        self._own_output(relative, handle, directory=False)
        self.pending_writes[relative] = 'CREATED_WRITE_OR_ACCOUNTING_UNSETTLED_RETAINED'
        self.backend.write_file(handle, raw, self._gate)
        info = _checked(self.backend, handle, self.volume, directory=False)
        need(info['logical_bytes'] == len(raw) and info['allocated_bytes'] <= reserve,
             'ACTUAL_WRITTEN_LENGTH_OR_ALLOCATION_UNKNOWN')
        result = self.account_outputs()
        self.pending_writes[relative] = 'FLUSHED_POINT_ACCOUNTED_NOT_SETTLED_RETAINED'
        return result

    def account_outputs(self):
        self._gate()
        need(self.namespace is not None, 'NEW_NAMESPACE_REQUIRED')
        root, spec, path = self.namespace
        allowed, records, queue, seen = set(spec['allowed_relative_files']), [], [(root, '')], set()
        logical = allocated = files = directories = 0
        policy = self.leaf['resource_policy']
        while queue:
            handle, relative = queue.pop()
            self._gate()
            info = _checked(self.backend, handle, self.volume)
            key = (info['volume_serial'], info['file_id'])
            need(key not in seen and self.owned_outputs.get(relative) == handle and
                 self.output_identities.get(relative) == key, 'UNOWNED_OR_CHANGED_OUTPUT_REJECTED')
            seen.add(key)
            logical += info['logical_bytes']; allocated += info['allocated_bytes']
            need(allocated <= policy['persistent_limit_bytes'] and
                 logical <= policy['output_limit_bytes'], 'ACTUAL_NAMESPACE_BYTE_BOUND')
            records.append({'relative': relative, **info,
                'sha256': None if info['directory'] else self.backend.file_hash(handle, info['logical_bytes'])})
            if info['directory']:
                directories += 1
                need(directories <= policy['max_created_directories'], 'OUTPUT_DIRECTORY_BOUND')
                for name in self.backend.entries(handle):
                    _relative(name)
                    need(len(_relative(name)) == 1, 'OUTPUT_ONE_COMPONENT')
                    child_name = relative + '\\' + name if relative else name
                    need(child_name in allowed or any(p.startswith(child_name + '\\') for p in allowed),
                         'UNDECLARED_OUTPUT_REJECTED')
                    need(child_name in self.owned_outputs, 'UNOWNED_NAMESPACE_OBJECT_REJECTED')
                    child = self.owned_outputs[child_name]
                    self.output_handles.append(child)
                    queue.append((child, child_name))
            else:
                files += 1
                need(relative in allowed and files <= policy['max_created_files'], 'OUTPUT_FILE_BOUND')
        return {'path': path, 'files': files, 'directories': directories,
            'logical_bytes': logical, 'allocated_bytes': allocated, 'records': records,
            'status': 'HELD_OWN_OBJECTS_POINT_ACCOUNTED_NOT_GLOBAL_ABSENCE_OR_PEAK',
            'custody_started_at': self.custody_started_at,
            'observed_at': datetime.now(timezone.utc).isoformat(),
            'Main_owned_object_scope_ref': MAIN_OWNED_OBJECT_POLICY_SCOPE_REF,
            'temporary_peak_bytes': None, 'generated_research_bytes': None}

    def verify_retained(self):
        self._gate()
        need(self.inputs and self.namespace is not None, 'COMPLETE_HELD_INPUT_AND_NAMESPACE_REQUIRED')
        for handle, volume_serial, file_id in self.input_ancestors:
            current = _checked(self.backend, handle, self.volume, directory=True)
            need((current['volume_serial'], current['file_id']) == (volume_serial, file_id),
                 'HELD_INPUT_ANCESTOR_IDENTITY_CHANGED')
        for handle, item, before in self.inputs:
            need(self.backend.info(handle) == before and self.backend.file_hash(handle,
                 item['bytes']) == item['sha256'], 'HELD_INPUT_CHANGED')
        return self.account_outputs()

    def close(self):
        remaining = []
        for handle in reversed(self.handles):
            try:
                self.backend.close(handle)
            except BaseException:
                remaining.append(handle)
        # Only confirmed closes disappear. Failed handles remain owned and
        # retryable; an outer first failure is never replaced by this status.
        self.handles[:] = list(reversed(remaining))
        self.unresolved_handles = list(self.handles)
        need(not remaining, 'NATIVE_HANDLE_CLOSE_FAILED')
