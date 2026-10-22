"""Closed data contract for a possible original-program leaf interface v2.

This pure module is not an issuer, readback transport, launch-guard factory or
executor. All three bindings and the Root/Main sources are deliberately UNBOUND.
It cannot authorize a task, infer native custody, erase the old actor policy or
turn Source fixtures into a READY/loaded/runtime claim.
"""
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
from pathlib import PureWindowsPath
import re

SCHEMA = 'r19_owned_worker_leaf_execution_contract_v2'
READBACK = 'deterministic_preengine_owned_leaf_readback_v2'
RESOURCE = 'owned_worker_job_fixed_leaf_namespace_resources_v3'
LEGACY_RESOURCE = 'owned_worker_job_fixed_leaf_namespace_resources_v2'
SCOPE = 'OWNED_WORKER_JOB+FIXED_LEAF_NAMESPACE'
PAIRS = ('BNB/USDT:USDT', 'BTC/USDT:USDT', 'ETH/USDT:USDT')
# Only real immutable Source literals may replace these, followed by review and
# formal build/adoption. Task fields and caller JSON never bind these constants.
MAIN_THREE_LEAF_SCOPE_REF = {
    'path':'MAIN_FINITE_OWNED_OBJECT_POLICY_SCOPE_DECISION_R1.json','bytes':3765,
    'sha256':'2eb8481427ae222de083c9a35124f31b2d114083f0b7141c80901b0da59ebf7c'}
