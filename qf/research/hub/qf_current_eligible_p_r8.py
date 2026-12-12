"""Finite current dispatch/lease P, separate from retained historical storage.

New standalone source route, not installed on current API. The actual original
API claim/renew bodies and snapshot reader must qualify. Unknown rows/leases,
foreign current actors, changed complete snapshot or source fail closed. This
source does not write canonical state, issue/renew a claim, refund storage, or
turn an inactive historical row into a terminal/released record.
"""
import ast,copy,hashlib,importlib,json,os,re,sqlite3,stat,sys,time,types
from datetime import datetime,timezone
from pathlib import Path
from qf_typed_engine_r1.source import need,read_source,checked_function
from qf_typed_migration_r2 import loaded
import qf_current_eligible_common_r8 as common
import qf_current_dispatch_selector_r8_r2 as selector
import qf_current_reader_binding_r8_r2 as reader_binding

API_SHA='f06595d25f3e1120297629bbae5d63cc1a992bfea1f3627f14aaeb8e210f2456'
# The actual loaded RUN reader/index binding has been requested internally.
# No stale 16MiB reader or unreviewed current source is selected by default.
READER_SHA=reader_binding.PINS[reader_binding.NAME+'.py']
API_SOURCE_PATH='/opt/quant-fabric/06_services/cloud-hub-api/main.py'
READER_INCLUDE_LEGACY='SOURCE_BOUND_CURRENT_API_BOOL'
SCHEMA='canonical_current_dispatch_inventory_r8_r2'
PATH='/api/task/D-current-dispatch-inventory-r8-r2'
NONRUNNING=frozenset(('stale_claim','stale_current_task','need_worker_upgrade','stale',
    'completed','success','failed','partial','rejected','cancelled','expired','superseded','archived','accepted'))
EXCEPTIONS=frozenset(('ValueError','SourceRefusal','OSError','KeyError','TypeError','AttributeError','ImportError','OverflowError','RecursionError','Error','DatabaseError','OperationalError','IntegrityError'))
TERMINAL=frozenset(('completed','success','failed','partial','rejected','cancelled','expired','superseded','archived'))
COVERAGE='complete_current_node_dispatch_and_live_lease_plus_retained_history'


