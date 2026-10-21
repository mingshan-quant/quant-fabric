"""Exact frozen-R4 Source adapter; no strategy execution, authority, IO or admission.

The original claim/CP/capsule keeps ORIGINAL params. Only typed contract/cost leaf
validators receive execution_view(). Its explicit projection retains the v1
parent and unchanged fees/slippage/stress/funding. Generic requests do not select
this branch. A task-declared native profile/evidence ref is not runtime proof;
the unchanged original runtime resolver, source inventory and owned process are
still mandatory. This module never reads the ref or manufactures observed facts.
"""
import qf_owned_leaf_economics_v2 as owned_v2

import ast
from copy import deepcopy
from datetime import datetime
import hashlib
import json
import re

ADAPTER_ID = 'exact-original-R4-typed-FT9-r2-196'
CONTROL_KEY = 'typed_R4_execution'
RUNTIME_CCXT_FORWARD = {'schema': 'exact_R4_AS_OF_to_loaded_CCXT_control_v1', 'frozen_as_of_ccxt_version': '4.5.76', 'loaded_ccxt_version': '4.5.84', 'ccxt_init_bytes': 16222, 'ccxt_init_sha256': '66205b2edc7ee8e46a3764ee506c6b2e431189ddd6cd804cfdea2aac947c98c2', 'original_bundle_sha256': 'fbbf94bc16f88d553a5db71384556fd910d33c5aeb2fc1a719d292159e9b6712', 'original_execution_contract_sha256': '115e4de372094816083bff318b42cb4b497ba7fc0bfe238d92622f4f04dc2b8e'}
PREDICATES = ('BASELINE', 'CONTROL', 'STRATEGY', 'DSL', 'NATIVE_PROFILE', 'EVIDENCE_REF', 'COST', 'DURATION')
ORIGINAL_TASK_SHA256 = 'ab12118623f3678742431b0539f21864003368976e86993f9352b0afcf265b9a'
ORIGINAL_TASK_BYTES = 34467
STRATEGY_SHA256 = 'a5e72eeb88321305d953f3c36078cb0e865b81f927567de3ec9057e065ffc156'
EXPECTED_NATIVE = {
 'schema': 'qf_native_execution_contract_v3', 'cashflow_schema': 'cashflow_evidence_v2',
 'freqtrade_version': '2026.9', 'source_commit': '1f394eaebc2f46a83d26971388628707802f8602',
 'trade_model_sha256': '0967c4702b0b57e8fdabeb915d205a7fcfca43b5a224708660b733b7260931c6',
 'exchange_sha256': 'd37a2ed3eeb1b27ea20d154188f3098489e2f578a8143b54894d9929543dfbfb',
 'backtesting_sha256': '1b185dfe44e5b0cbab0f2e35fae8c6f545c9aa987d556cd019bea1bd8880bfd1',
 'freqtradebot_sha256': '74b5acdce9e60e94b00161c17d73813fb38b94b157c0caf4a03fb7cb86ca8294'}