ROOT_V2_API_SOURCE_SHA256 = 'f06595d25f3e1120297629bbae5d63cc1a992bfea1f3627f14aaeb8e210f2456'
ROOT_V2_RESOURCE_READER_SOURCE_SHA256 = 'fb0d0974b890973588434d1451ad9fae3001485fd0008fb9cb803823195387ce'
CLOSED_LEAF_BINDINGS = {'BNB/USDT:USDT': {'schema': 'r19_owned_worker_leaf_execution_contract_v2', 'pair': 'BNB/USDT:USDT', 'original_task_ref': {'bytes': 36206, 'path': 'r19-threeleaf-economic-source-r1/active-metadata-bound-source-r1/bnb.economic.SOURCE_FROZEN.json', 'sha256': 'daf14946696b5b7f1ae75db364ef98ccb655f589fad39840a786c52f2a7817ca'}, 'original_params_sha256': '463f76736629d1f249a1ea4f05e7426a00df15e559d23798217faa111025d2ca', 'trial_task_id': 'ft9-first-real-research-20261018-r1-owned-v2-bnb-001', 'experiment_id': 'ft9-first-real-research-20261018-r1-owned-v2-bnb-experiment', 'attempt_id': 'ft9-first-real-research-20261018-r1-owned-v2-bnb-attempt-001', 'Main_scope_ref': {'path': 'MAIN_FINITE_OWNED_OBJECT_POLICY_SCOPE_DECISION_R1.json', 'bytes': 3765, 'sha256': '2eb8481427ae222de083c9a35124f31b2d114083f0b7141c80901b0da59ebf7c'}, 'issuer_scope_ref': {'path': '11_packages/research_programs/ft9-first-real-research-20261018-r1/owned-v2/threeleaf-source-r1/issuer-source-scope.json', 'bytes': 686, 'sha256': 'c7d22ae8317fbf8b4e81a637030b0425688188e6c33165998d1d71dd84dbaf2a'}, 'profile_ref': {'path': '11_packages/research_programs/ft9-first-real-research-20261018-r1/owned-v2/threeleaf-source-r1/profile.json', 'bytes': 1156, 'sha256': 'acb7d20f8516172a0e3c5ca7bbb876d54e8faa370c1dd12abdf6bd3925efddd1'}, 'input_manifest_ref': {'path': '11_packages/research_programs/ft9-first-real-research-20261018-r1/owned-v2/threeleaf-source-r1/bnb.input.json', 'bytes': 1329, 'sha256': 'f35bc00e1b26305f1d61624e58d119f490df3f0b1d40c24ec79ff5d6ee204cf2'}, 'output_namespace_authorization_ref': {'path': '11_packages/research_programs/ft9-first-real-research-20261018-r1/owned-v2/threeleaf-source-r1/bnb.output.json', 'bytes': 2354, 'sha256': '845c2b3d50bf0262c63777fd95365a9759c5cf74d6bd5823c0d6a5c1324fdda8'}, 'resource_policy': {'schema': 'owned_worker_job_fixed_leaf_namespace_resources_v3', 'scope': 'OWNED_WORKER_JOB+FIXED_LEAF_NAMESPACE', 'ram_peak_bytes': 2147483648, 'job_active_process_limit': 2, 'output_limit_bytes': 134217728, 'temporary_peak_bytes': 536870912, 'persistent_limit_bytes': 268435456, 'max_created_files': 17, 'max_created_directories': 32, 'stdout_limit_bytes': 9437184, 'stderr_limit_bytes': 262144, 'cpu': {'policy': 'WINDOWS_JOB_HARD_RATE_PLUS_MEASURED_USER_KERNEL_TIME', 'rate_permyriad': 1250, 'max_cpu_100ns': 1800000000, 'max_wall_ms': 300000, 'sampling_interval_ms': 20}, 'actor_policy': 'EXPLICIT_SOURCE_BOUND_NATIVE_WRITER_POLICY_V2'}, 'actor_policy_ref': {'path': '11_packages/research_programs/ft9-first-real-research-20261018-r1/owned-v2/owned_leaf_native_writer_policy_v2.json', 'bytes': 914, 'sha256': '128a6b50930ce8c5132e367a71e787c4b141051b30f5a1e6811e69ca851de992'}, 'source_revision': {'Main_choice_sha256': 'ab3848f2ec9c5f9d1ad57eed4bbb88d2975ad944da24cc1e5a5569e3fde9a043', 'Main_input_selection_sha256': '4570b91f9aceb644cc6320f9f6b22b97a0277d724531e9b1c33c28cd37366d53', 'Main_scope_choice_sha256': '2eb8481427ae222de083c9a35124f31b2d114083f0b7141c80901b0da59ebf7c', 'contract_revision': 'r19-threeleaf-current-active-metadata-source-r1', 'historical_input_ref': {'bytes': 2813, 'path': 'r19-threeleaf-economic-source-r1/derived/bnb.historical-inputs.json', 'sha256': '1af2ec603290a5e6d01acbccef286113f5813a3e8d0c7d8a5afb990d81f82bf5'}, 'identity': {'attempt_id': 'ft9-first-real-research-20261018-r1-owned-v2-bnb-attempt-001', 'candidate_id': 'ft9-first-real-research-20261018-r1-owned-v2-bnb', 'experiment_id': 'ft9-first-real-research-20261018-r1-owned-v2-bnb-experiment', 'trial_task_id': 'ft9-first-real-research-20261018-r1-owned-v2-bnb-001'}, 'leaf_pair': 'BNB/USDT:USDT', 'metadata_binding': {'Main_readonly_receipt_sha256': '8728c857368ffc957826fdfa230fff69cc3fb98358815ff9744fdd388cab1e5f', 'actual_source_id': 'binanceusdm_exchangeinfo_6051160b5d10c011', 'bundle_ref': {'bytes': 2545, 'path': 'r19-threeleaf-economic-source-r1/active-metadata-bound-source-r1/bundles/validator_metadata_bundle_v1_1ffa8c77106f3e4db79fe3603f5fd3cccfb89b7868a525fbf6e199e9adc7f063.json', 'sha256': '1ffa8c77106f3e4db79fe3603f5fd3cccfb89b7868a525fbf6e199e9adc7f063'}, 'contract_ref': {'bytes': 1610, 'path': 'r19-threeleaf-economic-source-r1/active-metadata-bound-source-r1/bnb.metadata.contract.SOURCE.json', 'sha256': '0ac2778604894098324988c321f6d4bebad81a6076dd2cfec24cb1a49604bce1'}, 'raw_exchange_info_sha256': '6051160b5d10c011e9d7ae0b1850420da7ff3d4a90538676c8aa0cf1130cdc92'}, 'original_BTC_task_sha256': 'ab12118623f3678742431b0539f21864003368976e86993f9352b0afcf265b9a', 'schema': 'r19_owned_worker_leaf_execution_contract_v2', 'strategy_contract_ref': {'bytes': 17173, 'path': 'r19-threeleaf-economic-source-r1/derived/bnb.strategy.contract.SOURCE.json', 'sha256': '3d72058d6bd43ec50ea8ef0383ea002119c38c7228063d802ac65c058b8794e9'}, 'strategy_ref': {'bytes': 10128, 'path': 'r19-threeleaf-economic-source-r1/derived/strategies/QFDevelopment02c69f57e5f3da9be6ce42e4.py', 'sha256': 'b81e2a7a9de6c18ac70cb90a9db69f7fae1b7057e060a31fd602e624c11732e9'}}, 'sealed_source_sha256': '33919c3cec863d83ce2ece1e2404ed2968253ff5fdbbdca9f98e9e53bc38a345'}, 'BTC/USDT:USDT': {'schema': 'r19_owned_worker_leaf_execution_contract_v2', 'pair': 'BTC/USDT:USDT', 'original_task_ref': {'bytes': 36205, 'path': 'r19-threeleaf-economic-source-r1/active-metadata-bound-source-r1/btc.economic.SOURCE_FROZEN.json', 'sha256': '3f897935588844f613541779fd12eb89084684b360c526734475c164a6e041c8'}, 'original_params_sha256': '0ab5c4be7f5af960ad82f8f0e9dc53c1a4a626fd5032f6df07fe18ba19de9e28', 'trial_task_id': 'ft9-first-real-research-20261018-r1-owned-v2-btc-001', 'experiment_id': 'ft9-first-real-research-20261018-r1-owned-v2-btc-experiment', 'attempt_id': 'ft9-first-real-research-20261018-r1-owned-v2-btc-attempt-001', 'Main_scope_ref': {'path': 'MAIN_FINITE_OWNED_OBJECT_POLICY_SCOPE_DECISION_R1.json', 'bytes': 3765, 'sha256': '2eb8481427ae222de083c9a35124f31b2d114083f0b7141c80901b0da59ebf7c'}, 'issuer_scope_ref': {'path': '11_packages/research_programs/ft9-first-real-research-20261018-r1/owned-v2/threeleaf-source-r1/issuer-source-scope.json', 'bytes': 686, 'sha256': 'c7d22ae8317fbf8b4e81a637030b0425688188e6c33165998d1d71dd84dbaf2a'}, 'profile_ref': {'path': '11_packages/research_programs/ft9-first-real-research-20261018-r1/owned-v2/threeleaf-source-r1/profile.json', 'bytes': 1156, 'sha256': 'acb7d20f8516172a0e3c5ca7bbb876d54e8faa370c1dd12abdf6bd3925efddd1'}, 'input_manifest_ref': {'path': '11_packages/research_programs/ft9-first-real-research-20261018-r1/owned-v2/threeleaf-source-r1/btc.input.json', 'bytes': 1329, 'sha256': 'd111ddcd3ae1e78a068ccfb04d5978d9b82b4b47a1df6c63402887055d158731'}, 'output_namespace_authorization_ref': {'path': '11_packages/research_programs/ft9-first-real-research-20261018-r1/owned-v2/threeleaf-source-r1/btc.output.json', 'bytes': 2354, 'sha256': '23dd0d2b4b266fe447c395d9cd6513ddc5452c1495533f7b475d5747a90e3407'}, 'resource_policy': {'schema': 'owned_worker_job_fixed_leaf_namespace_resources_v3', 'scope': 'OWNED_WORKER_JOB+FIXED_LEAF_NAMESPACE', 'ram_peak_bytes': 2147483648, 'job_active_process_limit': 2, 'output_limit_bytes': 134217728, 'temporary_peak_bytes': 536870912, 'persistent_limit_bytes': 268435456, 'max_created_files': 17, 'max_created_directories': 32, 'stdout_limit_bytes': 9437184, 'stderr_limit_bytes': 262144, 'cpu': {'policy': 'WINDOWS_JOB_HARD_RATE_PLUS_MEASURED_USER_KERNEL_TIME', 'rate_permyriad': 1250, 'max_cpu_100ns': 1800000000, 'max_wall_ms': 300000, 'sampling_interval_ms': 20}, 'actor_policy': 'EXPLICIT_SOURCE_BOUND_NATIVE_WRITER_POLICY_V2'}, 'actor_policy_ref': {'path': '11_packages/research_programs/ft9-first-real-research-20261018-r1/owned-v2/owned_leaf_native_writer_policy_v2.json', 'bytes': 914, 'sha256': '128a6b50930ce8c5132e367a71e787c4b141051b30f5a1e6811e69ca851de992'}, 'source_revision': {'Main_choice_sha256': 'ab3848f2ec9c5f9d1ad57eed4bbb88d2975ad944da24cc1e5a5569e3fde9a043', 'Main_input_selection_sha256': '4570b91f9aceb644cc6320f9f6b22b97a0277d724531e9b1c33c28cd37366d53', 'Main_scope_choice_sha256': '2eb8481427ae222de083c9a35124f31b2d114083f0b7141c80901b0da59ebf7c', 'contract_revision': 'r19-threeleaf-current-active-metadata-source-r1', 'historical_input_ref': {'bytes': 2820, 'path': 'r19-threeleaf-economic-source-r1/derived/btc.historical-inputs.json', 'sha256': '6f84dc67f21909f96b8b13bb197902c315fb1cdf5df2d1f6ce7895a425ab65ba'}, 'identity': {'attempt_id': 'ft9-first-real-research-20261018-r1-owned-v2-btc-attempt-001', 'candidate_id': 'ft9-first-real-research-20261018-r1-owned-v2-btc', 'experiment_id': 'ft9-first-real-research-20261018-r1-owned-v2-btc-experiment', 'trial_task_id': 'ft9-first-real-research-20261018-r1-owned-v2-btc-001'}, 'leaf_pair': 'BTC/USDT:USDT', 'metadata_binding': {'Main_readonly_receipt_sha256': '8728c857368ffc957826fdfa230fff69cc3fb98358815ff9744fdd388cab1e5f', 'actual_source_id': 'binanceusdm_exchangeinfo_6051160b5d10c011', 'bundle_ref': {'bytes': 2538, 'path': 'r19-threeleaf-economic-source-r1/active-metadata-bound-source-r1/bundles/validator_metadata_bundle_v1_d5b8d3fe13ad292bcbf09b33db93cbcd92f74051a2a482b85db8efef15142162.json', 'sha256': 'd5b8d3fe13ad292bcbf09b33db93cbcd92f74051a2a482b85db8efef15142162'}, 'contract_ref': {'bytes': 1610, 'path': 'r19-threeleaf-economic-source-r1/active-metadata-bound-source-r1/btc.metadata.contract.SOURCE.json', 'sha256': 'f65e517513fcc0eb5f75acc0d16e3783a44a0f4457f1f3eb0e095c197f5a74c7'}, 'raw_exchange_info_sha256': '6051160b5d10c011e9d7ae0b1850420da7ff3d4a90538676c8aa0cf1130cdc92'}, 'original_BTC_task_sha256': 'ab12118623f3678742431b0539f21864003368976e86993f9352b0afcf265b9a', 'schema': 'r19_owned_worker_leaf_execution_contract_v2', 'strategy_contract_ref': {'bytes': 17172, 'path': 'r19-threeleaf-economic-source-r1/derived/btc.strategy.contract.SOURCE.json', 'sha256': '8515ca6a41a629ff5c539c41a7ac988ce4f7f416358fafdd94968a8cb63a8004'}, 'strategy_ref': {'bytes': 10128, 'path': 'r19-threeleaf-economic-source-r1/derived/strategies/QFDevelopmentb898269feb1621e1cdeb381f.py', 'sha256': 'a5e72eeb88321305d953f3c36078cb0e865b81f927567de3ec9057e065ffc156'}}, 'sealed_source_sha256': '1a0ccdad0f99373a23c229ca974948fe60d7d2793f791bb448bff8cfb70878e4'}, 'ETH/USDT:USDT': {'schema': 'r19_owned_worker_leaf_execution_contract_v2', 'pair': 'ETH/USDT:USDT', 'original_task_ref': {'bytes': 36206, 'path': 'r19-threeleaf-economic-source-r1/active-metadata-bound-source-r1/eth.economic.SOURCE_FROZEN.json', 'sha256': 'a7542a43ed70c0cd7d6228db992cf15224425387c82e575c82d00d626d14724a'}, 'original_params_sha256': '7d9591145f11556416ed4eb555155a4364ef0c34b04cac0c13d6f2ad0a7bdd58', 'trial_task_id': 'ft9-first-real-research-20261018-r1-owned-v2-eth-001', 'experiment_id': 'ft9-first-real-research-20261018-r1-owned-v2-eth-experiment', 'attempt_id': 'ft9-first-real-research-20261018-r1-owned-v2-eth-attempt-001', 'Main_scope_ref': {'path': 'MAIN_FINITE_OWNED_OBJECT_POLICY_SCOPE_DECISION_R1.json', 'bytes': 3765, 'sha256': '2eb8481427ae222de083c9a35124f31b2d114083f0b7141c80901b0da59ebf7c'}, 'issuer_scope_ref': {'path': '11_packages/research_programs/ft9-first-real-research-20261018-r1/owned-v2/threeleaf-source-r1/issuer-source-scope.json', 'bytes': 686, 'sha256': 'c7d22ae8317fbf8b4e81a637030b0425688188e6c33165998d1d71dd84dbaf2a'}, 'profile_ref': {'path': '11_packages/research_programs/ft9-first-real-research-20261018-r1/owned-v2/threeleaf-source-r1/profile.json', 'bytes': 1156, 'sha256': 'acb7d20f8516172a0e3c5ca7bbb876d54e8faa370c1dd12abdf6bd3925efddd1'}, 'input_manifest_ref': {'path': '11_packages/research_programs/ft9-first-real-research-20261018-r1/owned-v2/threeleaf-source-r1/eth.input.json', 'bytes': 1329, 'sha256': 'c29636772115fed3fde9db156ef146528ba073b4aaa64ffb0177952186ef089e'}, 'output_namespace_authorization_ref': {'path': '11_packages/research_programs/ft9-first-real-research-20261018-r1/owned-v2/threeleaf-source-r1/eth.output.json', 'bytes': 2354, 'sha256': '8b8452b5d3fa78a1c0ff00c888ff3f1e10bc43b6f9241c9fe45827afe7d83366'}, 'resource_policy': {'schema': 'owned_worker_job_fixed_leaf_namespace_resources_v3', 'scope': 'OWNED_WORKER_JOB+FIXED_LEAF_NAMESPACE', 'ram_peak_bytes': 2147483648, 'job_active_process_limit': 2, 'output_limit_bytes': 134217728, 'temporary_peak_bytes': 536870912, 'persistent_limit_bytes': 268435456, 'max_created_files': 17, 'max_created_directories': 32, 'stdout_limit_bytes': 9437184, 'stderr_limit_bytes': 262144, 'cpu': {'policy': 'WINDOWS_JOB_HARD_RATE_PLUS_MEASURED_USER_KERNEL_TIME', 'rate_permyriad': 1250, 'max_cpu_100ns': 1800000000, 'max_wall_ms': 300000, 'sampling_interval_ms': 20}, 'actor_policy': 'EXPLICIT_SOURCE_BOUND_NATIVE_WRITER_POLICY_V2'}, 'actor_policy_ref': {'path': '11_packages/research_programs/ft9-first-real-research-20261018-r1/owned-v2/owned_leaf_native_writer_policy_v2.json', 'bytes': 914, 'sha256': '128a6b50930ce8c5132e367a71e787c4b141051b30f5a1e6811e69ca851de992'}, 'source_revision': {'Main_choice_sha256': 'ab3848f2ec9c5f9d1ad57eed4bbb88d2975ad944da24cc1e5a5569e3fde9a043', 'Main_input_selection_sha256': '4570b91f9aceb644cc6320f9f6b22b97a0277d724531e9b1c33c28cd37366d53', 'Main_scope_choice_sha256': '2eb8481427ae222de083c9a35124f31b2d114083f0b7141c80901b0da59ebf7c', 'contract_revision': 'r19-threeleaf-current-active-metadata-source-r1', 'historical_input_ref': {'bytes': 2820, 'path': 'r19-threeleaf-economic-source-r1/derived/eth.historical-inputs.json', 'sha256': 'ef00a33e091521b2880c34407f211c7dfcf24d116bd056278f709bf4809c6334'}, 'identity': {'attempt_id': 'ft9-first-real-research-20261018-r1-owned-v2-eth-attempt-001', 'candidate_id': 'ft9-first-real-research-20261018-r1-owned-v2-eth', 'experiment_id': 'ft9-first-real-research-20261018-r1-owned-v2-eth-experiment', 'trial_task_id': 'ft9-first-real-research-20261018-r1-owned-v2-eth-001'}, 'leaf_pair': 'ETH/USDT:USDT', 'metadata_binding': {'Main_readonly_receipt_sha256': '8728c857368ffc957826fdfa230fff69cc3fb98358815ff9744fdd388cab1e5f', 'actual_source_id': 'binanceusdm_exchangeinfo_6051160b5d10c011', 'bundle_ref': {'bytes': 2542, 'path': 'r19-threeleaf-economic-source-r1/active-metadata-bound-source-r1/bundles/validator_metadata_bundle_v1_116d8e22adfb48bb25f0ed575130d4c537c0c3348549af659ca8c714b8a4b001.json', 'sha256': '116d8e22adfb48bb25f0ed575130d4c537c0c3348549af659ca8c714b8a4b001'}, 'contract_ref': {'bytes': 1610, 'path': 'r19-threeleaf-economic-source-r1/active-metadata-bound-source-r1/eth.metadata.contract.SOURCE.json', 'sha256': 'd9be8ccf92ea7bfc7691c8da8acd3c220dc442638151d9264948f34b8ef83eb9'}, 'raw_exchange_info_sha256': '6051160b5d10c011e9d7ae0b1850420da7ff3d4a90538676c8aa0cf1130cdc92'}, 'original_BTC_task_sha256': 'ab12118623f3678742431b0539f21864003368976e86993f9352b0afcf265b9a', 'schema': 'r19_owned_worker_leaf_execution_contract_v2', 'strategy_contract_ref': {'bytes': 17173, 'path': 'r19-threeleaf-economic-source-r1/derived/eth.strategy.contract.SOURCE.json', 'sha256': '6cef7fc79dae62c89fe3992d408515b56990f54c4d3ff88177d9af204c8a6e90'}, 'strategy_ref': {'bytes': 10128, 'path': 'r19-threeleaf-economic-source-r1/derived/strategies/QFDevelopment5333db4fe2a5386c8c3b91d0.py', 'sha256': 'd29d62e277135d96795d5b9b164465df1c20b133bb06906aaa1a8f2bb538db35'}}, 'sealed_source_sha256': '78b3090fa4ad9323f0cf0b59a8edb86e60b0bf7b20115eec4769ba4178d7356f'}}
ACTOR_POLICY = 'EXPLICIT_SOURCE_BOUND_NATIVE_WRITER_POLICY_V2'
CONSTRUCTION_DECISION_SHA256 = 'c93b3cc9df936d05366319e7a7720b3f2f053a49d583f8e4d7433ee45ee66650'
SHA = re.compile('[0-9a-f]{64}')
SOURCE_FIELDS = frozenset(('schema', 'pair', 'original_task_ref',
    'original_params_sha256', 'trial_task_id', 'experiment_id', 'attempt_id',
    'Main_scope_ref', 'issuer_scope_ref', 'profile_ref', 'input_manifest_ref',
    'output_namespace_authorization_ref', 'resource_policy', 'actor_policy_ref',
    'source_revision', 'sealed_source_sha256'))