PREDICATES=frozenset(('typed_engine_r1:FT8_private_Job_changed', 'typed_engine_r1:FT8_private_cached_parent_dependency_changed', 'typed_engine_r1:FT8_private_class_base_changed', 'typed_engine_r1:FT8_private_class_base_unlisted', 'typed_engine_r1:FT8_private_class_members_changed', 'typed_engine_r1:FT8_private_complete_graph_changed', 'typed_engine_r1:FT8_private_effect_accounting_wrapper_changed', 'typed_engine_r1:FT8_private_export_allocation_bound_required', 'typed_engine_r1:FT8_private_fixed_helper_only', 'typed_engine_r1:FT8_private_function_changed', 'typed_engine_r1:FT8_private_import_cycle', 'typed_engine_r1:FT8_private_namespace_changed', 'typed_engine_r1:FT8_private_original_export_body_binding_changed', 'typed_engine_r1:FT8_private_property_changed', 'typed_engine_r1:FT8_private_same_claim', 'typed_engine_r1:FT8_private_selected_original_task', 'typed_engine_r1:FT8_private_source_member_missing', 'typed_engine_r1:FT8_private_source_owned_parent_window_required', 'typed_engine_r1:Windows_pipe_required', 'typed_engine_r1:actual_admitted_IO_required', 'typed_engine_r1:actual_child_metadata_environment_CHANGED', 'typed_engine_r1:actual_claimed_task_required', 'typed_engine_r1:actual_current_live_typed_IO', 'typed_engine_r1:actual_existing_CP_head_required', 'typed_engine_r1:actual_idle_live_IO_required', 'typed_engine_r1:actual_live_IO_base', 'typed_engine_r1:actual_live_owner_base', 'typed_engine_r1:actual_live_owner_module_changed', 'typed_engine_r1:actual_original_Windows_Job_required', 'typed_engine_r1:actual_original_owner_required', 'typed_engine_r1:actual_owned_tree_exit_or_close_UNKNOWN', 'typed_engine_r1:actual_retired_root_binding_UNKNOWN', 'typed_engine_r1:actual_source_owned_parent_effects_required', 'typed_engine_r1:bounded_Windows_child_required', 'typed_engine_r1:bounded_poll_iterations_exhausted', 'typed_engine_r1:canonical_CLI_bound', 'typed_engine_r1:canonical_CLI_numeric_value', 'typed_engine_r1:canonical_CLI_option', 'typed_engine_r1:canonical_CLI_pair_bound', 'typed_engine_r1:canonical_CLI_pairs', 'typed_engine_r1:canonical_CLI_value', 'typed_engine_r1:canonical_CLI_value_option', 'typed_engine_r1:canonical_actual986_v1_required', 'typed_engine_r1:canonical_original_dependency_changed', 'typed_engine_r1:canonical_v4_command_identity', 'typed_engine_r1:canonical_v4_complete_accepted_projection_required', 'typed_engine_r1:canonical_v4_legacy_component_not_command', 'typed_engine_r1:canonical_v4_no_release_or_authority', 'typed_engine_r1:canonical_v4_original_eleven_scope', 'typed_engine_r1:canonical_v4_quarantine_evidence_type', 'typed_engine_r1:canonical_v4_reply_rows_bytes_bound', 'typed_engine_r1:canonical_v4_retained_history_missing', 'typed_engine_r1:canonical_v4_row_identity_or_release', 'typed_engine_r1:canonical_v4_same_node_source_generation_fresh', 'typed_engine_r1:child_clock_or_deadline_CHANGED', 'typed_engine_r1:claimed_strategy_source_changed', 'typed_engine_r1:complete_original_eleven_roots', 'typed_engine_r1:completed_Job_original_task_binding', 'typed_engine_r1:completion_custody_changed', 'typed_engine_r1:compute_Host_identity_changed', 'typed_engine_r1:compute_Host_property_changed', 'typed_engine_r1:compute_Job_birth_or_image_changed', 'typed_engine_r1:compute_Job_changed', 'typed_engine_r1:compute_Job_member_not_in_census', 'typed_engine_r1:compute_actor_birth_changed', 'typed_engine_r1:compute_actor_identity_changed', 'typed_engine_r1:compute_census_bound_or_worker_absent', 'typed_engine_r1:compute_census_changed', 'typed_engine_r1:compute_current_Host_required', 'typed_engine_r1:compute_duplicate_Job_member', 'typed_engine_r1:compute_interval_bound', 'typed_engine_r1:compute_native_Job_members_UNKNOWN', 'typed_engine_r1:compute_owned_registry_UNKNOWN', 'typed_engine_r1:compute_terminal_interval_bound', 'typed_engine_r1:continuation_claim_required', 'typed_engine_r1:cost_fresh_guard_budget_changed', 'typed_engine_r1:cost_original_request_changed', 'typed_engine_r1:cost_preparation_provenance', 'typed_engine_r1:cost_preparation_task', 'typed_engine_r1:cost_task_runtime_binding', 'typed_engine_r1:current_live_cost_phase', 'typed_engine_r1:day_USN_name_or_timestamp', 'typed_engine_r1:day_USN_no_progress', 'typed_engine_r1:day_USN_order_or_clock_UNKNOWN', 'typed_engine_r1:day_USN_output_bound', 'typed_engine_r1:day_USN_page_event_bound', 'typed_engine_r1:day_USN_retention_or_volume_changed', 'typed_engine_r1:day_USN_truncated', 'typed_engine_r1:day_USN_version_or_length', 'typed_engine_r1:day_actual_native_source_changed', 'typed_engine_r1:day_actual_physical_lower_UNKNOWN', 'typed_engine_r1:day_charge_UNKNOWN_or_changed', 'typed_engine_r1:day_complete_all11_required', 'typed_engine_r1:day_directory_stream_upper_UNKNOWN', 'typed_engine_r1:day_journal_event_bound', 'typed_engine_r1:day_journal_page_bound', 'typed_engine_r1:day_journal_read_byte_bound', 'typed_engine_r1:day_journal_read_time_bound', 'typed_engine_r1:day_journal_retention_does_not_cover06', 'typed_engine_r1:day_native_base_changed', 'typed_engine_r1:day_native_loaded_module_changed', 'typed_engine_r1:day_native_page_allocation_UNKNOWN', 'typed_engine_r1:day_native_record_allocation_UNKNOWN', 'typed_engine_r1:day_native_source_changed_during_read', 'typed_engine_r1:day_or_lease_changed', 'typed_engine_r1:day_replay_parent_RAM25_margin', 'typed_engine_r1:day_retained_journal_coverage_UNKNOWN', 'typed_engine_r1:day_stock_changed_during_replay', 'typed_engine_r1:day_terminal_capture_bound', 'typed_engine_r1:eligible_API_factory_original_source_binding_changed', 'typed_engine_r1:eligible_API_factory_route_changed', 'typed_engine_r1:eligible_API_factory_wrong_original_module', 'typed_engine_r1:eligible_API_source_bound_or_alias', 'typed_engine_r1:eligible_API_source_changed', 'typed_engine_r1:eligible_API_source_physical_required', 'typed_engine_r1:eligible_API_source_reparse', 'typed_engine_r1:eligible_actual_RUN_reader_source_not_fixed', 'typed_engine_r1:eligible_complete_state_or_node_unknown', 'typed_engine_r1:eligible_cut_complete_original_read_required', 'typed_engine_r1:eligible_cut_finite_domain_required', 'typed_engine_r1:eligible_cut_missing_retained_storage_ID', 'typed_engine_r1:eligible_cut_original_Hub_reservation_UNKNOWN', 'typed_engine_r1:eligible_cut_payload_bound_no_truncation', 'typed_engine_r1:eligible_cut_row_identity_or_retention_changed', 'typed_engine_r1:eligible_cut_schema_required', 'typed_engine_r1:eligible_issuer_D20GiB_two_peak_margin', 'typed_engine_r1:eligible_issuer_RAM25_margin', 'typed_engine_r1:eligible_issuer_Worker_and_issuer_slot_set_differ', 'typed_engine_r1:eligible_issuer_actual_source_binding_not_fixed', 'typed_engine_r1:eligible_issuer_all_retained_numeric_fields_required', 'typed_engine_r1:eligible_issuer_canonical_projection_not_converged', 'typed_engine_r1:eligible_issuer_canonical_row_identity', 'typed_engine_r1:eligible_issuer_complete_current_double_read_changed', 'typed_engine_r1:eligible_issuer_complete_read_time_or_clock_bound', 'typed_engine_r1:eligible_issuer_conservative_single_current_compute_slot', 'typed_engine_r1:eligible_issuer_current_canonical_cut_changed_or_incomplete', 'typed_engine_r1:eligible_issuer_current_dispatch_demand_UNKNOWN', 'typed_engine_r1:eligible_issuer_current_lease_domain_changed', 'typed_engine_r1:eligible_issuer_current_task_cannot_exempt_new_reservation', 'typed_engine_r1:eligible_issuer_day_net_retained_and_new_cap', 'typed_engine_r1:eligible_issuer_dispatch_source_changed_during_read', 'typed_engine_r1:eligible_issuer_exact_current_reader_required', 'typed_engine_r1:eligible_issuer_fixed_dispatch_source_cut_required', 'typed_engine_r1:eligible_issuer_fresh_original_authenticated_node_required', 'typed_engine_r1:eligible_issuer_original_canonical_and_snapshot_bounds', 'typed_engine_r1:eligible_issuer_original_fresh_resource_not_unique', 'typed_engine_r1:eligible_issuer_original_loaded_consumer_required', 'typed_engine_r1:eligible_issuer_original_node_missing_or_changed', 'typed_engine_r1:eligible_issuer_original_numeric_limits_required', 'typed_engine_r1:eligible_issuer_original_resource_call_contract_changed', 'typed_engine_r1:eligible_issuer_retained_Hub_numeric_commitment_missing', 'typed_engine_r1:eligible_issuer_retained_reply_claim_identity', 'typed_engine_r1:eligible_issuer_retirement_control_not_a_status_rewrite', 'typed_engine_r1:eligible_issuer_same_generation_source_day_fresh_required', 'typed_engine_r1:eligible_issuer_unrelated_original_functions_changed', 'typed_engine_r1:eligible_issuer_v4_complete_fields_required', 'typed_engine_r1:eligible_node_bound_original_auth_required', 'typed_engine_r1:eligible_original_API_route_already_present', 'typed_engine_r1:eligible_original_auth_defaults_changed', 'typed_engine_r1:eligible_original_auth_dependency_changed', 'typed_engine_r1:eligible_original_auth_dependency_expression_changed', 'typed_engine_r1:eligible_original_auth_function_changed', 'typed_engine_r1:eligible_original_auth_security_dependency_changed', 'typed_engine_r1:eligible_original_complete_snapshot_changed', 'typed_engine_r1:eligible_original_dispatch_source_changed', 'typed_engine_r1:eligible_original_dispatch_source_contract_required', 'typed_engine_r1:eligible_original_expired_lease_gate_missing', 'typed_engine_r1:eligible_original_node_route_auth_dependency_changed', 'typed_engine_r1:eligible_original_status_gate_not_unique', 'typed_engine_r1:eligible_reader_builtin_dispatch_changed', 'typed_engine_r1:eligible_reader_cached_child_source_changed', 'typed_engine_r1:eligible_reader_clock_or_child_dispatch_changed', 'typed_engine_r1:eligible_reader_complete_EOF_and_original_dispatch_required', 'typed_engine_r1:eligible_reader_complete_command_hashes_required', 'typed_engine_r1:eligible_reader_encoder_configuration_changed', 'typed_engine_r1:eligible_reader_encoder_method_shadowed', 'typed_engine_r1:eligible_reader_exact_private_path_required', 'typed_engine_r1:eligible_reader_exception_class_changed', 'typed_engine_r1:eligible_reader_exception_members_changed', 'typed_engine_r1:eligible_reader_helper_global_binding_changed', 'typed_engine_r1:eligible_reader_original_limits_changed', 'typed_engine_r1:eligible_reader_query_sandbox_selection_changed', 'typed_engine_r1:eligible_reply_bound_no_truncation', 'typed_engine_r1:eligible_retained_id_bound', 'typed_engine_r1:eligible_row_bound_no_truncation', 'typed_engine_r1:eligible_same_node_generation_source_fresh_required', 'typed_engine_r1:eligible_selector_JSON_hash_dependency_changed', 'typed_engine_r1:eligible_selector_accepted_record_missing_dispatcher', 'typed_engine_r1:eligible_selector_actual_API_loaded_module_not_unique', 'typed_engine_r1:eligible_selector_actual_last_record_view_required', 'typed_engine_r1:eligible_selector_alias_or_reparse', 'typed_engine_r1:eligible_selector_builtins_changed', 'typed_engine_r1:eligible_selector_cached_quarantine_not_same_source', 'typed_engine_r1:eligible_selector_compact_current_state_bound', 'typed_engine_r1:eligible_selector_complete_state_bound', 'typed_engine_r1:eligible_selector_current_record_missing_accepted_reader', 'typed_engine_r1:eligible_selector_exact_complete_reader_component_required', 'typed_engine_r1:eligible_selector_file_bound_or_alias', 'typed_engine_r1:eligible_selector_global_binding_changed', 'typed_engine_r1:eligible_selector_history_record_identity', 'typed_engine_r1:eligible_selector_last_record_identity', 'typed_engine_r1:eligible_selector_ledger_or_sidecar_changed', 'typed_engine_r1:eligible_selector_loaded_API_same_root_required', 'typed_engine_r1:eligible_selector_original_helper_source_changed', 'typed_engine_r1:eligible_selector_original_namespace_type', 'typed_engine_r1:eligible_selector_original_row_identity_required', 'typed_engine_r1:eligible_selector_physical_path_required', 'typed_engine_r1:eligible_selector_present_dispatch_field_changed', 'typed_engine_r1:eligible_selector_present_params_changed', 'typed_engine_r1:eligible_selector_retirement_has_status', 'typed_engine_r1:eligible_selector_row_missing_last_record', 'typed_engine_r1:eligible_selector_same_complete_row_domain_required', 'typed_engine_r1:eligible_selector_sidecar_changed', 'typed_engine_r1:eligible_selector_sidecar_unknown', 'typed_engine_r1:eligible_selector_terminal_last_record_changed', 'typed_engine_r1:eligible_selector_unknown_last_status', 'typed_engine_r1:eligible_snapshot_row_identity_unknown', 'typed_engine_r1:eligible_status_unknown_not_terminal', 'typed_engine_r1:eligible_storage_metadata_bound', 'typed_engine_r1:eligible_timestamp_unknown', 'typed_engine_r1:eligible_timestamp_zone_unknown', 'typed_engine_r1:eligible_whole_read_clock_or_interval_bound', 'typed_engine_r1:eligible_worker_Job_not_in_current_cut', 'typed_engine_r1:eligible_worker_actual_current_actor_Job_join_required', 'typed_engine_r1:eligible_worker_dispatch_status_proof_changed', 'typed_engine_r1:eligible_worker_exact_common_cut_required', 'typed_engine_r1:eligible_worker_historical_task_still_has_current_Job', 'typed_engine_r1:eligible_worker_identity_or_release_changed', 'typed_engine_r1:eligible_worker_no_history_release_or_authority', 'typed_engine_r1:eligible_worker_original_complete_same_node_source_snapshot_required', 'typed_engine_r1:eligible_worker_retained_storage_history_missing', 'typed_engine_r1:eligible_worker_row_bound_no_truncation', 'typed_engine_r1:eligible_worker_same_all11_CP_scope_required', 'typed_engine_r1:environment_spec_bound', 'typed_engine_r1:exclusive_original_audit_target', 'typed_engine_r1:exclusive_terminal_outputs', 'typed_engine_r1:executable_open_changed', 'typed_engine_r1:executable_path_changed', 'typed_engine_r1:executable_read_changed_or_bound', 'typed_engine_r1:executable_reparse_path', 'typed_engine_r1:executable_source_bound', 'typed_engine_r1:explicit_ft2026_8_restricted_selector', 'typed_engine_r1:explicit_original_task_selector', 'typed_engine_r1:export_operation_already_occupied', 'typed_engine_r1:finite_actual_acquisition_required', 'typed_engine_r1:finite_day_reservation_cap', 'typed_engine_r1:finite_duplicate_input_no_reexecution', 'typed_engine_r1:finite_old_task_no_reexecution', 'typed_engine_r1:finite_original_request_identity', 'typed_engine_r1:finite_parent_CP_instance_changed', 'typed_engine_r1:finite_parent_CP_snapshot_changed', 'typed_engine_r1:finite_parent_actual_C_window_method_required', 'typed_engine_r1:finite_parent_actual_allocation_unit_required', 'typed_engine_r1:finite_parent_actual_daily_overshoot_reconciliation_required', 'typed_engine_r1:finite_parent_actual_interval_allocation_UNKNOWN', 'typed_engine_r1:finite_parent_actual_interval_overshoot_reconciliation_required', 'typed_engine_r1:finite_parent_actual_reserved_growth_required', 'typed_engine_r1:finite_parent_actual_resource_acquisition_required', 'typed_engine_r1:finite_parent_additional_day_charges_exceed_budget', 'typed_engine_r1:finite_parent_control_source_not_frozen', 'typed_engine_r1:finite_parent_current_day_charge_UNKNOWN_or_decreased', 'typed_engine_r1:finite_parent_directory_depth_bound', 'typed_engine_r1:finite_parent_metadata_call_bound', 'typed_engine_r1:finite_parent_nonreentrant_execution', 'typed_engine_r1:finite_parent_old_task_no_reexecution', 'typed_engine_r1:finite_parent_original128MiB_growth_ceiling', 'typed_engine_r1:finite_parent_original_CP_dependency_method_required', 'typed_engine_r1:finite_parent_original_CP_fault_callback_required', 'typed_engine_r1:finite_parent_original_CP_owned_required', 'typed_engine_r1:finite_parent_original_CP_writer_required', 'typed_engine_r1:finite_parent_original_request_coverage_required', 'typed_engine_r1:finite_parent_prior_reservations_changed', 'typed_engine_r1:finite_parent_request_does_not_cover_metadata_and_plan', 'typed_engine_r1:finite_parent_reserve_CP_CAS_changed', 'typed_engine_r1:finite_parent_terminal_physical_clock_changed', 'typed_engine_r1:finite_parent_terminal_scope_day_or_volume_changed', 'typed_engine_r1:finite_parent_window_business_day_changed', 'typed_engine_r1:finite_parent_window_clock_bound', 'typed_engine_r1:finite_parent_window_original_task_changed', 'typed_engine_r1:finite_peak_recovery_headroom', 'typed_engine_r1:finite_single_compute_slot_occupied', 'typed_engine_r1:finite_source_numeric_positive_reservation', 'typed_engine_r1:finite_storage_actual_custody_changed', 'typed_engine_r1:finite_storage_actual_lease_decreased', 'typed_engine_r1:finite_storage_authorization_binding_changed', 'typed_engine_r1:finite_storage_authorization_clock_or_lease_changed', 'typed_engine_r1:finite_storage_existing_grant_required', 'typed_engine_r1:finite_storage_first_failure_no_retry', 'typed_engine_r1:finite_storage_original_API_identity_changed', 'typed_engine_r1:finite_storage_original_API_readback_denied', 'typed_engine_r1:finite_storage_original_active_record_required', 'typed_engine_r1:finite_storage_original_body_changed', 'typed_engine_r1:finite_storage_original_received_renewal_required', 'typed_engine_r1:finite_storage_original_renewal_consumer_required', 'typed_engine_r1:finite_storage_original_single_slot_and_RAM_required', 'typed_engine_r1:finite_storage_original_task_claim_required', 'typed_engine_r1:finite_storage_renewal_readback_changed', 'typed_engine_r1:finite_storage_renewal_resource_caps_changed', 'typed_engine_r1:finite_storage_signed_reservation_too_small', 'typed_engine_r1:finite_storage_terminal_readback_or_lease_changed', 'typed_engine_r1:fixed_pipe_inventory', 'typed_engine_r1:ft8_actual_live_IO_required', 'typed_engine_r1:ft8_actual_parent_allocation_receipt', 'typed_engine_r1:ft8_exact_cached_layout_required', 'typed_engine_r1:ft8_existing_active_original_task_required', 'typed_engine_r1:ft8_existing_actual_STARTED_required', 'typed_engine_r1:ft8_only_entry', 'typed_engine_r1:ft8_original_D_admission_required', 'typed_engine_r1:ft8_source_selected_child', 'typed_engine_r1:lease_regressed', 'typed_engine_r1:native_RAM_or_D_headroom', 'typed_engine_r1:native_class_declaration_source_changed', 'typed_engine_r1:native_compiled_cache_bound', 'typed_engine_r1:native_export_payload_bound', 'typed_engine_r1:native_handshake_pipe_capacity_UNKNOWN', 'typed_engine_r1:native_handshake_short_write', 'typed_engine_r1:native_loaded_business_day_dependency_changed', 'typed_engine_r1:native_loaded_class_changed', 'typed_engine_r1:native_loaded_class_members_changed', 'typed_engine_r1:native_loaded_constant_changed', 'typed_engine_r1:native_loaded_consumer_changed', 'typed_engine_r1:native_loaded_defaults_changed', 'typed_engine_r1:native_loaded_dependency_changed', 'typed_engine_r1:native_loaded_function_changed', 'typed_engine_r1:native_loaded_standard_binding_changed', 'typed_engine_r1:native_pipe_query_UNKNOWN', 'typed_engine_r1:native_pipe_read_UNKNOWN', 'typed_engine_r1:native_root_and_budget_binding_UNKNOWN', 'typed_engine_r1:native_root_handshake_required', 'typed_engine_r1:native_unit_UNKNOWN', 'typed_engine_r1:old_charge_decreased', 'typed_engine_r1:original_ResearchDIO_required', 'typed_engine_r1:original_STARTED_record_required', 'typed_engine_r1:original_STARTED_reservation_required', 'typed_engine_r1:original_admission_changed', 'typed_engine_r1:original_bundle_CHANGED', 'typed_engine_r1:original_child_failed', 'typed_engine_r1:original_command_and_cwd_required', 'typed_engine_r1:original_consumer_private_graph', 'typed_engine_r1:original_cost_command_bound', 'typed_engine_r1:original_cost_health_callsite', 'typed_engine_r1:original_eleven_scope_binding', 'typed_engine_r1:original_lease_identity_changed', 'typed_engine_r1:original_offline_launcher_source_changed', 'typed_engine_r1:original_offline_loader_source_changed', 'typed_engine_r1:original_peak_UNKNOWN', 'typed_engine_r1:original_selected_worker_required', 'typed_engine_r1:original_stderr_bound', 'typed_engine_r1:original_task_bounds_do_not_cover_child_export', 'typed_engine_r1:original_task_runtime_changed', 'typed_engine_r1:original_worker_selected_context', 'typed_engine_r1:parent_aggregate_payload_bound', 'typed_engine_r1:parent_contract_changed', 'typed_engine_r1:parent_creation_or_record_bound', 'typed_engine_r1:parent_effect_kind_or_amount', 'typed_engine_r1:parent_effect_original_claim', 'typed_engine_r1:parent_payload_bound', 'typed_engine_r1:parent_source_plan', 'typed_engine_r1:phase_actual_custody_changed', 'typed_engine_r1:phase_clock_lease_or_day_CHANGED', 'typed_engine_r1:phase_original_bundle_CHANGED', 'typed_engine_r1:phase_pending_or_head_CHANGED', 'typed_engine_r1:phase_same_aggregate_charge_required', 'typed_engine_r1:phase_source_CHANGED', 'typed_engine_r1:physical_original_executable', 'typed_engine_r1:physical_source', 'typed_engine_r1:prelaunch_wall_or_lease_CHANGED', 'typed_engine_r1:private_job_binding_changed', 'typed_engine_r1:required_metadata_audit_route_only', 'typed_engine_r1:resource_CP_or_task_changed_during_acquisition', 'typed_engine_r1:resource_RAM25_D20GiB2peak', 'typed_engine_r1:resource_actual_CP_head_required_not_empty', 'typed_engine_r1:resource_actual_acquisition_incomplete', 'typed_engine_r1:resource_actual_current_dispatch_reader_binding_required', 'typed_engine_r1:resource_actual_day_plus_retained_charge_cap', 'typed_engine_r1:resource_actual_durable_queue_read_incomplete', 'typed_engine_r1:resource_actual_private_Job_UNKNOWN', 'typed_engine_r1:resource_canonical_bound', 'typed_engine_r1:resource_canonical_pending_bound_UNKNOWN', 'typed_engine_r1:resource_consumer_original_fragment_changed', 'typed_engine_r1:resource_current_day_plus_all_numeric_retained_Hub_cap', 'typed_engine_r1:resource_current_durable_queue_bound_UNKNOWN', 'typed_engine_r1:resource_exact_canonical_snapshot_required', 'typed_engine_r1:resource_live_or_exact_typed_IO_required', 'typed_engine_r1:resource_metadata_original_task_required', 'typed_engine_r1:resource_native_day_measurement_UNKNOWN', 'typed_engine_r1:resource_native_sample_stale', 'typed_engine_r1:resource_old_CP_charge_UNKNOWN', 'typed_engine_r1:resource_original_CP_bound_method_changed', 'typed_engine_r1:resource_original_metadata_CP_binding_required', 'typed_engine_r1:resource_original_sources', 'typed_engine_r1:resource_outstanding_duplicate', 'typed_engine_r1:resource_relevant_native_actor_join_UNKNOWN', 'typed_engine_r1:resource_retained_day_charge_UNKNOWN', 'typed_engine_r1:resource_retained_inventory_bound', 'typed_engine_r1:resource_same_current_cut_required', 'typed_engine_r1:resource_six_integer_fields_required', 'typed_engine_r1:resource_state_lock_busy', 'typed_engine_r1:resource_whole_read_bound', 'typed_engine_r1:running_actual_custody_CHANGED', 'typed_engine_r1:running_day_or_lease_CHANGED', 'typed_engine_r1:same_sealed_original_scope_guard', 'typed_engine_r1:sealed_budget_original_task_binding', 'typed_engine_r1:sealed_child_capture_RAM_cap_too_small', 'typed_engine_r1:sealed_guard_required', 'typed_engine_r1:sealed_original_RAM_guard_required', 'typed_engine_r1:sealed_runtime_sources_changed', 'typed_engine_r1:selected_original_backtesting_arguments', 'typed_engine_r1:selected_original_task_and_phase_binding', 'typed_engine_r1:single_cost_command_preparation', 'typed_engine_r1:source_identity', 'typed_engine_r1:source_open_changed', 'typed_engine_r1:source_owned_handshake_guard_required', 'typed_engine_r1:source_owned_terminal_phase_required', 'typed_engine_r1:source_prepared_cost_command_required', 'typed_engine_r1:source_prepared_cost_required', 'typed_engine_r1:source_read_changed', 'typed_engine_r1:source_reparse', 'typed_engine_r1:source_shape', 'typed_engine_r1:stdlib_context_abstract_dispatch_changed', 'typed_engine_r1:stdlib_context_class_body_changed', 'typed_engine_r1:stdlib_context_class_members_changed', 'typed_engine_r1:stdlib_context_class_pointer_or_bases_changed', 'typed_engine_r1:stdlib_context_classmethod_changed', 'typed_engine_r1:stdlib_context_compiler_metadata_changed', 'typed_engine_r1:stdlib_context_generic_dependency_changed', 'typed_engine_r1:stdlib_context_source_bound', 'typed_engine_r1:stdlib_contextmanager_changed', 'typed_engine_r1:stdlib_contextmanager_dependency_changed', 'typed_engine_r1:stdlib_dispatch_builtins_changed', 'typed_engine_r1:stdlib_dispatch_global_binding_changed', 'typed_engine_r1:stdlib_dispatch_global_not_qualified', 'typed_engine_r1:stdlib_wraps_body_changed', 'typed_engine_r1:stdlib_wraps_defaults_changed', 'typed_engine_r1:stock_fixed_module_only', 'typed_engine_r1:stock_original_readonly_body_changed', 'typed_engine_r1:terminal_claimed_strategy_CHANGED', 'typed_engine_r1:typed_D_path_required', 'typed_engine_r1:typed_STARTED_layout_required', 'typed_engine_r1:typed_attach_CP_changed', 'typed_engine_r1:typed_attach_worker_not_idle', 'typed_engine_r1:typed_bounded_timeout', 'typed_engine_r1:typed_declared_contextmanager_binding_changed', 'typed_engine_r1:typed_dynamic_writers_forbidden', 'typed_engine_r1:typed_exact_v2_v3_profile', 'typed_engine_r1:typed_finite_parent_window_required', 'typed_engine_r1:typed_fixed_D_volume', 'typed_engine_r1:typed_full_original_scope', 'typed_engine_r1:typed_idle_CAS', 'typed_engine_r1:typed_metadata_CP_instance_changed', 'typed_engine_r1:typed_metadata_C_method_changed', 'typed_engine_r1:typed_metadata_actual_ACK_identity_changed', 'typed_engine_r1:typed_metadata_actual_ACK_replay_conflict', 'typed_engine_r1:typed_metadata_actual_resource_acquisition_required', 'typed_engine_r1:typed_metadata_commit_boundary_changed', 'typed_engine_r1:typed_metadata_current_pending_headroom_or_day_unknown', 'typed_engine_r1:typed_metadata_custody_failed_or_active_task_refused', 'typed_engine_r1:typed_metadata_custody_original_IO_owner_instance_required', 'typed_engine_r1:typed_metadata_custody_original_instance_owner_changed', 'typed_engine_r1:typed_metadata_custody_original_metadata_guard_changed', 'typed_engine_r1:typed_metadata_custody_record_or_worker_changed', 'typed_engine_r1:typed_metadata_existing_forward_decision_required', 'typed_engine_r1:typed_metadata_first_failure_no_automatic_retry', 'typed_engine_r1:typed_metadata_fixed_capacity_exhausted', 'typed_engine_r1:typed_metadata_instance_owner_method_changed', 'typed_engine_r1:typed_metadata_not_execution_permission', 'typed_engine_r1:typed_metadata_original_CP_dependency_changed', 'typed_engine_r1:typed_metadata_original_CP_instance_method_changed', 'typed_engine_r1:typed_metadata_original_fault_callback_changed', 'typed_engine_r1:typed_metadata_original_lineage_changed', 'typed_engine_r1:typed_metadata_original_numeric_reservation_required', 'typed_engine_r1:typed_metadata_original_owner_guard_changed', 'typed_engine_r1:typed_metadata_original_pre_sample_changed', 'typed_engine_r1:typed_metadata_original_writer_changed', 'typed_engine_r1:typed_metadata_retained_numeric_room_unknown', 'typed_engine_r1:typed_metadata_started_original_reservation', 'typed_engine_r1:typed_metadata_state_lock_busy', 'typed_engine_r1:typed_metadata_terminal_CAS_record_changed', 'typed_engine_r1:typed_metadata_terminal_original_ACK_custody_required', 'typed_engine_r1:typed_metadata_terminal_recovery_actual_sources_required', 'typed_engine_r1:typed_metadata_window_binding_or_clock_changed', 'typed_engine_r1:typed_metadata_writer_hook_body_changed', 'typed_engine_r1:typed_metadata_writer_hook_changed', 'typed_engine_r1:typed_metadata_writer_hook_closure_changed', 'typed_engine_r1:typed_offline_artifact_required', 'typed_engine_r1:typed_original_consumer_binding_changed', 'typed_engine_r1:typed_original_grant_and_inputs_required', 'typed_engine_r1:typed_original_parent_effect_reservation_required', 'typed_engine_r1:typed_path_or_command_override', 'typed_engine_r1:typed_path_outside_original_11_roots', 'typed_engine_r1:typed_pending_current_native_actor_Job_required', 'typed_engine_r1:typed_pending_execution_claim_changed', 'typed_engine_r1:typed_pending_forward_terminal_status_required', 'typed_engine_r1:typed_pending_immutable_identity_changed', 'typed_engine_r1:typed_pending_immutable_reference_required', 'typed_engine_r1:typed_pending_metadata_custody_changed', 'typed_engine_r1:typed_pending_metadata_requires_no_active_child', 'typed_engine_r1:typed_pending_original_forward_sample_required', 'typed_engine_r1:typed_pending_original_inventory_bound', 'typed_engine_r1:typed_pending_original_numeric_request_required', 'typed_engine_r1:typed_pending_original_recovery_required', 'typed_engine_r1:typed_pending_owned_forward_decision_required', 'typed_engine_r1:typed_pending_prior_failure_no_automatic_recovery', 'typed_engine_r1:typed_pending_started_requires_same_active_effect_custody', 'typed_engine_r1:typed_pending_terminal_lineage_or_custody_changed', 'typed_engine_r1:typed_pending_terminal_observation_identity_changed', 'typed_engine_r1:typed_private_IO_base_changed', 'typed_engine_r1:typed_private_class_changed', 'typed_engine_r1:typed_private_class_members_changed', 'typed_engine_r1:typed_private_context_declaration_changed', 'typed_engine_r1:typed_private_context_wrapper_changed', 'typed_engine_r1:typed_private_declared_context_wrapper_missing', 'typed_engine_r1:typed_private_decorator_not_supported', 'typed_engine_r1:typed_private_instance_method_shadowed', 'typed_engine_r1:typed_private_instance_type_changed', 'typed_engine_r1:typed_private_loaded_body_changed', 'typed_engine_r1:typed_private_source_not_in_fixed_index', 'typed_engine_r1:typed_private_source_path_changed', 'typed_engine_r1:typed_private_undeclared_wrapper', 'typed_engine_r1:typed_readonly_clone_preserves_CP_head_and_old_charges', 'typed_engine_r1:typed_research_only', 'typed_engine_r1:typed_route_task_changed', 'typed_engine_r1:typed_route_version_and_readonly', 'typed_engine_r1:typed_running_finite_window_required', 'typed_engine_r1:typed_runtime_READY_changed', 'typed_engine_r1:typed_runtime_profile', 'typed_engine_r1:typed_task_shape', 'typed_engine_r1:typed_task_type', 'typed_engine_r1:typed_version', 'typed_engine_r1:unsupported_explicit_selector', 'eligible_namespace_single_original_task_required', 'eligible_namespace_registered_original_grant_required', 'eligible_namespace_original_signed_task_binding_changed', 'eligible_namespace_exact_original_request_projection_required', 'eligible_namespace_authorization_digest_changed', 'eligible_namespace_exact_finite_bounds_required', 'eligible_namespace_original_policy_changed_during_read'))