# Original economic/body values are embedded data, never compiled or executed.
BASELINE = json.loads('{"artifact_deploy_scope":"ephemeral_research_only","auto_download_missing_data":false,"backtest_cache_policy":"none","candidate_contract_path":"/opt/quant-fabric/11_packages/research_programs/ft9-first-real-research-20261018-r1/registration-r4-complete-data/ft9-first-real-research-20261018-r1-trial-ft9-v1.contract.json","candidate_id":"ft9-first-real-research-20261018-r1-trial-ft9-v1","candidate_stage":"discovery","cashflow_evidence_contract":{"amount_semantics":"freqtrade_base_currency","evidence_class":"development","fee_rate_per_leg":"0.0005","freqtrade_version":"2026.9","market_type":"futures","max_trades":1000,"position_model":"single_entry_single_exit","preregistered_stress":{"additional_fee_rate":"0","adverse_funding_rate_once":"0","close_slippage_rate":"0.001","open_slippage_rate":"0.001","registration_id":"ft9-first-real-research-20261018-r1-trial-ft9-v1"},"schema":"cashflow_evidence_v1","slippage":{"close_rate":"0.0005","open_rate":"0.0005"},"stake_currency":"USDT"},"config_profile":"bnb_usdt_futures_public","cost_model":{"fee_per_side":0.0005,"funding":"native_actual_settlements_signed","leverage":1.0,"slippage_per_side":0.0005,"stake_amount_usdt":100.0,"stress_slippage_per_side":0.001,"version":"actual-notional-fee-funding-slippage-v1"},"cost_model_version":"actual-notional-fee-funding-slippage-v1","data_fingerprint":"f07503f12b8c1a74aaf79eabc48071d5d5062053b880470f3c31e357da55dcee","data_pairs":["BTC/USDT:USDT"],"data_requirements":{"data_pairs":["BTC/USDT:USDT"],"execution_pairs":["BTC/USDT:USDT"],"required_components":["ohlcv","mark","funding"],"startup_candle_count_1h":240,"timeframes":["1h"]},"deploy_forbidden":true,"deterministic_validator_metadata":{"bundle_filename":"validator_metadata_bundle_v1_fbbf94bc16f88d553a5db71384556fd910d33c5aeb2fc1a719d292159e9b6712.json","bundle_sha256":"fbbf94bc16f88d553a5db71384556fd910d33c5aeb2fc1a719d292159e9b6712","candidate_id":"ft9-first-real-research-20261018-r1-trial-ft9-v1","ccxt_version_expected":"4.5.76","contract_hash_algorithm":"sha256_canonical_json_utf8_sort_keys_compact_v1","exchange":"binanceusdm","execution_assumption_semantic_class":"PRE_REGISTERED_EXECUTION_ASSUMPTION","execution_contract_revision":"2","execution_contract_sha256":"115e4de372094816083bff318b42cb4b497ba7fc0bfe238d92622f4f04dc2b8e","fee_source":"task_explicit_only","freqtrade_version_expected":"2026.9","historical_truth":false,"implementation_change_class":"automatic_content_addressed_metadata_supply_v1","implementation_release":"V1.1.23.84","market_type":"futures","metadata_bundle_schema_version":"deterministic_validator_metadata_bundle_v1","metadata_semantic_class":"AS_OF_AUTHORITATIVE_SNAPSHOT","metadata_supply_schema_version":"deterministic_validator_metadata_supply_v1","network_mode":"offline_replay_fail_closed","raw_exchange_info_sha256":"4fd2128242fda168e7a6114e15df58769785beb229fcaeb0456be81cefc23fb0","required_symbols":["BTC/USDT:USDT"],"schema_version":"deterministic_validator_execution_contract_v1","source_id":"binanceusdm_exchangeinfo_4fd2128242fda168","source_observed_at":"2026-09-13T13:34:58.873156Z","strategy_contract_sha256":"d9a3528b2c9ba76360b1be2779f83d01f91cfb54c9e7eb4d1b41f02f6ba0b314"},"dry_run_forbidden":true,"economic_hypothesis":"On BTC/USDT:USDT 1h, a futures/mark dislocation ratio (close/mark_close) becomes stretched relative to its own trailing 90-bar mean, and a negative deviation (mark richer than futures) reverts upward while a positive deviation reverts downward. Testable form in DSL v3: r = (close/mark_close) - rolling_mean(r, W, baseline_lag=1), with W=90, exactly reproducing the parent\'s basis deviation and sign convention using explicit divide and subtract, without the parent\'s min_periods=36 relaxation and without a z-scale division (std denominator avoided as a deliberate simplification).","economic_mechanism":"cross-feature_relative_value_reversion_via_explicit_arithmetic","edge_class":"asset_specific_alpha","evidence_authority_class":"DEVELOPMENT_EXPOSED_NOT_INDEPENDENT_OOS","exchange":"binanceusdm","execution_asset":"BTC/USDT:USDT","execution_contract_sha256":"115e4de372094816083bff318b42cb4b497ba7fc0bfe238d92622f4f04dc2b8e","experiment_kind":"REPLICATION","experiment_type":"PARAMETER","external_fetch_forbidden":true,"falsifiers":["Composed-lookback path exceeds 240 or any path uses incomplete rolling windows, invalidating the construction rather than the mechanism","Rolling-mean deviation fails to separate reversion from continuation on the retained research window (e.g. returns following top-decile positive deviation are non-negative on average)","Mean-reversion signal is indistinguishable from own-price temporal momentum on the same bars (correlated positions), so the mark relation adds nothing","Trade count exceeds the 1000 representable limit, marking any run INVALID rather than supportive","Zero/nonfinite mark_close or divide output propagating as missing collapses the feature to an unusable fraction of bars","After accounting for 0.0005 fee + 0.0005 slippage per side (0.001 stress) plus actual funding, net is not distinguishable from zero"],"feature_sidecars":[],"fee":0.0005,"freqtrade_version":"2026.9","fresh_reason":"Pre-register one version-bound replication of this already exposed, immutable BTC futures/mark DSLv3 plan under exact Freqtrade2026.9, preserving all strategy parameters/data identities/cost rates. No new independent mechanism, fitting or outcome claim.","generated_by":"governed_research_program_v1","historical_ranges":{"1h":{"end_date":"20260711","start_date":"2025-05-22"}},"hot_asset":"BTC/USDT:USDT","hypothesis_id":"ft9-first-real-research-20261018-r1-trial-ft9-v1","independent_mechanism_increment":false,"information_role":"VERSION_BOUND_REPLICATION_NOT_NEW_INDEPENDENT_INFORMATION","informative_pairs":[{"candle_type":"mark","pair":"BTC/USDT:USDT","timeframe":"1h"}],"initial_balance":10000,"knowledge_cutoff":"20260711","leverage":1,"live_forbidden":true,"margin_mode":"isolated","market_type":"futures","max_open_trades":1,"mechanism_family":"cross-feature_relative_value_reversion_via_explicit_arithmetic","mechanism_family_lineage_sha256":"2f8e60b691f35049078468349e442f280936595bebe14ca80acb011de87fbfad","mechanism_lineage_id":"mechanism_2f8e60b691f350490784","no_automatic_promotion":true,"no_real_funds":true,"outcome_exposure":{"dsl_source_sha256":"7f92c67204eafea1e780ebba6ce4f60c02fb2b25f3b1ca8ae8f264259d135300","execution_key_from_caller":"14fd61b608f44eb5c1516d2ceba3cf1ae6208c67a1c1db8023d99e69c32ab31f","exposed_before_design":true,"external_literature_claimed":false,"information_source_claim":"frozen_material_projection bound by input_request_sha256 a94d728527329efca737579b48c4aa2283bbacb813df94455299a99987156063; parent excerpt source_sha256 ce3fe7fda3092591baa1b704ab4c764e46f2d6996f3ece70f14545af05af45a6; no external data, network, or fills","mechanism_relation_claim":"futures/mark relative-value: ratio = close/mark_close is the parent basis plus one; basis_dev = ratio - prior full-window rolling mean of ratio reproduces (basis - prior mean) with identical sign; entries reversion toward the trailing mean, shorts when futures are rich versus mark and longs when mark is rich versus futures. Temporal pct_change and temporal difference are not used as substitutes for the cross-feature ratio.","new_independent_evidence":false,"parent_evidence_refs":[{"path":"03_evidence/inbox/2026-09-29T01-37-04_local-01_dfb75f78c65d_freqtrade_min_backtest_local-01_20260929T013702Z.json","sha256":"3703c0cc836cf9724af3f9ac22dc685649048de1735d7466844138c585c568bd"},{"path":"03_evidence/inbox/2026-09-30T12-26-50_local-01_7e3b278d97cf_deepseek_harness_real_research_local-01_20260930T122648Z.json","sha256":"fd33efaff38db065556b7b69d65a72e22a03a4b3e18440320ead1ee12dbe77b2"}],"proposal_sha256":"3fcfcfde2056df0fc3a7c34eedeb682a6ef366751bd283ef42993ac4e02e2242","source_bundle_sha256":"97d7f67d6278826250041adc45f6dc2db1e2506e8ff07eaf087c3b88b1d121dd","type":"model_proposed_bounded_dsl_development","uncertainty_claim":"High: 48 preview bars cannot estimate 90-bar statistics, and historical_as_of_revision_availability is NOT_PROVEN. The mechanism\'s economic value is unproven; negative development cashflows in the artifact came from a different own-price momentum mechanism and say nothing about this basis relation. Sign convention and mean-reversion prior are inherited from a source excerpt, not validated. Cost dominance observed in high-churn runs (c06 price+44.6 vs fees 447.2) makes a mean-reversion edge plausible only at low turnover, which is untested here."},"pair":"BTC/USDT:USDT","pairs":["BTC/USDT:USDT"],"parameter_set":{"dsl_contract_sha256":"6e17114aa84b8d614c87c7492d7544d5aa437230877f1d13b7a43c4b7e4f9d49"},"parent_candidate_ids":["economic-loop-c01-finite-governed-successor-08-run-01-trial"],"parent_lineage":"83e4e314051dde81b841877d2e3c1d93412dbd461af49d1881f691737a727f69","require_cashflow_worker_identity":{"manifest_identity_hash":null,"package_hash":"0d03fab0812121384feca91007a72ce0b7019b72dca335fae6bfb937e5724778","source_hash":"3e27502d734eb8daf7d9b11e1ab67f4812b304cd825c95fb0f2938a318a6e03f","version":"1.1.23.193"},"require_native_execution_contract_v1":true,"require_trade_cashflows":true,"require_worker_version":"1.1.23.193","required_components":["ohlcv","mark","funding"],"research_axis":"bounded_dsl_development","research_identity":{"cost_model":{"fee_per_side":0.0005,"funding":"native_actual_settlements_signed","leverage":1.0,"slippage_per_side":0.0005,"stake_amount_usdt":100.0,"stress_slippage_per_side":0.001,"version":"actual-notional-fee-funding-slippage-v1"},"information_role":"VERSION_BOUND_REPLICATION_NOT_NEW_INDEPENDENT_INFORMATION","information_source":[{"component":"mark","sha256":"45607443897aadc7a5c98f28e831c25ab2584d98517fc4c0d86c9c037c389091"},{"component":"ohlcv","sha256":"0bf3b00e2905db4db6e3060b1ab77901194974acf4d24d75350bd2ee2af6e57f"}],"intervention":{"execution_contract":{"can_short":true,"deploy_forbidden":true,"dry_run_forbidden":true,"features":[{"name":"m","source":{"column":"mark_close","kind":"informative","lag_buckets":1},"transforms":[]},{"name":"ratio","source":{"column":"close","kind":"candle","lag_buckets":1},"transforms":[{"feature":"m","op":"divide","zero_denominator_policy":"propagate_missing_no_fill"}]},{"name":"ratio_mean","source":{"feature":"ratio","kind":"feature"},"transforms":[{"baseline_lag":1,"min_periods":90,"op":"rolling_mean","window":90}]},{"name":"basis_dev","source":{"feature":"ratio","kind":"feature"},"transforms":[{"feature":"ratio_mean","op":"subtract"}]}],"live_forbidden":true,"research_only":true,"risk":{"minimal_roi":{"0":0.05},"stoploss":-0.05},"runtime_inputs":{"data_quality":{"missing_value_policy":"propagate_missing_no_fill","schema_version":"feature_sidecar_data_quality_v2","sidecar_payload_schema":"quant_fabric_feature_sidecar_v2"},"informative_columns":["mark_close"],"informative_pairs":[{"candle_type":"mark","fmt":"mark_{column}","method_name":"populate_informative_0","pair":"BTC/USDT:USDT","timeframe":"1h"}],"sidecar_fields":[]},"schema_version":"deterministic_hypothesis_dsl_v3","signals":{"enter_long":{"feature":"basis_dev","op":"lt","value":0},"enter_short":{"feature":"basis_dev","op":"gt","value":0},"exit_long":{"feature":"basis_dev","op":"gte","value":0},"exit_short":{"feature":"basis_dev","op":"lte","value":0}},"startup_candle_count":240,"timeframe":"1h"},"falsifiers":["Composed-lookback path exceeds 240 or any path uses incomplete rolling windows, invalidating the construction rather than the mechanism","Rolling-mean deviation fails to separate reversion from continuation on the retained research window (e.g. returns following top-decile positive deviation are non-negative on average)","Mean-reversion signal is indistinguishable from own-price temporal momentum on the same bars (correlated positions), so the mark relation adds nothing","Trade count exceeds the 1000 representable limit, marking any run INVALID rather than supportive","Zero/nonfinite mark_close or divide output propagating as missing collapses the feature to an unusable fraction of bars","After accounting for 0.0005 fee + 0.0005 slippage per side (0.001 stress) plus actual funding, net is not distinguishable from zero"],"hypothesis":"On BTC/USDT:USDT 1h, a futures/mark dislocation ratio (close/mark_close) becomes stretched relative to its own trailing 90-bar mean, and a negative deviation (mark richer than futures) reverts upward while a positive deviation reverts downward. Testable form in DSL v3: r = (close/mark_close) - rolling_mean(r, W, baseline_lag=1), with W=90, exactly reproducing the parent\'s basis deviation and sign convention using explicit divide and subtract, without the parent\'s min_periods=36 relaxation and without a z-scale division (std denominator avoided as a deliberate simplification)."},"mechanism":"cross-feature_relative_value_reversion_via_explicit_arithmetic","parent_lineage":"83e4e314051dde81b841877d2e3c1d93412dbd461af49d1881f691737a727f69","sample_class":"DEVELOPMENT_EXPOSED_NOT_INDEPENDENT_OOS","window":"20250601-20260712"},"research_input_artifact":{"artifact_id":"ft9-first-real-research-20261018-r1-trial-ft9-v1","artifact_version":"v1","bundle_sha256":"1776f087669697e6a454851bfbd65de9c11a9c5cc778e80e03178a3cabde6654","bundle_url":"https://47.239.19.85:18080/api/research-artifact/qf_research_artifact_ft9-first-real-research-20261018-r1-trial-ft9-v1_v1.zip","manifest_sha256":"14c9a9204ee6af85e8258a0a3da363a8bbf7ab7e9f9d9a2fae0e8b8aca170ca7","manifest_url":"https://47.239.19.85:18080/api/research-artifact/qf_research_artifact_ft9-first-real-research-20261018-r1-trial-ft9-v1_v1.json","required_components":["ohlcv","mark","funding"],"research_identity":{"candidate_id":"ft9-first-real-research-20261018-r1-trial-ft9-v1","execution_contract_sha256":"115e4de372094816083bff318b42cb4b497ba7fc0bfe238d92622f4f04dc2b8e","pair":"BTC/USDT:USDT","pairs":["BTC/USDT:USDT"],"strategy_artifact_sha256":"a5e72eeb88321305d953f3c36078cb0e865b81f927567de3ec9057e065ffc156","strategy_contract_sha256":"d9a3528b2c9ba76360b1be2779f83d01f91cfb54c9e7eb4d1b41f02f6ba0b314","timeframe":"1h","timerange":"20250601-20260712"},"research_identity_sha256":"cae54f2d2b56128a016e48585c537e5b94217923d45ccd2fcc15775cf4a8bd71","source_mode":"hub_prepared_offline"},"research_only":true,"research_program_id":"ft9-first-real-research-20261018-r1","research_program_trial_id":"trial","research_semantic_sha256":"668b81ef0f43adfb65130afe2cc3aa8e2ca33ded8f164547c71501ea4f7db886","sample_class":"DEVELOPMENT_EXPOSED_NOT_INDEPENDENT_OOS","semantic_lineage_sha256":"2f8e60b691f35049078468349e442f280936595bebe14ca80acb011de87fbfad","slippage_assumption":0.0005,"source_provenance":{"dsl_source_sha256":"7f92c67204eafea1e780ebba6ce4f60c02fb2b25f3b1ca8ae8f264259d135300","execution_key_from_caller":"14fd61b608f44eb5c1516d2ceba3cf1ae6208c67a1c1db8023d99e69c32ab31f","exposed_before_design":true,"external_literature_claimed":false,"information_source_claim":"frozen_material_projection bound by input_request_sha256 a94d728527329efca737579b48c4aa2283bbacb813df94455299a99987156063; parent excerpt source_sha256 ce3fe7fda3092591baa1b704ab4c764e46f2d6996f3ece70f14545af05af45a6; no external data, network, or fills","mechanism_relation_claim":"futures/mark relative-value: ratio = close/mark_close is the parent basis plus one; basis_dev = ratio - prior full-window rolling mean of ratio reproduces (basis - prior mean) with identical sign; entries reversion toward the trailing mean, shorts when futures are rich versus mark and longs when mark is rich versus futures. Temporal pct_change and temporal difference are not used as substitutes for the cross-feature ratio.","new_independent_evidence":false,"parent_evidence_refs":[{"path":"03_evidence/inbox/2026-09-29T01-37-04_local-01_dfb75f78c65d_freqtrade_min_backtest_local-01_20260929T013702Z.json","sha256":"3703c0cc836cf9724af3f9ac22dc685649048de1735d7466844138c585c568bd"},{"path":"03_evidence/inbox/2026-09-30T12-26-50_local-01_7e3b278d97cf_deepseek_harness_real_research_local-01_20260930T122648Z.json","sha256":"fd33efaff38db065556b7b69d65a72e22a03a4b3e18440320ead1ee12dbe77b2"}],"proposal_sha256":"3fcfcfde2056df0fc3a7c34eedeb682a6ef366751bd283ef42993ac4e02e2242","source_bundle_sha256":"97d7f67d6278826250041adc45f6dc2db1e2506e8ff07eaf087c3b88b1d121dd","type":"model_proposed_bounded_dsl_development","uncertainty_claim":"High: 48 preview bars cannot estimate 90-bar statistics, and historical_as_of_revision_availability is NOT_PROVEN. The mechanism\'s economic value is unproven; negative development cashflows in the artifact came from a different own-price momentum mechanism and say nothing about this basis relation. Sign convention and mean-reversion prior are inherited from a source excerpt, not validated. Cost dominance observed in high-churn runs (c06 price+44.6 vs fees 447.2) makes a mean-reversion edge plausible only at low turnover, which is untested here.","version_bound_forward":{"native_runtime_verified":false,"new_independent_evidence":false,"required_freqtrade_version":"2026.9","source_contract_sha256":"8fc2bf28ed8508015c9d22328cc2312733621b2722903bf87dca252a90abda16","source_task_sha256":"0328261949e538077658b06bb530d8b6126e134158b4e2f9cdea276bde2bb5c7","strategy_body_exactly_reused":true}},"stake_amount":100,"stake_currency":"USDT","strategy":"QFDevelopmentb898269feb1621e1cdeb381f","strategy_artifact_id":"ft9-first-real-research-20261018-r1-trial-ft9-v1","strategy_artifact_sha256":"a5e72eeb88321305d953f3c36078cb0e865b81f927567de3ec9057e065ffc156","strategy_class":"QFDevelopmentb898269feb1621e1cdeb381f","strategy_contract_sha256":"d9a3528b2c9ba76360b1be2779f83d01f91cfb54c9e7eb4d1b41f02f6ba0b314","strategy_file_content":"\\"\\"\\"Generated from a bounded research-only hypothesis contract.\\"\\"\\"\\nimport json\\nimport os\\nfrom pathlib import Path\\n\\nimport numpy as np\\nimport pandas as pd\\nfrom pandas import DataFrame\\nfrom freqtrade.strategy import IStrategy, informative\\n\\n\\nclass QFDevelopmentb898269feb1621e1cdeb381f(IStrategy):\\n    INTERFACE_VERSION = 3\\n    timeframe = \\"1h\\"\\n    can_short = True\\n    startup_candle_count = 240\\n    process_only_new_candles = True\\n    minimal_roi = {\'0\': 0.05}\\n    stoploss = -0.05\\n    trailing_stop = False\\n    use_exit_signal = True\\n    DSL_CONTRACT = json.loads(\'{\\"can_short\\":true,\\"deploy_forbidden\\":true,\\"dry_run_forbidden\\":true,\\"features\\":[{\\"name\\":\\"m\\",\\"source\\":{\\"column\\":\\"mark_close\\",\\"kind\\":\\"informative\\",\\"lag_buckets\\":1},\\"transforms\\":[]},{\\"name\\":\\"ratio\\",\\"source\\":{\\"column\\":\\"close\\",\\"kind\\":\\"candle\\",\\"lag_buckets\\":1},\\"transforms\\":[{\\"feature\\":\\"m\\",\\"op\\":\\"divide\\",\\"zero_denominator_policy\\":\\"propagate_missing_no_fill\\"}]},{\\"name\\":\\"ratio_mean\\",\\"source\\":{\\"feature\\":\\"ratio\\",\\"kind\\":\\"feature\\"},\\"transforms\\":[{\\"baseline_lag\\":1,\\"min_periods\\":90,\\"op\\":\\"rolling_mean\\",\\"window\\":90}]},{\\"name\\":\\"basis_dev\\",\\"source\\":{\\"feature\\":\\"ratio\\",\\"kind\\":\\"feature\\"},\\"transforms\\":[{\\"feature\\":\\"ratio_mean\\",\\"op\\":\\"subtract\\"}]}],\\"live_forbidden\\":true,\\"research_only\\":true,\\"risk\\":{\\"minimal_roi\\":{\\"0\\":0.05},\\"stoploss\\":-0.05},\\"runtime_inputs\\":{\\"data_quality\\":{\\"missing_value_policy\\":\\"propagate_missing_no_fill\\",\\"schema_version\\":\\"feature_sidecar_data_quality_v2\\",\\"sidecar_payload_schema\\":\\"quant_fabric_feature_sidecar_v2\\"},\\"informative_columns\\":[\\"mark_close\\"],\\"informative_pairs\\":[{\\"candle_type\\":\\"mark\\",\\"fmt\\":\\"mark_{column}\\",\\"method_name\\":\\"populate_informative_0\\",\\"pair\\":\\"BTC/USDT:USDT\\",\\"timeframe\\":\\"1h\\"}],\\"sidecar_fields\\":[]},\\"schema_version\\":\\"deterministic_hypothesis_dsl_v3\\",\\"signals\\":{\\"enter_long\\":{\\"feature\\":\\"basis_dev\\",\\"op\\":\\"lt\\",\\"value\\":0},\\"enter_short\\":{\\"feature\\":\\"basis_dev\\",\\"op\\":\\"gt\\",\\"value\\":0},\\"exit_long\\":{\\"feature\\":\\"basis_dev\\",\\"op\\":\\"gte\\",\\"value\\":0},\\"exit_short\\":{\\"feature\\":\\"basis_dev\\",\\"op\\":\\"lte\\",\\"value\\":0}},\\"startup_candle_count\\":240,\\"timeframe\\":\\"1h\\"}\')\\n\\n    @informative(\\"1h\\", \\"BTC/USDT:USDT\\", candle_type=\\"mark\\", fmt=\\"mark_{column}\\")\\n    def populate_informative_0(self, dataframe: DataFrame, metadata: dict) -> DataFrame:\\n        return dataframe\\n\\n    def _feature_sidecar_series(self, dataframe: DataFrame, field: str):\\n        sidecar_path = os.environ.get(\\"QF_RESEARCH_FEATURE_SIDECAR\\", \\"\\")\\n        if not sidecar_path:\\n            raise ValueError(\\"QF_RESEARCH_FEATURE_SIDECAR_missing\\")\\n        payload = json.loads(Path(sidecar_path).read_text(encoding=\\"utf-8\\"))\\n        quality_contract = (\\n            self.DSL_CONTRACT.get(\\"runtime_inputs\\", {}).get(\\"data_quality\\")\\n            or {}\\n        )\\n        if quality_contract:\\n            if payload.get(\\"schema_version\\") != quality_contract.get(\\n                \\"sidecar_payload_schema\\"\\n            ):\\n                raise ValueError(\\"feature_sidecar_payload_schema_mismatch\\")\\n            observed_quality = payload.get(\\"data_quality\\") or {}\\n            if observed_quality.get(\\"missing_value_policy\\") != \\"not_materialized_no_fill\\":\\n                raise ValueError(\\"feature_sidecar_missing_value_policy_mismatch\\")\\n        records = payload.get(\\"records\\")\\n        if not isinstance(records, list) or not records:\\n            raise ValueError(\\"feature_sidecar_records_missing\\")\\n        mapping = {\\n            int(row[\\"timestamp_ms\\"]): float(row[field])\\n            for row in records\\n            if isinstance(row, dict)\\n            and row.get(\\"timestamp_ms\\") is not None\\n            and row.get(field) is not None\\n        }\\n        timestamps = pd.to_datetime(dataframe[\\"date\\"], utc=True).map(\\n            lambda value: int(pd.Timestamp(value).value // 1_000_000)\\n        )\\n        series = pd.Series(timestamps.map(mapping), index=dataframe.index, dtype=\\"float64\\")\\n        if int(series.notna().sum()) == 0:\\n            frame_range = (\\n                f\\"{int(timestamps.min())}:{int(timestamps.max())}\\"\\n                if len(timestamps) else \\"empty\\"\\n            )\\n            sidecar_range = f\\"{min(mapping)}:{max(mapping)}\\" if mapping else \\"empty\\"\\n            raise ValueError(\\n                f\\"feature_sidecar_field_unmatched:{field}:\\"\\n                f\\"dataframe_ms={frame_range}:sidecar_ms={sidecar_range}\\"\\n            )\\n        return series\\n\\n    def _source_series(self, dataframe: DataFrame, source: dict):\\n        kind = source[\\"kind\\"]\\n        if kind == \\"feature\\":\\n            return dataframe[source[\\"feature\\"]].astype(float)\\n        if kind == \\"sidecar\\":\\n            series = self._feature_sidecar_series(dataframe, source[\\"field\\"])\\n        else:\\n            series = dataframe[source[\\"column\\"]].astype(float)\\n        return series.shift(int(source[\\"lag_buckets\\"]))\\n\\n    def _transform(self, dataframe: DataFrame, series, transform: dict):\\n        op = transform[\\"op\\"]\\n        if op == \\"abs\\":\\n            return series.abs()\\n        if op == \\"clip\\":\\n            return series.clip(lower=transform.get(\\"lower\\"), upper=transform.get(\\"upper\\"))\\n        if op == \\"difference\\":\\n            return series.diff(int(transform[\\"periods\\"]))\\n        if op == \\"log\\":\\n            return np.log(series.clip(lower=float(transform.get(\\"floor\\", 1e-12))))\\n        if op == \\"multiply\\":\\n            other = dataframe[transform[\\"feature\\"]] if transform.get(\\"feature\\") else float(transform[\\"value\\"])\\n            return series * other\\n        if op == \\"pct_change\\":\\n            return series.pct_change(int(transform[\\"periods\\"]), fill_method=None)\\n        if op in {\\"add\\", \\"subtract\\", \\"divide\\"}:\\n            left = series.where(np.isfinite(series), float(\\"nan\\"))\\n            if \\"feature\\" in transform:\\n                other = dataframe[transform[\\"feature\\"]].astype(float)\\n                other = other.where(np.isfinite(other), float(\\"nan\\"))\\n            else:\\n                other = float(transform[\\"value\\"])\\n            with np.errstate(divide=\\"ignore\\", invalid=\\"ignore\\", over=\\"ignore\\"):\\n                if op == \\"add\\":\\n                    result = left + other\\n                elif op == \\"subtract\\":\\n                    result = left - other\\n                else:\\n                    denominator = other.mask(other == 0) if isinstance(other, pd.Series) else other\\n                    result = left / denominator\\n            return result.where(np.isfinite(result), float(\\"nan\\"))\\n        window = int(transform[\\"window\\"])\\n        minimum = int(transform.get(\\"min_periods\\", window))\\n        lag = int(transform.get(\\"baseline_lag\\", 1 if op == \\"rolling_z\\" else 0))\\n        if op == \\"rolling_mean\\":\\n            return series.rolling(window, min_periods=minimum).mean().shift(lag)\\n        if op == \\"rolling_std\\":\\n            return series.rolling(window, min_periods=minimum).std().shift(lag)\\n        if op == \\"rolling_z\\":\\n            mean = series.rolling(window, min_periods=minimum).mean().shift(lag)\\n            scale = series.rolling(window, min_periods=minimum).std().shift(lag)\\n            return (series - mean) / scale.replace(0, float(\\"nan\\"))\\n        raise ValueError(f\\"unsupported_transform:{op}\\")\\n\\n    def _condition(self, dataframe: DataFrame, node: dict):\\n        op = node[\\"op\\"]\\n        if op == \\"all\\":\\n            result = pd.Series(True, index=dataframe.index, dtype=\\"bool\\")\\n            for child in node[\\"args\\"]:\\n                result &= self._condition(dataframe, child)\\n            return result.fillna(False)\\n        if op == \\"any\\":\\n            result = pd.Series(False, index=dataframe.index, dtype=\\"bool\\")\\n            for child in node[\\"args\\"]:\\n                result |= self._condition(dataframe, child)\\n            return result.fillna(False)\\n        if op == \\"not\\":\\n            return (~self._condition(dataframe, node[\\"arg\\"])).fillna(False)\\n        if op == \\"fresh_true\\":\\n            current = self._condition(dataframe, node[\\"arg\\"]).fillna(False)\\n            return (current & ~current.shift(1, fill_value=False)).fillna(False)\\n        series = dataframe[node[\\"feature\\"]]\\n        if op == \\"is_finite\\":\\n            return pd.Series(np.isfinite(series), index=dataframe.index).fillna(False)\\n        value = float(node[\\"value\\"])\\n        return {\\n            \\"eq\\": series == value,\\n            \\"gt\\": series > value,\\n            \\"gte\\": series >= value,\\n            \\"lt\\": series < value,\\n            \\"lte\\": series <= value,\\n        }[op].fillna(False)\\n\\n    def populate_indicators(self, dataframe: DataFrame, metadata: dict) -> DataFrame:\\n        for feature in self.DSL_CONTRACT[\\"features\\"]:\\n            series = self._source_series(dataframe, feature[\\"source\\"])\\n            for transform in feature.get(\\"transforms\\", []):\\n                series = self._transform(dataframe, series, transform)\\n            dataframe[feature[\\"name\\"]] = series\\n        return dataframe\\n\\n    def populate_entry_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:\\n        dataframe[\\"enter_long\\"] = 0\\n        dataframe[\\"enter_short\\"] = 0\\n        signals = self.DSL_CONTRACT[\\"signals\\"]\\n        if signals.get(\\"enter_long\\") is not None:\\n            condition = self._condition(dataframe, signals[\\"enter_long\\"])\\n            dataframe.loc[condition & (dataframe[\\"volume\\"] > 0), [\\"enter_long\\", \\"enter_tag\\"]] = (1, \\"dsl_long\\")\\n        if signals.get(\\"enter_short\\") is not None:\\n            condition = self._condition(dataframe, signals[\\"enter_short\\"])\\n            dataframe.loc[condition & (dataframe[\\"volume\\"] > 0), [\\"enter_short\\", \\"enter_tag\\"]] = (1, \\"dsl_short\\")\\n        return dataframe\\n\\n    def populate_exit_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:\\n        dataframe[\\"exit_long\\"] = 0\\n        dataframe[\\"exit_short\\"] = 0\\n        signals = self.DSL_CONTRACT[\\"signals\\"]\\n        if signals.get(\\"exit_long\\") is not None:\\n            condition = self._condition(dataframe, signals[\\"exit_long\\"])\\n            dataframe.loc[condition & (dataframe[\\"volume\\"] > 0), [\\"exit_long\\", \\"exit_tag\\"]] = (1, \\"dsl_exit_long\\")\\n        if signals.get(\\"exit_short\\") is not None:\\n            condition = self._condition(dataframe, signals[\\"exit_short\\"])\\n            dataframe.loc[condition & (dataframe[\\"volume\\"] > 0), [\\"exit_short\\", \\"exit_tag\\"]] = (1, \\"dsl_exit_short\\")\\n        return dataframe\\n","strategy_file_name":"QFDevelopmentb898269feb1621e1cdeb381f.py","strategy_file_sha256":"a5e72eeb88321305d953f3c36078cb0e865b81f927567de3ec9057e065ffc156","stress_slippage_assumption":0.001,"task_family":"bnb_strategy_family_artifact_v1","timeframe":"1h","timeout_seconds":1800,"timerange":"20250601-20260712","trading_mode":"futures"}')