CPU_FIELDS = frozenset(('policy', 'rate_permyriad', 'max_cpu_100ns',
                       'max_wall_ms', 'sampling_interval_ms'))
RESOURCE_FIELDS = frozenset(('schema', 'scope', 'ram_peak_bytes',
    'job_active_process_limit', 'output_limit_bytes', 'temporary_peak_bytes',
    'persistent_limit_bytes', 'max_created_files', 'max_created_directories',
    'stdout_limit_bytes', 'stderr_limit_bytes', 'cpu', 'actor_policy'))


def need(ok, code):
    if not ok:
        raise ValueError('r19_owned_leaf_v2:' + code)


def encoded(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=True,
        separators=(',', ':'), allow_nan=False).encode('ascii')


def digest(value):
    return hashlib.sha256(encoded(value)).hexdigest()


def source_ref(value):
    need(type(value) is dict and set(value) == {'path', 'bytes', 'sha256'},
         'SOURCE_REF_FIELDS')
    path = value['path']
    need(type(path) is str and 0 < len(path) <= 1024 and
         not path.startswith(('/', '\\')) and ':' not in path and
         all(p not in ('', '.', '..') for p in path.replace('\\', '/').split('/')),
         'FIXED_RELATIVE_SOURCE_REF')
    need(type(value['bytes']) is int and 0 < value['bytes'] <= 1048576 and
         type(value['sha256']) is str and SHA.fullmatch(value['sha256']) is not None,
         'SOURCE_REF_IDENTITY')
    return value