def encoded(value):
    return json.dumps(value,sort_keys=True,ensure_ascii=True,separators=(',',':'),allow_nan=False).encode('ascii')

def sha(value):return hashlib.sha256(encoded(value)).hexdigest()

def instant(value):
    need(type(value) is str and 0<len(value)<=64,'eligible_timestamp_unknown')
    result=datetime.fromisoformat(value.replace('Z','+00:00'))
    need(result.utcoffset() is not None,'eligible_timestamp_zone_unknown')
    return result

def identifier(value,maximum=256):
    return type(value) is str and 0<len(value)<=maximum and value==value.strip() and not any(c in value for c in '\0\r\n')

def read_API_source(path):
    """Actual API exceeds the private helper's 128KiB source-file limit.

    This separate finite 1MiB reader retains physical/single-link/same-object
    and read-time source checks; it does not relax any ledger or resource cap.
    """
    path=Path(path)
    need(path.is_absolute() and path.resolve(strict=True)==path,'eligible_API_source_physical_required')
    for ancestor in (path,*path.parents):
        info=ancestor.lstat()
        need(not stat.S_ISLNK(info.st_mode) and not getattr(info,'st_file_attributes',0)&0x400,
             'eligible_API_source_reparse')
    shape=lambda info:(info.st_dev,info.st_ino,info.st_size,info.st_mtime_ns,info.st_ctime_ns)
    before=path.lstat()
    need(stat.S_ISREG(before.st_mode) and before.st_nlink==1 and 0<before.st_size<=1048576,
         'eligible_API_source_bound_or_alias')
    with path.open('rb') as stream:
        need(shape(os.fstat(stream.fileno()))==shape(before),'eligible_API_source_changed')
        raw=stream.read(1048577)
        need(shape(os.fstat(stream.fileno()))==shape(before),'eligible_API_source_changed')
    need(len(raw)==before.st_size and shape(path.lstat())==shape(before) and
         hashlib.sha256(raw).hexdigest()==API_SHA,'eligible_API_source_changed')
    return raw