ORIGINAL_PARAMS_SHA256 = 'f02e7ee9303a0c9dc48eb385b5036658b036679bd5f0ccead21e331bd16f14d1'

CONTROL_EXTRAS = frozenset((CONTROL_KEY, 'D_finite_namespace', 'D_ft_child_export', 'runtime_profile',
 'deterministic_grant', 'deterministic_execution_inputs', 'research_d_io_binding_ref',
 'require_research_d_io_binding', 'native_execution_contract', 'source_revision', 'original_R4_task_ref'))
CONTROL_FIELDS = frozenset(('schema', 'adapter_id', 'original_task_ref', 'original_params_sha256',
 'native_execution_contract', 'native_profile_evidence_ref', 'derived_cashflow_contract_sha256', 'actor_transport_binding', 'runtime_control_forward'))

def need(ok, code):
 if not ok: raise ValueError('exact_R4:'+code)

def encoded(value):
 return json.dumps(value,sort_keys=True,separators=(',',':'),allow_nan=False).encode('utf-8')

def digest(value): return hashlib.sha256(encoded(value)).hexdigest()

def selected(params):
 return type(params) is dict and CONTROL_KEY in params

# Proven original research_program_controller.build_task metadata only.
# This metadata conveys no authority. The original Hub program/source/grant and
# active claim/IO checks remain responsible for admission and resource limits.
PROGRAM_METADATA = frozenset(('research_program_sha256', 'dedup_key',
                              'deterministic_resource_reservation'))