def resource_policy(value):
    need(type(value) is dict and set(value) == RESOURCE_FIELDS and
         value['schema'] in (RESOURCE,LEGACY_RESOURCE) and value['scope'] == SCOPE,
         'EXPLICIT_RESOURCE_SCOPE')
    fields = RESOURCE_FIELDS - {'schema', 'scope', 'cpu', 'actor_policy'}
    need(all(type(value[k]) is int and 0 < value[k] <= 2**63-1 for k in fields) and
         value['job_active_process_limit'] in ((1,2)if value['schema']==RESOURCE else(1,)) and
         value['ram_peak_bytes'] <= 2*1024**3 and
         value['persistent_limit_bytes'] <= 256*1024**2 and
         value['output_limit_bytes'] <= 128*1024**2 and
         value['temporary_peak_bytes'] <= 512*1024**2 and
         value['max_created_files'] <= 17 and value['max_created_directories'] <= 32 and
         value['stdout_limit_bytes'] <= 9*1024**2 and
         value['stderr_limit_bytes'] <= 256*1024, 'FINITE_RESOURCE_TYPES')
    cpu = value['cpu']
    need(type(cpu) is dict and set(cpu) == CPU_FIELDS and
         cpu['policy'] == 'WINDOWS_JOB_HARD_RATE_PLUS_MEASURED_USER_KERNEL_TIME' and
         all(type(cpu[k]) is int for k in CPU_FIELDS - {'policy'}) and
         1 <= cpu['rate_permyriad'] <= 10000 and 0 < cpu['max_cpu_100ns'] <= 1800000000 and
         0 < cpu['max_wall_ms'] <= 300000 and
         1 <= cpu['sampling_interval_ms'] <= 20, 'EXPLICIT_CPU_POLICY')
    # Job rate control is a hard rate; aggregate user+kernel CPU budget is a
    # measured stop policy with a separately reported sampling overshoot. Wall
    # milliseconds remain a different budget and must never be billed as CPU.
    need(value['actor_policy'] == ACTOR_POLICY, 'ACTOR_POLICY_NOT_REMOVED')
    return value