def _original_verify_token_Header_None(api,value,declaration,compiled):
    """Only the source-pinned original verify_token Header(None), never an AST evaluator."""
    from qf_typed_engine_r1.source import nested
    args=declaration.args
    need(declaration.name=='verify_token' and not declaration.decorator_list and
         not args.posonlyargs and len(args.args)==1 and args.args[0].arg=='authorization' and
         args.vararg is None and not args.kwonlyargs and args.kwarg is None and
         len(args.defaults)==1,'eligible_original_auth_function_changed')
    node=args.defaults[0]
    need(isinstance(node,ast.Call) and isinstance(node.func,ast.Name) and node.func.id=='Header' and
         len(node.args)==1 and isinstance(node.args[0],ast.Constant) and node.args[0].value is None and
         not node.keywords,'eligible_original_auth_dependency_expression_changed')
    need(type(value) is types.FunctionType and value.__globals__ is vars(api) and
         value.__code__==nested(compiled,'verify_token') and not value.__closure__ and
         not hasattr(value,'__wrapped__') and value.__kwdefaults__ is None and
         type(value.__defaults__) is tuple and len(value.__defaults__)==1,
         'eligible_original_auth_function_changed')
    typing_module=sys.modules.get('typing')
    need(type(typing_module) is types.ModuleType and vars(api).get('Optional') is vars(typing_module).get('Optional') and
         value.__annotations__=={'authorization':vars(typing_module)['Optional'][str],'return':dict},
         'eligible_original_auth_function_changed')
    fixed=(('fastapi.param_functions','/opt/quant-fabric/06_services/cloud-hub-api/venv/lib/python3.11/site-packages/fastapi/param_functions.py','e1f4c2565bc40db010afb82f59890e5fc864b5d97623093e92fe05693cfb3fcc'),
           ('fastapi.params','/opt/quant-fabric/06_services/cloud-hub-api/venv/lib/python3.11/site-packages/fastapi/params.py','38dcb14ef9c5355ac9fe60807aafd6458a2a2298f7edacfcc601b07233b53bd1'),
           ('pydantic.fields','/opt/quant-fabric/06_services/cloud-hub-api/venv/lib/python3.11/site-packages/pydantic/fields.py','6bc66125f23c143e934030fbf9c58c9b5657950bdad3031d4f6132e55bd57be3'))
    modules={};codes={}
    for name,path,pin in fixed:
        module=sys.modules.get(name)
        need(type(module) is types.ModuleType and vars(module).get('__file__')==path,
             'eligible_original_auth_dependency_changed')
        raw=read_source(path,pin)
        modules[name]=module;codes[name]=compile(raw,path,'exec',dont_inherit=True)
    functions=modules['fastapi.param_functions'];params=modules['fastapi.params'];fields=modules['pydantic.fields']
    Header=vars(params).get('Header');Param=vars(params).get('Param');FieldInfo=vars(fields).get('FieldInfo')
    factory=vars(api).get('Header')
    need(type(factory) is types.FunctionType and factory is vars(functions).get('Header') and
         factory.__globals__ is vars(functions) and factory.__code__==nested(codes['fastapi.param_functions'],'Header') and
         not factory.__closure__ and type(Header) is type and type(Param) is type and type(FieldInfo) is type and
         Header.__bases__==(Param,) and Param.__bases__==(FieldInfo,),
         'eligible_original_auth_dependency_changed')
    for module_name,klass in (('fastapi.params',Header),('fastapi.params',Param),('pydantic.fields',FieldInfo)):
        fn=vars(klass).get('__init__')
        need(type(fn) is types.FunctionType and fn.__globals__ is vars(modules[module_name]) and
             fn.__code__==nested(nested(codes[module_name],klass.__name__),'__init__') and
             (not fn.__closure__ or fn.__code__.co_freevars==('__class__',) and
              len(fn.__closure__)==1 and fn.__closure__[0].cell_contents is klass),
             'eligible_original_auth_dependency_changed')
    actual=value.__defaults__[0]
    need(set(vars(Header))=={'__module__','in_','__init__','__doc__'} and
         set(vars(Param))=={'__module__','__annotations__','__init__','__repr__','__dict__','__weakref__','__doc__'},
         'eligible_original_auth_dependency_changed')
    need(type(actual) is Header and vars(Header).get('in_') is vars(params).get('ParamTypes').header and
         vars(vars(Header)['in_']).get('_value_')=='header',
         'eligible_original_auth_defaults_changed')
    # These fixed data fields are derived from the actual 0.136.1/2.13.4 Source.
    # No constructor, dependency, descriptor selected by caller, or factory is invoked.
    none_fields=('default','default_factory','alias_priority',
        'validation_alias','serialization_alias','title','field_title_generator','description',
        'examples','exclude','exclude_if','discriminator','deprecated','frozen','validate_default',
        'init','init_var','kw_only')
    for name in ('annotation','alias',*none_fields,'repr','metadata','json_schema_extra','_attributes_set','_qualifiers',
                 '_complete','_original_annotation','_original_assignment','_final'):
        descriptor=vars(FieldInfo).get(name)
        need(type(descriptor) is types.MemberDescriptorType and descriptor.__objclass__ is FieldInfo and
             descriptor.__name__==name,'eligible_original_auth_dependency_changed')
    need(object.__getattribute__(actual,'annotation') is vars(typing_module)['Optional'][str] and
         type(object.__getattribute__(actual,'alias')) is str and
         object.__getattribute__(actual,'alias')=='authorization' and
         all(object.__getattribute__(actual,name) is None for name in none_fields) and
         object.__getattribute__(actual,'repr') is True and
         type(object.__getattribute__(actual,'metadata')) is list and
         object.__getattribute__(actual,'metadata')==[] and
         type(object.__getattribute__(actual,'json_schema_extra')) is dict and
         object.__getattribute__(actual,'json_schema_extra')=={},
         'eligible_original_auth_defaults_changed')
    core=sys.modules.get('pydantic_core')
    need(type(core) is types.ModuleType and vars(fields).get('PydanticUndefined') is vars(core).get('PydanticUndefined') and
         vars(params).get('Undefined') is vars(core).get('PydanticUndefined'),
         'eligible_original_auth_dependency_changed')
    undefined=vars(core)['PydanticUndefined']
    private=object.__getattribute__(actual,'_attributes_set')
    private_none={'default','alias','title','description','discriminator','deprecated',
        'annotation','validation_alias','serialization_alias'}
    need(type(private) is dict and set(private)==private_none|{'json_schema_extra'} and
         all(private[name] is None for name in private_none) and
         type(private['json_schema_extra']) is dict and not private['json_schema_extra'] and
         type(object.__getattribute__(actual,'_qualifiers')) is set and
         not object.__getattribute__(actual,'_qualifiers') and
         object.__getattribute__(actual,'_complete') is True and
         object.__getattribute__(actual,'_original_annotation') is undefined and
         object.__getattribute__(actual,'_original_assignment') is undefined and
         object.__getattribute__(actual,'_final') is False,
         'eligible_original_auth_defaults_changed')
    data=object.__getattribute__(actual,'__dict__')
    need(set(data)=={'convert_underscores','example','include_in_schema','openapi_examples'} and
         data['convert_underscores'] is True and data['include_in_schema'] is True and
         data['openapi_examples'] is None and data['example'] is vars(params).get('_Unset'),
         'eligible_original_auth_defaults_changed')
    return value