OBSERVATIONAL_METADATA = frozenset(('research_identity_v7','artifact_instance_id',
 'experiment_id','validation_window_id','evidence_instance_id'))
# Original v7 pure output over the whole-pinned frozen task; data, not a new
# identity algorithm, independent-evidence claim or authority.
ORIGINAL_IDENTITY_SOURCE_SHA256 = 'e1f310728e07b27556794e4122120622794295a0f927d70b8f96655e8c3902e8'
EXPECTED_IDENTITY_V7 = {'artifact_descriptor': {'config_sha256': 'UNDECLARED',
                         'engine_compatibility': '1.1.23.193',
                         'strategy_sha256_or_registry_id': 'a5e72eeb88321305d953f3c36078cb0e865b81f927567de3ec9057e065ffc156'},
 'artifact_instance_id': 'artifact_9dfe011df98e2ecb2696a75a',
 'asset': 'BTC/USDT:USDT',
 'baseline_lineage_compatibility_id': None,
 'edge_class': 'asset_specific_alpha',
 'edge_evidence_eligible': True,
 'evidence_descriptor': {'cost_model_version': 'actual-notional-fee-funding-slippage-v1',
                         'engine_version': '2026.9',
                         'execution_id': 'ft9-first-real-research-20261018-r1-trial-ft9-v1',
                         'experiment_id': 'experiment_ff38dcb59e9309e9e67fb590',
                         'validation_window_id': 'window_be191460b123a01c6dc6217d'},
 'evidence_instance_id': 'evidence_f34175ba942334687c628eea',
 'experiment_descriptor': {'artifact_instance_id': 'artifact_9dfe011df98e2ecb2696a75a',
                           'data_fingerprint': 'f07503f12b8c1a74aaf79eabc48071d5d5062053b880470f3c31e357da55dcee',
                           'experiment_type': 'PARAMETER',
                           'failure_context_fingerprint': None,
                           'mechanism_lineage_id': 'mechanism_2f8e60b691f350490784',
                           'parameter_payload': {'dsl_contract_sha256': '6e17114aa84b8d614c87c7492d7544d5aa437230877f1d13b7a43c4b7e4f9d49'},
                           'train_window': '20250601-20260712'},
 'experiment_id': 'experiment_ff38dcb59e9309e9e67fb590',
 'experiment_type': 'PARAMETER',
 'identity_version': 'research_identity_v7',
 'immutability_note': 'source/config changes update artifact identity, not economic mechanism lineage',
 'independent_mechanism_increment': False,
 'mechanism_descriptor': {'economic_hypothesis': 'On BTC/USDT:USDT 1h, a futures/mark dislocation ratio '
                                                 '(close/mark_close) becomes stretched relative to its own '
                                                 'trailing 90-bar mean, and a negative deviation (mark '
                                                 'richer than futures) reverts upward while a positive '
                                                 'deviation reverts downward. Testable form in DSL v3: r = '
                                                 '(close/mark_close) - rolling_mean(r, W, baseline_lag=1), '
                                                 "with W=90, exactly reproducing the parent's basis "
                                                 'deviation and sign convention using explicit divide and '
                                                 "subtract, without the parent's min_periods=36 relaxation "
                                                 'and without a z-scale division (std denominator avoided as '
                                                 'a deliberate simplification).',
                          'economic_mechanism': 'cross-feature_relative_value_reversion_via_explicit_arithmetic',
                          'edge_class': 'asset_specific_alpha',
                          'market_type': 'futures',
                          'mechanism_family': 'cross-feature_relative_value_reversion_via_explicit_arithmetic',
                          'parent_mechanism_lineage': 'ROOT',
                          'semantic_lineage_sha256': '2f8e60b691f35049078468349e442f280936595bebe14ca80acb011de87fbfad'},
 'mechanism_identity_source': 'validated_semantic_lineage_sha256',
 'mechanism_lineage_id': 'mechanism_2f8e60b691f350490784',
 'missing_fields': [],
 'status': 'COMPLETE',
 'validation_descriptor': {'candidate_stage': 'discovery',
                           'knowledge_cutoff': '20260711',
                           'reuse_count': 0,
                           'seal_id': 'UNSEALED',
                           'window': '20250601-20260712'},
 'validation_window_id': 'window_be191460b123a01c6dc6217d'}