def engine_schema(policy):
    resource_policy(policy)
    return ('deterministic_engine_limits_v4_owned_leaf'if policy['schema']==RESOURCE else
            'deterministic_engine_limits_v3_owned_leaf')


def fixed_binding(pair, task_id=None):
    if task_id is not None and task_id != CLOSED_LEAF_BINDINGS.get(pair, {}).get("trial_task_id"):
        from . import daily_catalog
        return daily_catalog.binding(task_id, pair)
    need(type(pair) is str and pair in PAIRS and set(CLOSED_LEAF_BINDINGS) == set(PAIRS),
         'CLOSED_THREE_PAIR_SOURCE')
    value = CLOSED_LEAF_BINDINGS[pair]
    need(type(value) is dict, 'REAL_LEAF_SOURCE_UNBOUND')
    need(set(value) == SOURCE_FIELDS and value['schema'] == SCHEMA and
         value['pair'] == pair and digest({k:v for k,v in value.items()
          if k != 'sealed_source_sha256'}) == value['sealed_source_sha256'],
         'WHOLE_LEAF_SOURCE')
    need(type(MAIN_THREE_LEAF_SCOPE_REF) is dict and
         encoded(value['Main_scope_ref']) == encoded(MAIN_THREE_LEAF_SCOPE_REF),
         'ACTUAL_MAIN_THREE_SCOPE_UNBOUND')
    for key in ('original_task_ref', 'Main_scope_ref', 'issuer_scope_ref',
                'profile_ref', 'input_manifest_ref',
                'output_namespace_authorization_ref', 'actor_policy_ref'):
        source_ref(value[key])
    need(type(value['original_params_sha256']) is str and
         SHA.fullmatch(value['original_params_sha256']) is not None,
         'ORIGINAL_ECONOMIC_BODY_PIN')
    need(all(type(value[k]) is str and re.fullmatch('[A-Za-z0-9_.:-]{1,200}', value[k])
         for k in ('trial_task_id', 'experiment_id', 'attempt_id')) and
         len({value[k] for k in ('trial_task_id', 'experiment_id', 'attempt_id')}) == 3,
         'EXPLICIT_TRIAL_EXPERIMENT_ATTEMPT')
    resource_policy(value['resource_policy'])
    return value