def api_function_factory(api,raw):
    """Single-call immutable compiled facts; never a cached loaded verdict.

    Every callback rechecks full physical bytes and parses only its original
    complete function slice into a fresh AST. No mutable expected AST survives
    factory return; all original locations/default/decorator checks remain.
    """
    need(type(api) is types.ModuleType and type(raw) is bytes and
         read_API_source(api.__file__)==raw,'eligible_API_source_changed')
    path=api.__file__
    compiled=compile(raw,path,'exec',dont_inherit=True);tree=ast.parse(raw)
    lines=raw.splitlines(keepends=True);offsets=[0]
    for line in lines:offsets.append(offsets[-1]+len(line))
    facts=[]
    for node in tree.body:
        if not isinstance(node,ast.FunctionDef):continue
        first=min([node.lineno]+[decorator.lineno for decorator in node.decorator_list])
        start,stop=offsets[first-1],offsets[node.end_lineno]
        facts.append((node.name,first,start,stop,raw[start:stop]))
    entries=tuple(facts)
    def checker(selected_api,selected_raw,name):
        need(selected_api is api and api.__file__==path and type(selected_raw) is bytes and
             selected_raw==raw and read_API_source(path)==raw,'eligible_API_source_changed')
        need(type(name) is str,'eligible_original_auth_function_changed')
        row=next((item for item in entries if item[0]==name),None)
        need(row is not None,'eligible_original_auth_function_changed')
        _,first,start,stop,fragment=row
        need(raw[start:stop]==fragment,'eligible_API_source_changed')
        parsed=ast.parse(fragment)
        declaration=next(node for node in parsed.body if isinstance(node,ast.FunctionDef) and node.name==name)
        ast.increment_lineno(declaration,first-1)
        return _api_function_from_facts(api,raw,name,compiled,declaration,checker)
    return checker