ORIGINAL_TASK_ID = 'ft9-first-real-research-20261018-r1-trial-ft9-v1'

PRE_EMIT_METADATA = frozenset(('pre_emit_gate',))
ORIGINAL_PRE_EMIT_SOURCE_SHA256 = '76c54972f189588b8c36a427bef054ac485f26bd90e0c84499edf4f98b61eb05'
EXPECTED_PRE_EMIT = {'applicable': True,
 'baseline_lineage_id': '',
 'checks': {'artifact_contract_path': '/opt/quant-fabric/11_packages/research_programs/ft9-first-real-research-20261018-r1/registration-r4-complete-data/ft9-first-real-research-20261018-r1-trial-ft9-v1.contract.json',
            'artifact_contract_sha256': 'd9a3528b2c9ba76360b1be2779f83d01f91cfb54c9e7eb4d1b41f02f6ba0b314',
            'asset_in_v7_universe': True,
            'inline_artifact_sha256': 'a5e72eeb88321305d953f3c36078cb0e865b81f927567de3ec9057e065ffc156',
            'strategy_artifact_id': 'strategy_02f0e2797d4a60f7c2dc',
            'timeframe_present': True,
            'window_locatable': True},
 'errors': [],
 'gate_version': 'hypothesis_pre_emit_gate_v1',
 'status': 'PASS',
 'strategy_artifact_id': 'strategy_02f0e2797d4a60f7c2dc'}