def validate_task_data(task):
    """Pure comparison only; produces neither a guard nor permission."""
    need(type(task) is dict and task.get('task_type') == 'freqtrade_min_backtest'
         and task.get('target_node') == 'local-01', 'ORIGINAL_TASK_CHANNEL')
    params = task.get('params')
    need(type(params) is dict and type(params.get('pairs')) is list and
         len(params['pairs']) == 1, 'ONE_FIXED_LEAF')
    leaf = fixed_binding(params['pairs'][0], task.get('task_id'))
    need(task.get('task_id') == leaf['trial_task_id'] and
         encoded(params.get('source_revision')) == encoded(leaf['source_revision']) and
         all(params.get(k) is True for k in ('research_only', 'live_forbidden',
             'dry_run_forbidden', 'require_trade_cashflows')) and
         params.get('freqtrade_version') == '2026.9', 'EXPLICIT_BOUND_LEAF')
    return deepcopy(leaf)


def validate_readback_data(reply, task, identity, now):
    """Does not obtain a reply or bless caller dictionaries as native custody.

    The original preengine transport/factory must call this after authenticated
    readback and bind its actual current active-record/claim/lease itself.
    """
    leaf = validate_task_data(task)
    need(all(type(v) is str and SHA.fullmatch(v) is not None for v in
         (ROOT_V2_API_SOURCE_SHA256, ROOT_V2_RESOURCE_READER_SOURCE_SHA256)),
         'ACTUAL_ROOT_V2_SOURCES_UNBOUND')
    fields = {'schema', 'allowed', 'new_lease', 'new_grant', 'canonical_write',
        'task_id', 'claim_id', 'worker_generation', 'runtime_source_hash',
        'params_sha256', 'grant', 'checked_at', 'lease_expires_at',
        'API_loaded_source_sha256', 'resource_reader_source_sha256',
        'Main_scope_ref', 'leaf_source_sha256', 'resource_policy',
        'input_custody_required', 'namespace_custody_required', 'legacy_obligations_ref',
        'engine_limits', 'canonical_claim_lease_expires_at'}
    if leaf['resource_policy']['schema'] == RESOURCE:
        fields.add('canonical_runtime_pid')
    need(type(reply) is dict and set(reply) == fields and reply['schema'] == READBACK
         and reply['allowed'] is True and all(reply[k] is False
          for k in ('new_lease', 'new_grant', 'canonical_write')), 'READBACK_V2_REQUIRED')
    if leaf['resource_policy']['schema'] == RESOURCE:
        need(type(reply['canonical_runtime_pid']) is int and reply['canonical_runtime_pid'] > 0,
             'SIGNED_CANONICAL_RUNTIME_PID_REQUIRED')
    need(all(reply[k] == task[k] for k in ('task_id', 'claim_id', 'worker_generation'))
         and reply['runtime_source_hash'] == identity['runtime_source_hash']
         and reply['worker_generation'] == identity['runtime_instance_id']
         and reply['params_sha256'] == digest(task['params'])
         and encoded(reply['grant']) == encoded(task['params']['deterministic_grant']),
         'CURRENT_CANONICAL_TASK_IDENTITY')
    need(reply['API_loaded_source_sha256'] == ROOT_V2_API_SOURCE_SHA256 and
         reply['resource_reader_source_sha256'] == ROOT_V2_RESOURCE_READER_SOURCE_SHA256 and
         encoded(reply['Main_scope_ref']) == encoded(leaf['Main_scope_ref']) and
         reply['leaf_source_sha256'] == leaf['sealed_source_sha256'] and
         encoded(reply['resource_policy']) == encoded(leaf['resource_policy']) and
         reply['input_custody_required'] is True and reply['namespace_custody_required'] is True,
         'ACTUAL_V2_SOURCE_AND_CUSTODY_CONTRACT')
    source_ref(reply['legacy_obligations_ref'])
    need(type(now) is datetime and now.tzinfo is not None, 'ACTUAL_AWARE_CLOCK')
    parse = lambda v: datetime.fromisoformat(v.replace('Z', '+00:00')).astimezone(timezone.utc)
    checked, expiry, canonical_expiry = (parse(reply['checked_at']),
        parse(reply['lease_expires_at']), parse(reply['canonical_claim_lease_expires_at']))
    need(0 <= (now - checked).total_seconds() <= 5 and now < expiry == canonical_expiry,
         'FRESH_SAME_LEASE_ONLY')
    return deepcopy(reply)


def selected(params):
    value = params.get('source_revision') if type(params) is dict else None
    return type(value) is dict and value.get('schema') in (SCHEMA, 'r25_owned_worker_daily_execution_contract_v1')


def require_native_data_path(path):
    """Shape only. Native open handles/file IDs/hash must be produced separately."""
    need(type(path) is str, 'FIXED_D_INPUT_PATH')
    value = PureWindowsPath(path)
    need(value.is_absolute() and value.drive.upper() == 'D:' and
         '..' not in value.parts, 'FIXED_D_INPUT_PATH')
    return value