def api_function(api,raw,name):
    return api_function_factory(api,raw)(api,raw,name)


def _api_function_from_facts(api,raw,name,compiled,declaration,checker):
    from qf_typed_engine_r1.source import nested
    value=vars(api).get(name)
    dependency_defaults=[node for node in declaration.args.defaults if isinstance(node,ast.Call) and
                         isinstance(node.func,ast.Name) and node.func.id=='Depends']
    if name=='verify_token' and not dependency_defaults:
        return _original_verify_token_Header_None(api,value,declaration,compiled)
    if not dependency_defaults:return loaded.function(value,nested(compiled,name),declaration,api,compiled)
    # The original API auth signatures contain source-declared FastAPI Depends
    # objects. A literal-only matcher cannot qualify them; compare their exact
    # source dependency pointer and original flags without invoking a factory.
    need(type(value) is types.FunctionType and value.__globals__ is vars(api) and
         value.__code__==nested(compiled,name) and not value.__closure__ and not hasattr(value,'__wrapped__') and
         not declaration.decorator_list,'eligible_original_auth_function_changed')
    defaults=value.__defaults__ or ()
    need(len(defaults)==len(declaration.args.defaults) and value.__kwdefaults__ is None,
         'eligible_original_auth_defaults_changed')
    from qf_typed_migration_r2.native_source import default_matches
    for actual,node in zip(defaults,declaration.args.defaults):
        if node in dependency_defaults:
            need(len(node.args)==1 and isinstance(node.args[0],ast.Name) and not node.keywords,
                 'eligible_original_auth_dependency_expression_changed')
            target=vars(api).get(node.args[0].id)
            params=sys.modules.get('fastapi.params')
            need(params is not None and type(actual) is vars(params).get('Depends') and
                 actual.dependency is target and actual.use_cache is True and
                 set(vars(actual)) in ({'dependency','use_cache'},{'dependency','use_cache','scope'}) and
                 getattr(actual,'scope',None) is None,'eligible_original_auth_dependency_changed')
            if type(target) is types.FunctionType:checker(api,raw,node.args[0].id)
            else:
                need(node.args[0].id=='oauth2' and type(target) is vars(api).get('OAuth2PasswordBearer'),
                     'eligible_original_auth_security_dependency_changed')
        else:need(default_matches(actual,node,api,compiled),'eligible_original_auth_defaults_changed')
    return value

def get_status(node):
    """Exact original current.get('status') expression, not arbitrary AST text."""
    return (isinstance(node,ast.Call) and isinstance(node.func,ast.Attribute) and
        isinstance(node.func.value,ast.Name) and node.func.value.id=='current' and node.func.attr=='get' and
        len(node.args)==1 and isinstance(node.args[0],ast.Constant) and node.args[0].value=='status' and not node.keywords)

def status_refusal(declaration,statuses,operation):
    candidates=[]
    for node in ast.walk(declaration):
        if not isinstance(node,ast.If):continue
        terms=node.test.values if isinstance(node.test,ast.BoolOp) and isinstance(node.test.op,ast.Or) else [node.test]
        for term in terms:
            if not isinstance(term,ast.Compare) or len(term.ops)!=1 or len(term.comparators)!=1 or not get_status(term.left):continue
            try:value=ast.literal_eval(term.comparators[0])
            except (ValueError,TypeError):continue
            op=term.ops[0]
            exact=(operation=='claim' and isinstance(op,ast.NotEq) and value=='pending' or
                   operation=='renew' and isinstance(op,ast.NotIn) and type(value) in (set,tuple,list) and set(value)==set(statuses))
            if exact and any(isinstance(child,ast.Return) for child in node.body):candidates.append(node)
    need(len(candidates)==1,'eligible_original_status_gate_not_unique')
    return ast.dump(candidates[0].test,include_attributes=False)

def source_proof(raw):
    tree=ast.parse(raw)
    declarations={n.name:n for n in tree.body if isinstance(n,ast.FunctionDef)}
    claim=status_refusal(declarations['claim_task_atomically'],('pending',),'claim')
    renewal=status_refusal(declarations['renew_worker_task_lease'],('claimed','running'),'renew')
    renew=declarations['renew_worker_task_lease']
    expired=[n for n in ast.walk(renew) if isinstance(n,ast.If) and any(
        isinstance(r,ast.Return) and isinstance(r.value,ast.Dict) and any(
        isinstance(v,ast.Constant) and v.value=='original_lease_expired' for v in r.value.values)
        for r in n.body)]
    need(len(expired)==1,'eligible_original_expired_lease_gate_missing')
    return dict(schema='original_dispatch_source_predicates_r8',API_loaded_source_sha256=API_SHA,
        claim_status_gate_sha256=sha(claim),renew_status_gate_sha256=sha(renewal),
        expired_lease_gate_sha256=sha(ast.dump(expired[0].test,include_attributes=False)),
        selector_helper_sources=dict(selector.HELPERS),
        selector_semantics='ACTUAL_LAST_RECORD_NEVER_COMMAND_FIELD_BACKFILL',
        claim_allowed_status='pending',renew_allowed_statuses=['claimed','running'],
        expired_lease_is_renewable=False,new_grant=False,new_claim=False,canonical_write=False)