# Source-only closed selection. Missing real BNB/ETH whole-source bindings are
# intentionally None, never synthesized by changing BTC symbols or data hashes.
CLOSED_PRESET_PAIRS = ('BNB/USDT:USDT', 'BTC/USDT:USDT', 'ETH/USDT:USDT')
BNB_PRESET_BINDING = None
ETH_PRESET_BINDING = None
BTC_PRESET_BINDING = {
 'schema':'r19_closed_three_preset_leaf_v1', 'pair':'BTC/USDT:USDT',
 'task_id':ORIGINAL_TASK_ID, 'task_ref':{'bytes': 34467,
 'path': '11_packages/research_programs/ft9-first-real-research-20261018-r1/registration-r4-complete-data/trial.task.json',
 'sha256': 'ab12118623f3678742431b0539f21864003368976e86993f9352b0afcf265b9a'},
 'params_sha256':ORIGINAL_PARAMS_SHA256, 'baseline':BASELINE,
 'strategy_bytes':10128, 'strategy_sha256':STRATEGY_SHA256,
 'identity_v7':EXPECTED_IDENTITY_V7, 'pre_emit':EXPECTED_PRE_EMIT,
 'namespace_authorization':{'Main_decision_sha256': '7ec2cbdc0bc632e4ed72d5c0188f91915498ea98a93ff51dcbb0b1e916f1f73d',
 'api_calls': 0,
 'compute_seconds': 1800,
 'legacy_numeric_reserved_bytes_min': 1342177280,
 'legacy_obligation_status': 'UNKNOWN_RETAINED',
 'namespace_id': '3a6932660617d22f56ea752aa4f6a614e9b2782eb506cc4877ec054349f301d4',
 'namespace_root': 'D:\\quant-fabric\\workers\\local-01\\temp\\r19-namespace-3a6932660617d22f56ea752aa4f6a614e9b2782eb506cc4877ec054349f301d4',
 'node_id': 'local-01',
 'owner_source_sha256': '1a78825e89f5f883c326635f3859a27163012b2a305628a56f164014a067e9e4',
 'persistent_limit_bytes': 268435456,
 'ram_peak_bytes': 1073741824,
 'research_output_limit_bytes': 134217728,
 'schema': 'r19_finite_namespace_task_authorization_v1',
 'task_id': 'ft9-first-real-research-20261018-r1-trial-ft9-v1',
 'temp_peak_limit_bytes': 536870912}, 'owner_ref':{'bytes': 8499,
 'path': '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/takeover-20261016/mandate-r19-20261020-r1/owner-direct-source-r1/OWNER_R19_VERBATIM_UTF8.txt',
 'sha256': '1a78825e89f5f883c326635f3859a27163012b2a305628a56f164014a067e9e4'}, 'Main_ref':{'bytes': 4465,
 'path': '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/takeover-20261016/mandate-r19-20261020-r1/first-finite-namespace-main-decision-r1/MAIN_FINITE_NAMESPACE_DECISION.json',
 'sha256': '7ec2cbdc0bc632e4ed72d5c0188f91915498ea98a93ff51dcbb0b1e916f1f73d'},
 'sealed_leaf_sha256':'b26a801e3aedce7bf2ea51f79f7371444149e7e90f547d0f293fc0d18aa7e5fa'}
CLOSED_PRESET_BINDINGS = {'BNB/USDT:USDT':BNB_PRESET_BINDING,
 'BTC/USDT:USDT':BTC_PRESET_BINDING, 'ETH/USDT:USDT':ETH_PRESET_BINDING}

def preset_by_pair(pair):
 need(type(pair) is str and pair in CLOSED_PRESET_PAIRS,'PRESET_PAIR')
 need(set(CLOSED_PRESET_BINDINGS)==set(CLOSED_PRESET_PAIRS),'PRESET_CLOSED_KEYS')
 leaf=CLOSED_PRESET_BINDINGS[pair]
 need(type(leaf) is dict,'PRESET_UNBOUND')
 fields={'schema','pair','task_id','task_ref','params_sha256','baseline',
  'strategy_bytes','strategy_sha256','identity_v7','pre_emit',
  'namespace_authorization','owner_ref','Main_ref','sealed_leaf_sha256'}
 need(set(leaf)==fields and leaf['schema']=='r19_closed_three_preset_leaf_v1' and
      leaf['pair']==pair and digest({k:v for k,v in leaf.items() if k!='sealed_leaf_sha256'})==leaf['sealed_leaf_sha256'],'PRESET_WHOLE_SOURCE')
 baseline=leaf['baseline'];ref=leaf['task_ref'];auth=leaf['namespace_authorization']
 need(type(baseline) is dict and len(baseline)==88 and
      set(baseline)==set(BASELINE) and digest(baseline)==leaf['params_sha256'],'PRESET_BASELINE88')
 _reference(ref);_reference(leaf['owner_ref']);_reference(leaf['Main_ref'])
 need(not ref['path'].startswith(('/','\\')) and ':' not in ref['path'] and
      ref['path'].startswith('11_packages/research_programs/') and
      ref['path'].endswith('/trial.task.json') and len(ref['path'].split('/'))>=5,'PRESET_FIXED_SOURCE_PATH')
 need(type(leaf['task_id']) is str and baseline['candidate_id']==leaf['task_id'] and
      baseline['pair']==pair and all(baseline[k]==[pair] for k in ('pairs','data_pairs')) and
      all(baseline[k]==pair for k in ('execution_asset','hot_asset')) and
      baseline['data_requirements']['execution_pairs']==[pair],'PRESET_ASSET_IDENTITY')
 need(baseline['timeframe']=='1h' and baseline['timerange']=='20250601-20260712' and
      baseline['required_components']==['ohlcv','mark','funding'] and
      all(baseline[k]==BASELINE[k] for k in ('cost_model','cashflow_evidence_contract',
       'fee','slippage_assumption','stress_slippage_assumption','leverage','stake_amount',
       'initial_balance','max_open_trades','research_only','live_forbidden','dry_run_forbidden')),
      'PRESET_FROZEN_WINDOW_COST_AND_SAFETY')
 data=baseline['research_input_artifact'];metadata=baseline['deterministic_validator_metadata']
 need(type(data) is dict and all(type(data.get(k)) is str and re.fullmatch('[0-9a-f]{64}',data[k])
      for k in ('bundle_sha256','manifest_sha256','research_identity_sha256')) and
      data.get('research_identity',{}).get('pairs')==[pair] and
      metadata.get('required_symbols')==[pair],'PRESET_REAL_DATA_METADATA_PINS')
 strategy=baseline['strategy_file_content'].encode('utf-8')
 need(type(leaf['strategy_bytes']) is int and len(strategy)==leaf['strategy_bytes'] and
      hashlib.sha256(strategy).hexdigest()==leaf['strategy_sha256']==baseline['strategy_file_sha256'],
      'PRESET_STRATEGY_WHOLE_SOURCE')
 need(type(auth) is dict and len(auth)==15 and auth.get('task_id')==leaf['task_id'] and
      auth.get('node_id')=='local-01' and auth.get('owner_source_sha256')==leaf['owner_ref']['sha256'] and
      auth.get('Main_decision_sha256')==leaf['Main_ref']['sha256'],'PRESET_BOUND_NAMESPACE_AUTHORITY')
 return leaf

def fixed_preset(params):
 if owned_v2.selected(params):
  value=owned_v2.preset(params)
  return dict(value,pair=value['baseline']['pairs'][0])
 need(type(params) is dict and type(params.get('pairs')) is list and len(params['pairs'])==1,'PRESET_SINGLE_PAIR')
 return preset_by_pair(params['pairs'][0])

def preset_for_authorization(value):
 need(type(value) is dict,'PRESET_AUTHORIZATION')
 matches=[pair for pair in CLOSED_PRESET_PAIRS if type(CLOSED_PRESET_BINDINGS[pair]) is dict and
          CLOSED_PRESET_BINDINGS[pair].get('task_id')==value.get('task_id')]
 need(len(matches)==1,'PRESET_AUTHORIZATION_UNBOUND')
 leaf=preset_by_pair(matches[0])
 need(encoded(value)==encoded(leaf['namespace_authorization']),'PRESET_AUTHORIZATION_WHOLE_SOURCE')
 return leaf

def preset_for_reference(ref):
 if any(type(v)is dict and encoded(v.get("task_ref"))==encoded(ref) for v in owned_v2.PRESETS.values()):return owned_v2.by_reference(ref)
 matches=[pair for pair in CLOSED_PRESET_PAIRS if type(CLOSED_PRESET_BINDINGS[pair]) is dict and
          CLOSED_PRESET_BINDINGS[pair].get('task_ref')==ref]
 need(len(matches)==1,'PRESET_TASK_REFERENCE')
 return preset_by_pair(matches[0])

def derive_preset_control(native_contract,native_profile_evidence_ref,original_task_path,actor_transport_binding,pair):
 leaf=preset_by_pair(pair)
 need(original_task_path==leaf['task_ref']['path'],'PRESET_TASK_REFERENCE')
 _reference(native_profile_evidence_ref);actor_transport(actor_transport_binding)
 return dict(schema='exact_original_R4_typed_execution_v2',adapter_id=ADAPTER_ID,
  original_task_ref=deepcopy(leaf['task_ref']),original_params_sha256=leaf['params_sha256'],
  native_execution_contract=deepcopy(native_contract),native_profile_evidence_ref=deepcopy(native_profile_evidence_ref),
  actor_transport_binding=deepcopy(actor_transport_binding),
  derived_cashflow_contract_sha256=digest(derive_cashflow_v2(native_contract)),
  runtime_control_forward=deepcopy(RUNTIME_CCXT_FORWARD))

def _pre_emit_metadata(params):
 preset=fixed_preset(params)
 if 'pre_emit_gate' not in params:return
 need(OBSERVATIONAL_METADATA<=set(params),'CONTROL')
 value=params['pre_emit_gate']
 need(type(value) is dict and set(value)==set(preset['pre_emit'])|{'checked_at','research_identity_v7'}, 'CONTROL')
 need(all(encoded(value[k])==encoded(v) for k,v in preset['pre_emit'].items()), 'CONTROL')
 checked=value['checked_at']
 need(type(checked) is str and 0<len(checked)<=64, 'CONTROL')
 try:
  instant=datetime.fromisoformat(checked.replace('Z','+00:00'))
 except (ValueError,TypeError):
  need(False,'CONTROL')
 need(instant.tzinfo is not None and instant.utcoffset().total_seconds()==0, 'CONTROL')
 # Clock metadata is not runtime freshness, a gate signature, or authority.
 identity=value['research_identity_v7']
 keys=('status','mechanism_lineage_id','artifact_instance_id','experiment_id',
       'validation_window_id','evidence_instance_id')
 need(type(identity) is dict and set(identity)==set(keys) and
      all(encoded(identity[k])==encoded(preset['identity_v7'][k]) for k in keys), 'CONTROL')

def _program_metadata(params):
 preset=fixed_preset(params)
 _pre_emit_metadata(params)
 observed=set(params)&OBSERVATIONAL_METADATA
 if observed:
  need(observed==OBSERVATIONAL_METADATA and type(params['research_identity_v7']) is dict and
       encoded(params['research_identity_v7'])==encoded(preset['identity_v7']) and
       all(type(params[k]) is str and params[k]==preset['identity_v7'][k]
           for k in OBSERVATIONAL_METADATA-{'research_identity_v7'}), 'CONTROL')
 present=set(params)&PROGRAM_METADATA
 if not present:return
 need({'research_program_sha256','dedup_key'}<=present,'CONTROL')
 need(type(params['research_program_sha256']) is str and
      re.fullmatch('[0-9a-f]{64}',params['research_program_sha256']) is not None and
      type(params['dedup_key']) is str and params['dedup_key']==preset['task_id'],
      'CONTROL')
 if 'deterministic_resource_reservation' not in present:return
 reservation=params['deterministic_resource_reservation'];grant=params.get('deterministic_grant')
 need(type(reservation) is dict and set(reservation)=={'output_bytes','worker_seconds','model_calls'} and
      type(reservation['output_bytes']) is int and 0<reservation['output_bytes']<=2**63-1 and
      type(reservation['worker_seconds']) is int and reservation['worker_seconds']==preset['baseline']['timeout_seconds'] and
      type(reservation['model_calls']) is int and reservation['model_calls']==0,
      'CONTROL')
 # The original controller emits a relative {path,sha256} grant reference.
 # Do not open it here, issue a grant, or infer that a reservation is authorized.
 need(type(grant) is dict and set(grant)=={'path','sha256'} and
      type(grant['path']) is str and 0<len(grant['path'])<=1024 and
      not grant['path'].startswith(('/','\\')) and ':' not in grant['path'] and
      all(part not in ('','.','..') for part in grant['path'].replace('\\','/').split('/')) and
      type(grant['sha256']) is str and re.fullmatch('[0-9a-f]{64}',grant['sha256']) is not None,
      'CONTROL')

def _base(params):
 if owned_v2.selected(params):return owned_v2.economic_data(params)
 preset=fixed_preset(params)
 need(digest(preset['baseline'])==preset['params_sha256'],'BASELINE')
 need(type(params) is dict and set(preset['baseline'])<=set(params) and
      set(params)-set(preset['baseline'])<=CONTROL_EXTRAS|PROGRAM_METADATA|OBSERVATIONAL_METADATA|PRE_EMIT_METADATA, 'BASELINE')
 need(all(encoded(params[k])==encoded(v) for k,v in preset['baseline'].items()), 'BASELINE')
 _program_metadata(params)
 return params

def _reference(ref):
 need(type(ref) is dict and set(ref)=={'path','bytes','sha256'} and
      type(ref['path']) is str and 0<len(ref['path'])<=1024 and
      '..' not in ref['path'].replace('\\','/').split('/') and
      type(ref['bytes']) is int and 0<ref['bytes']<=131072 and
      type(ref['sha256']) is str and re.fullmatch('[0-9a-f]{64}',ref['sha256']) is not None, 'EVIDENCE_REF')
 return ref

def derive_cashflow_v2(native_contract):
 # These are EXPECTED semantics. Original runtime/source checks must independently
 # observe them; this pure derivation neither observes nor authenticates a runtime.
 need(type(native_contract) is dict and native_contract==EXPECTED_NATIVE,'NATIVE_PROFILE')
 old=deepcopy(BASELINE['cashflow_evidence_contract']); need(old.pop('schema')=='cashflow_evidence_v1','COST')
 value=dict(old, schema='cashflow_evidence_v2', source_commit=native_contract['source_commit'],
   export_order_profile='native_bt_data_columns_minified',
   funding_basis='native_signed_trade_aggregate_positive_income_added_once')
 # Preserve every original contract field except the explicit version tag.
 need(all(value[k]==v for k,v in old.items()),'COST')
 return value

def derive_control(native_contract, native_profile_evidence_ref, original_task_path, actor_transport_binding):
 _reference(native_profile_evidence_ref);actor_transport(actor_transport_binding)
 need(type(original_task_path) is str and original_task_path.endswith('/trial.task.json'),'CONTROL')
 return dict(schema='exact_original_R4_typed_execution_v2', adapter_id=ADAPTER_ID,
   original_task_ref=dict(path=original_task_path, bytes=ORIGINAL_TASK_BYTES, sha256=ORIGINAL_TASK_SHA256),
   original_params_sha256=digest(BASELINE), native_execution_contract=deepcopy(native_contract),
   native_profile_evidence_ref=deepcopy(native_profile_evidence_ref), actor_transport_binding=deepcopy(actor_transport_binding),
   derived_cashflow_contract_sha256=digest(derive_cashflow_v2(native_contract)),
   runtime_control_forward=deepcopy(RUNTIME_CCXT_FORWARD))

def _finite_namespace_authorization(params):
 need(type(params) is dict and params.get('D_ft_child_export')==
      'typed-FT9-native-CLI-parent-capture-r19-v1','CONTROL')
 leaf=fixed_preset(params);value=params.get('D_finite_namespace')
 need(encoded(value)==encoded(leaf['namespace_authorization']),'CONTROL')
 preset_for_authorization(value)
 return value

def _validate_finite_namespace(params):
 _finite_namespace_authorization(params)
 # Remove only this explicitly versioned technical field. The original
 # BASELINE88 values, typed cost/strategy/data contracts and task metadata are
 # checked by the original bodies; the claimed task object is never mutated.
 view=dict(params);view.pop('D_finite_namespace')
 return _validate_namespace_payload(view)

def _validate_namespace_payload(params):
 preset=fixed_preset(params)
 _base(params); c=params.get(CONTROL_KEY)
 need(type(c) is dict and set(c)==CONTROL_FIELDS and c.get('schema')=='exact_original_R4_typed_execution_v2' and
      c.get('adapter_id')==ADAPTER_ID and c.get('original_params_sha256')==digest(preset['baseline']),'CONTROL')
 ref=c.get('original_task_ref');_reference(ref)
 need(ref['bytes']==preset['task_ref']['bytes'] and ref['sha256']==preset['task_ref']['sha256'] and ref['path']==preset['task_ref']['path'],'CONTROL')
 _reference(c.get('native_profile_evidence_ref'));actor_transport(c.get('actor_transport_binding'))
 need(c.get('runtime_control_forward')==RUNTIME_CCXT_FORWARD,'NATIVE_PROFILE')
 v2=derive_cashflow_v2(c.get('native_execution_contract'))
 need(c.get('derived_cashflow_contract_sha256')==digest(v2),'COST')
 need('native_execution_contract' not in params or params['native_execution_contract']==c['native_execution_contract'],'NATIVE_PROFILE')
 need(params.get('D_ft_child_export')=='typed-FT9-native-CLI-parent-capture-r19-v1' and
      params.get('runtime_profile')=='freqtrade-2026.9-staged-v1','CONTROL')
 return c


def validate(params):
 if owned_v2.selected(params):
  return owned_v2.r4_control(params,CONTROL_FIELDS,ADAPTER_ID,EXPECTED_NATIVE,
      RUNTIME_CCXT_FORWARD,derive_cashflow_v2,_reference)
 preset=fixed_preset(params)
 if type(params) is dict and 'D_finite_namespace' in params:
  return _validate_finite_namespace(params)
 _base(params); c=params.get(CONTROL_KEY)
 need(type(c) is dict and set(c)==CONTROL_FIELDS and c.get('schema')=='exact_original_R4_typed_execution_v2' and
      c.get('adapter_id')==ADAPTER_ID and c.get('original_params_sha256')==digest(preset['baseline']),'CONTROL')
 ref=c.get('original_task_ref');_reference(ref)
 need(ref['bytes']==preset['task_ref']['bytes'] and ref['sha256']==preset['task_ref']['sha256'] and ref['path']==preset['task_ref']['path'],'CONTROL')
 _reference(c.get('native_profile_evidence_ref'));actor_transport(c.get('actor_transport_binding'))
 need(c.get('runtime_control_forward')==RUNTIME_CCXT_FORWARD,'NATIVE_PROFILE')
 v2=derive_cashflow_v2(c.get('native_execution_contract'))
 need(c.get('derived_cashflow_contract_sha256')==digest(v2),'COST')
 need('native_execution_contract' not in params or params['native_execution_contract']==c['native_execution_contract'],'NATIVE_PROFILE')
 need(params.get('D_ft_child_export') in ('typed-FT9-finite-backtesting-memory-r5','typed-FT9-native-CLI-parent-capture-r19-v1') and
      params.get('runtime_profile')=='freqtrade-2026.9-staged-v1','CONTROL')
 return c