def source_proof_for_api(api,raw):
    """Same complete proof at initial and terminal Source cuts."""
    proof=source_proof(raw)
    legacy=api.READ_LEGACY_TASKS
    need(type(legacy) is bool,'eligible_selector_original_namespace_type')
    proof['selector_legacy_reader_enabled']=legacy
    return proof


def prove_api_and_checker(api):
    """Actual CodeTypes + pinned file + exact source predicates before reads.

    This checks source eligibility, not an executed claim or resource grant.
    Final independent qualification also inspects the exact current bodies.
    """
    loaded.module(sys.modules[__name__]);loaded.module(common)
    raw=read_API_source(api.__file__)
    checker=api_function_factory(api,raw)
    for name in ('claim_task_atomically','renew_worker_task_lease','canonical_d_task_inventory','parse_iso'):
        checker(api,raw,name)
    # The pinned source is a single original task/lease domain. Its expiry
    # refusal must be explicit, never inferred from elapsed sample duration.
    need(api.PROJECT_ROOT==Path('/opt/quant-fabric'),'eligible_selector_loaded_API_same_root_required')
    selector.qualify(api,raw,checker)
    proof=source_proof_for_api(api,raw)
    return proof,checker


def prove_api(api):
    proof,checker=prove_api_and_checker(api)
    return proof

def classify(task,*,at):
    """Future dispatch demand classification; history storage never released."""
    status=task.get('status')
    need(identifier(status,64),'eligible_status_unknown_not_terminal')
    if status in NONRUNNING:return 'ORIGINAL_CANNOT_CLAIM_OR_RENEW_CURRENT_STATUS'
    if status=='pending':return 'MAY_CLAIM'
    if status in ('claimed','running'):
        lease=instant(task.get('lease_expires_at'))
        return 'MAY_RENEW_OR_ALREADY_RUNNING' if lease>instant(at) else 'ORIGINAL_LEASE_EXPIRED_CURRENT_EXECUTION_UNPROVEN'
    return 'UNRECOGNIZED_STATUS_CURRENT_EXECUTION_UNPROVEN'

def namespace_bindings(root,states):
    """Authenticate only already registered namespace commands, read-only.

    Initial empty-queue resource reads need no future claim/result/grant. For
    a canonical task that already carries a grant, reuse the original static
    signature/catalog/registration verifier; never call admission/advance or
    issue here. The caller holds the original claim lock and double reads.
    """
    import qf_owned_leaf_resource_v2 as owned
    loaded.module(owned)
    rows=[task for task in states.values() if type(task) is dict and
           type(task.get('params')) is dict and
           ('D_finite_namespace' in task['params'] or owned.selected(task))]
    if not rows:return {}
    need(sum(not owned.selected(t) for t in rows)<=1 and sum(owned.selected(t) for t in rows)<=3,'eligible_namespace_single_original_task_required')
    import research_deterministic_grant as issuer
    import qf_current_eligible_issuer_r8 as consumer
    loaded.module(consumer)
    read_source(issuer.__file__,consumer.ISSUER_SHA)
    for name in ('decode','raw_file','physical','obj','verify_policy','finite_namespace_binding'):
        checked_function(issuer,consumer.ISSUER_SHA,name)
    registry=issuer.decode(issuer.raw_file(issuer.physical(root,issuer.REGISTRY),16777216))
    result={}
    for task in rows:
        reference=task['params'].get('deterministic_grant')
        need(type(reference) is dict and set(reference)=={'path','sha256'},
             'eligible_namespace_registered_original_grant_required')
        policy=issuer.obj(root,reference)
        # Old non-dispatchable rows retain their signed numeric commitments;
        # authenticating historical accounting does not revive an expired or
        # superseded grant. Only actual current pending/claimed/running rows
        # require the original live registered-policy check.
        issuer.verify_policy(root,policy,registry,
                             live=task.get('status') in ('pending','claimed','running'))
        binding=issuer.finite_namespace_binding(root,policy)
        need(type(binding) is dict and task.get('task_id')==binding['task_id'],
              'eligible_namespace_original_signed_task_binding_changed')
        if owned.selected(task):
            need(binding.get('schema')==owned.BINDING and
                 task['params']['source_revision']==binding['leaf']['source_revision'],
                 'eligible_namespace_original_signed_task_binding_changed')
        else:
            need(task['params']['D_finite_namespace']==binding['authorization'],
                 'eligible_namespace_original_signed_task_binding_changed')
        result[task['task_id']]=binding
    return result

def namespace_request(task,binding):
    """Public bounded projection, never a mutation of the claimed task.

    Parent CP scope is deliberately not asserted here: it is not present in
    the signed task/wire. Original Worker owner still checks that actual scope.
    """
    if type(binding) is dict and binding.get('schema')=='original_signed_catalog_owned_leaf_binding_v2':
        import qf_owned_leaf_resource_v2 as owned
        loaded.module(owned)
        return owned.request_projection(task,binding)
    need(type(binding) is dict and type(task.get('params')) is dict and
         task.get('task_id')==binding.get('task_id') and task.get('target_node')=='local-01' and
         task.get('task_type')=='freqtrade_min_backtest' and
         task['params'].get('D_storage_request') is None and
         task['params'].get('D_finite_namespace')==binding.get('authorization'),
         'eligible_namespace_exact_original_request_projection_required')
    authorization=binding['authorization']
    need(common.digest(authorization)==binding['authorization_sha256'],
         'eligible_namespace_authorization_digest_changed')
    growth=authorization['research_output_limit_bytes'];temporary=authorization['temp_peak_limit_bytes']
    need(type(growth) is int and growth==134217728 and type(temporary) is int and temporary==536870912,
         'eligible_namespace_exact_finite_bounds_required')
    return dict(schema='r19_finite_namespace_canonical_request_projection_v1',
        authorization_sha256=binding['authorization_sha256'],
        persistent_growth_bound_bytes=growth,temp_peak_bound_bytes=temporary,
        peak_bound_bytes=growth+temporary,
        bounds_source='original_signed_catalog_D_finite_namespace:'+binding['authorization_sha256'],
        bounds_basis='source_qualified_original_ParentEffects_and_fixed_namespace_writable_layout')