def strategy_source(params):
 if owned_v2.selected(params):
  validate(params)
  return owned_v2.strategy_source(params)
 preset=fixed_preset(params)
 validate(params);raw=params['strategy_file_content'].encode('utf-8')
 need(len(raw)==preset['strategy_bytes'] and hashlib.sha256(raw).hexdigest()==preset['strategy_sha256'],'STRATEGY')
 tree=ast.parse(raw)  # DATA ONLY. Never compile/exec/import this strategy.
 imports=[ast.dump(n,include_attributes=False) for n in tree.body if type(n) in (ast.Import,ast.ImportFrom)]
 sealed=ast.parse(preset['baseline']['strategy_file_content'])
 need(imports==[ast.dump(n,include_attributes=False) for n in sealed.body if type(n) in (ast.Import,ast.ImportFrom)],'STRATEGY')
 klass=next(n for n in tree.body if type(n) is ast.ClassDef)
 assign=next(n for n in klass.body if type(n) is ast.Assign and any(type(t) is ast.Name and t.id=='DSL_CONTRACT' for t in n.targets))
 need(type(assign.value) is ast.Call and type(assign.value.func) is ast.Attribute and
      type(assign.value.func.value) is ast.Name and assign.value.func.value.id=='json' and assign.value.func.attr=='loads' and
      len(assign.value.args)==1 and type(assign.value.args[0]) is ast.Constant and type(assign.value.args[0].value) is str,'DSL')
 dsl=json.loads(assign.value.args[0].value)
 need(digest(dsl)==preset['baseline']['parameter_set']['dsl_contract_sha256'] and
      dsl['runtime_inputs']['sidecar_fields']==[] and params['feature_sidecars']==[],'DSL')
 need(all(f['source']['kind'] in ('informative','candle','feature') for f in dsl['features']),'DSL')
 methods=[n for n in klass.body if type(n) is ast.FunctionDef and n.decorator_list]
 need(len(methods)==1 and methods[0].name=='populate_informative_0' and
      ast.dump(methods[0],include_attributes=False)==ast.dump(next(n for n in next(n for n in sealed.body if type(n) is ast.ClassDef).body if type(n) is ast.FunctionDef and n.name=='populate_informative_0'),include_attributes=False),'STRATEGY')
 return raw

def duration_seconds(params):
 validate(params)
 a,b=[datetime.strptime(v,'%Y%m%d') for v in params['timerange'].split('-')]
 seconds=(b-a).total_seconds();need(seconds==406*86400,'DURATION')
 return seconds

def execution_view(params):
 if owned_v2.selected(params):
  c=validate(params);out=deepcopy(params)
  out['native_execution_contract']=deepcopy(c['native_execution_contract'])
  out['cashflow_evidence_contract']=owned_v2.applicable_cashflow_v2(
      owned_v2.preset(params)['baseline'],c['native_execution_contract'],derive_cashflow_v2)
  return out
 # Never mutate original task/claim/spec/capsule params. This copy goes only to
 # existing v3/v2 contract and arithmetic validators, not IO/STARTED/settlement.
 if not selected(params):return params
 c=validate(params);out=deepcopy(params)
 out['native_execution_contract']=deepcopy(c['native_execution_contract'])
 out['cashflow_evidence_contract']=derive_cashflow_v2(c['native_execution_contract'])
 return out

def envelope_task(task):
 if not selected(task.get('params')):return task
 out=deepcopy(task);out['params']=execution_view(task['params']);return out

def cost_projection_record(params):
 preset=fixed_preset(params)
 c=validate(params)
 return dict(schema='exact_R4_explicit_cost_projection_v2',adapter_id=ADAPTER_ID,
   original_task_ref=deepcopy(c['original_task_ref']), original_params_sha256=digest(preset['baseline']),
   original_cashflow_contract_sha256=digest(preset['baseline']['cashflow_evidence_contract']),
   original_cost_model_sha256=digest(preset['baseline']['cost_model']),
   derived_cashflow_contract_sha256=c['derived_cashflow_contract_sha256'],
   preserved_fields=sorted(set(preset['baseline']['cashflow_evidence_contract'])-{'schema'}),
   added_format_fields=['source_commit','export_order_profile','funding_basis'],
   actor_transport_binding=deepcopy(c['actor_transport_binding']),
   runtime_control_forward=deepcopy(c['runtime_control_forward']),
   original_params_mutated=False, native_profile_observed=False, authority_or_resource_granted=False)

def add_public_pricing_defaults(config, params):
 if not selected(params):return config
 validate(params);out=deepcopy(config)
 # Fixed ordinary public constructor defaults, not task supplied config/argv.
 need('entry_pricing' not in out and 'exit_pricing' not in out,'CONTROL')
 out['entry_pricing']={'price_side':'other','use_order_book':False,'price_last_balance':0.0}
 out['exit_pricing']={'price_side':'other','use_order_book':False}
 return out


def validate_projection_record(record):
 need(type(record) is dict and type(record.get('original_task_ref')) is dict,'CONTROL')
 ref=record['original_task_ref'];_reference(ref);actor_transport(record.get('actor_transport_binding'))
 preset=preset_for_reference(ref)
 need(ref['bytes']==preset['task_ref']['bytes'] and ref['sha256']==preset['task_ref']['sha256'] and ref['path']==preset['task_ref']['path'],'CONTROL')
 expected=dict(schema='exact_R4_explicit_cost_projection_v2',adapter_id=ADAPTER_ID,
   original_task_ref=deepcopy(ref),original_params_sha256=digest(preset['baseline']),
   original_cashflow_contract_sha256=digest(preset['baseline']['cashflow_evidence_contract']),
   original_cost_model_sha256=digest(preset['baseline']['cost_model']),
   derived_cashflow_contract_sha256=digest(owned_v2.applicable_cashflow_v2(
       preset['baseline'],EXPECTED_NATIVE,derive_cashflow_v2)) if
       (record.get('actor_transport_binding')or{}).get('schema')=='qf_actor_transport_binding_v2_owned_leaf'
       else digest(derive_cashflow_v2(EXPECTED_NATIVE)),
   preserved_fields=sorted(set(preset['baseline']['cashflow_evidence_contract'])-{'schema'}),
   added_format_fields=['source_commit','export_order_profile','funding_basis'],
   actor_transport_binding=deepcopy(record['actor_transport_binding']),
    runtime_control_forward=None if ref in [v.get('task_ref') for v in owned_v2.PRESETS.values() if type(v)is dict] else deepcopy(RUNTIME_CCXT_FORWARD),
   original_params_mutated=False,native_profile_observed=False,authority_or_resource_granted=False)
 need(record==expected,'CONTROL')
 return True


def actor_transport(value):
 if type(value)is dict and value.get("schema")=="qf_actor_transport_binding_v2_owned_leaf":return owned_v2.actor_transport(value)
 need(type(value) is dict and set(value)=={'schema','worker_version','source_hash','package_hash','manifest_identity_hash'} and
      value.get('schema')=='qf_actor_transport_binding_v1' and value.get('worker_version')=='1.1.23.211' and
      all(type(value.get(k)) is str and re.fullmatch('[0-9a-f]{64}',value[k]) is not None for k in ('source_hash','package_hash','manifest_identity_hash')),'CONTROL')
 return value

def validate_actor_runtime(worker,params):
 if not selected(params):return True
 import sys
 c=validate(params);expected=actor_transport(c['actor_transport_binding'])
 module=sys.modules.get(type(worker).__module__);cache=vars(worker).get('_package_identity_cache')
 need(module is not None and vars(module).get('VERSION')==expected['worker_version'] and
      worker._runtime_source_hash==expected['source_hash'],'CONTROL')
 # Original startup verified this cache using the complete installed manifest.
 # No new network call, config write, credential read or authority is introduced.
 need(type(cache) is dict and cache.get('identity_proven') is True and
      cache.get('runtime_source_hash')==cache.get('disk_source_hash')==expected['source_hash'] and
      cache.get('package_hash')==expected['package_hash'] and
      cache.get('manifest_identity_hash')==expected['manifest_identity_hash'],'CONTROL')
 return True


def ccxt_runtime_forward(params):
 if not selected(params):return None
 return deepcopy(validate(params)['runtime_control_forward'])