def project(states,node,body,proof,*,at,dispatch_view,namespace_binding_map=None):
    """Complete read, preserving every returned historical obligation field.

    Current dispatch P is distinct from historical charge. Even an expired
    current lease cannot prove a child has exited; the Worker native actor/Job
    join must refuse it until original controlled reconciliation.
    """
    need(type(states) is dict and len(states)<=65536 and type(node) is dict,
         'eligible_complete_state_or_node_unknown')
    need(proof.get('API_loaded_source_sha256')==API_SHA and proof.get('claim_allowed_status')=='pending' and
         proof.get('renew_allowed_statuses')==['claimed','running'] and proof.get('expired_lease_is_renewable') is False,
         'eligible_original_dispatch_source_contract_required')
    need(identifier(body.node_id,64) and identifier(body.worker_generation,128) and
         type(body.runtime_source_hash) is str and re.fullmatch('[0-9a-f]{64}',body.runtime_source_hash) is not None and
         node.get('canonical_authoritative') is True and node.get('credential_scope')=='node_bound' and
         node.get('runtime_instance_id')==body.worker_generation and node.get('runtime_source_hash')==body.runtime_source_hash and
         0<=(instant(at)-instant(node.get('timestamp'))).total_seconds()<=90,
         'eligible_same_node_generation_source_fresh_required')
    need(type(dispatch_view) is dict and dispatch_view.get('schema')=='original_last_record_dispatch_view_r8_r2'
         and dispatch_view.get('historical_charge_released') is False,
         'eligible_selector_actual_last_record_view_required')
    retained=body.retained_task_ids
    need(type(retained) is list and len(retained)<=256 and len(set(retained))==len(retained) and
         all(identifier(v) for v in retained),'eligible_retained_id_bound')
    rows=[];seen=set();missing=[];unknown=[];historical_unknown=[];excluded=[];requested=[]
    for task_id,task in sorted(states.items()):
        need(identifier(task_id) and type(task) is dict and task.get('task_id')==task_id,
             'eligible_snapshot_row_identity_unknown')
        observed=dispatch_view['states'].get(task_id)
        need(type(observed) is dict,'eligible_selector_row_missing_last_record')
        target=observed.get('target_node') or observed.get('params_target_node')
        claimed=observed.get('claimed_by')
        owned=target==body.node_id or claimed==body.node_id
        history_owned=task.get('target_node')==body.node_id or task.get('claimed_by')==body.node_id
        # Original task_matches_worker treats every JSON falsey target as
        # unassigned, independent of claimed_by for a pending task. Retain
        # that entire possible routing domain before status classification.
        potential=owned or not target
        wanted=task_id in retained
        if wanted and not (owned or history_owned):missing.append(task_id)
        if not potential and not (wanted and history_owned):continue
        if observed.get('status') in TERMINAL and not(wanted and (owned or history_owned)):continue
        eligibility=selector.classification(observed,at=at,parse_instant=instant)
        params=task.get('params');kind=task.get('task_type')
        commitment=task.get('representation')=='fixed_Hub_D_lifecycle_commitment_fields_v2'
        complete=(task.get('params_object') is True if commitment else type(params) is dict) and identifier(kind,128)
        request=(task.get('D_storage_request') if commitment else params.get('D_storage_request')) if complete else None
        if (complete and not commitment and type(namespace_binding_map) is dict and
                task_id in namespace_binding_map):
            request=namespace_request(task,namespace_binding_map[task_id])
        reservation=(task.get('deterministic_resource_reservation') if commitment else params.get('deterministic_resource_reservation')) if complete else None
        params_sha=task.get('params_sha256') if commitment else sha(params) if complete else None
        input_sha=task.get('input_sha256') if commitment else sha(dict(task_type=kind.lower().replace('-','_'),params=params)) if complete else None
        need(not complete or all(type(v) is str and re.fullmatch('[0-9a-f]{64}',v) for v in (params_sha,input_sha)),
             'eligible_reader_complete_command_hashes_required')
        need(len(encoded([request,reservation]))<=16384,'eligible_storage_metadata_bound')
        g=request.get('persistent_growth_bound_bytes') if type(request) is dict else None
        p=request.get('peak_bound_bytes') if type(request) is dict else None
        known=type(g) is int and type(p) is int and 0<=g<=p
        row={k:copy.deepcopy(task.get(k)) for k in ('task_id','task_type','status','target_node','claimed_by',
               'claim_id','worker_generation','lease_expires_at')}
        row.update(params_sha256=params_sha if complete else None,
            D_input_sha256=input_sha if complete else None,
            D_storage_request=copy.deepcopy(request),deterministic_resource_reservation=copy.deepcopy(reservation),
            canonical_terminal=task.get('status') in TERMINAL,local_started_or_UNKNOWN_released=False,
            command_fields_complete=complete,original_dispatch_eligibility=eligibility,
            original_dispatch_selector=copy.deepcopy(observed),
            historical_storage_obligation='REQUESTED_BOUND_NOT_RELEASED' if known else 'UNKNOWN_RETAINED',
            current_requested_bounds_known=known,requested_bounds_are_physical_enforcement=False)
        rows.append(row);seen.add(task_id)
        if not known:historical_unknown.append(task_id)
        if eligibility=='ORIGINAL_CANNOT_CLAIM_OR_RENEW_CURRENT_STATUS':excluded.append(task_id)
        elif eligibility in ('MAY_CLAIM','MAY_RENEW_OR_ALREADY_RUNNING') and known and complete:requested.append(task_id)
        else:unknown.append(task_id)
        need(len(rows)<=256,'eligible_row_bound_no_truncation')
    missing+=list(set(retained)-set(states))
    result=dict(schema_version=SCHEMA,coverage=COVERAGE,complete=not missing,
        node_id=body.node_id,worker_generation=body.worker_generation,runtime_source_hash=body.runtime_source_hash,
        API_loaded_source_sha256=API_SHA,dispatch_source_proof=proof,checked_at=at,snapshot_sha256=sha(states),
        rows=rows,missing_or_foreign_retained_task_ids=sorted(set(missing)),
        current_non_dispatchable_task_ids=excluded,current_numeric_requested_task_ids=requested,
        current_unproven_task_ids=unknown,historical_unknown_storage_task_ids=historical_unknown,
        historical_charge_released=False,current_native_actor_join_still_required=True,
        full_external_pending_coverage=False,canonical_write=False,new_grant=False,new_claim=False,
        refund=False,execution_eligible=False,retirement_is_storage_release=False)
    if result['complete']:
        result['current_dispatch_cut']=common.cut(result,retained)
        result['current_dispatch_cut_sha256']=common.digest(result['current_dispatch_cut'])
    need(len(encoded(result))<=1048576,'eligible_reply_bound_no_truncation')
    return result

def read(api,body):
    """One shared-lock complete snapshot/node double read, no claim/query write."""
    started=datetime.now(timezone.utc);tick=time.monotonic();stage='SOURCE'
    try:
        proof=prove_api(api)
        need(READER_SHA==reader_binding.PINS[reader_binding.NAME+'.py'] and type(api.READ_LEGACY_TASKS) is bool,
             'eligible_actual_RUN_reader_source_not_fixed')
        reader=reader_binding.load()
        stage='ORIGINAL_CLAIM_LOCK'
        with api.TASK_CLAIM_LOCK.open('rb') as lock:
            api.fcntl.flock(lock.fileno(),api.fcntl.LOCK_SH|api.fcntl.LOCK_NB)
            stage='COMPLETE_CURRENT_SNAPSHOT'
            states,evidence=reader_binding.inventory(api.PROJECT_ROOT,include_legacy=api.READ_LEGACY_TASKS)
            node=reader.node_snapshot(api.PROJECT_ROOT,body.node_id)
            stage='ORIGINAL_DISPATCH_SELECTOR'
            dispatch_view=selector.validate_reader_view(api,states,evidence,read_API_source(api.__file__),api_function)
            stage='ELIGIBLE_PROJECTION';at=datetime.now(timezone.utc).isoformat()
            finite_bindings=namespace_bindings(api.PROJECT_ROOT,states)
            result=project(states,node,body,proof,at=at,dispatch_view=dispatch_view,
                           namespace_binding_map=finite_bindings)
            stage='TERMINAL_DOUBLE_READ'
            terminal_states,terminal_evidence=reader_binding.inventory(api.PROJECT_ROOT,include_legacy=api.READ_LEGACY_TASKS)
            need(terminal_states==states and terminal_evidence==evidence,
                 'eligible_selector_terminal_last_record_changed')
            need(terminal_states==states and
                 reader.node_snapshot(api.PROJECT_ROOT,body.node_id)==node,
                 'eligible_original_complete_snapshot_changed')
            need(namespace_bindings(api.PROJECT_ROOT,terminal_states)==finite_bindings,
                 'eligible_namespace_original_policy_changed_during_read')
            need(prove_api(api)==proof,'eligible_original_dispatch_source_changed')
            reader_binding.qualification(reader)
            finished=datetime.now(timezone.utc)
            need(finished>=started and 0<=time.monotonic()-tick<=10 and
                 0<=(finished-instant(at)).total_seconds()<=5,
                 'eligible_whole_read_clock_or_interval_bound')
            result['reader_source_sha256']=READER_SHA;return result
    except (ValueError,OSError,KeyError,TypeError,AttributeError,ImportError,OverflowError,RecursionError,sqlite3.Error) as error:
        # Exact finite source code only, never arbitrary exception text.
        code=str(error) if isinstance(error,ValueError) else None
        reader_failure=reader_binding.failure(error)
        return dict(schema_version=SCHEMA,complete=False,rows=None,stage=stage,
            exception_class=type(error).__name__ if type(error).__name__ in EXCEPTIONS else 'OTHER',first_failure_preserved=True,
            predicate=code if code in PREDICATES else 'UNMAPPED',reader_first_failure=reader_failure,
            raw_error_exported=False,historical_charge_released=False,
            full_external_pending_coverage=False,new_grant=False,new_claim=False,canonical_write=False,
            execution_eligible=False,automatic_retry=False)

def register_route(api):
    """Source installation entry for Main's normal forward API composition.

    Never called by the author harness. Retains the original node authentication
    and secure bootstrap transport, adds one distinct read-only path and refuses
    duplicate registration. It does not replace original claim/renew/v1 routes.
    """
    prove_api(api)
    need(READER_SHA is not None,'eligible_actual_RUN_reader_source_not_fixed')
    for name in ('auth_required','require_node_auth','require_secure_bootstrap_transport'):
        api_function(api,read_API_source(api.__file__),name)
    need(not any(getattr(route,'path',None)==PATH for route in api.app.routes),
         'eligible_original_API_route_already_present')
    original_auth_dependency=api.canonical_d_inventory.__defaults__[0]
    params=sys.modules.get('fastapi.params')
    need(params is not None and type(original_auth_dependency) is vars(params).get('Depends') and
         original_auth_dependency.dependency is api.auth_required and original_auth_dependency.use_cache is True,
         'eligible_original_node_route_auth_dependency_changed')
    def endpoint(body:api.DTaskInventoryRequest,request:api.Request,
                 auth:dict=original_auth_dependency):
        prove_api(api)
        for name in ('auth_required','require_node_auth','require_secure_bootstrap_transport'):
            api_function(api,read_API_source(api.__file__),name)
        auth=api.require_node_auth(auth,body.node_id)
        api.require_secure_bootstrap_transport(request,auth)
        need(auth.get('scope')=='node_bound','eligible_node_bound_original_auth_required')
        return read(api,body)
    api.app.add_api_route(PATH,endpoint,methods=['POST'])
    return dict(schema='current_dispatch_route_installed_r8',path=PATH,
        existing_routes_replaced=False,new_grant=False,new_claim=False,canonical_write=False)
