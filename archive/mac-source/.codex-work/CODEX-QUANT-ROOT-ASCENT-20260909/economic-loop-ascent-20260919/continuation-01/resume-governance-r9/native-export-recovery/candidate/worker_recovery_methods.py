class RecoveryMethods:
    def _execute_normal_run_source_recovery(self, task_id, params, task=None):
        from qf_normal_run_source_recovery import (
            CAPSULE_TYPE, recover_sources, require, validate_request,
        )
        context = getattr(self, "_current_claim_context", None)
        try:
            require(isinstance(task, dict) and isinstance(context, dict)
                    and task.get("task_type") == "freqtrade_original_export_recovery"
                    and task.get("task_id") == task_id == context.get("task_id")
                    and self.config.get("current_task") == task_id
                    and task.get("params") == params, "active_task_context")
            for key in ("claim_id", "lease_token", "worker_generation"):
                value = context.get(key)
                require(isinstance(value, str) and bool(value.strip())
                        and value == task.get(key), "active_claim_context")
            require(context["worker_generation"] == self._runtime_instance_id,
                    "current_generation")
            claim = {key: context[key] for key in
                     ("task_id", "claim_id", "worker_generation")}
            validate_request(params, self.node_id, claim)
        except (ValueError, KeyError, TypeError) as exc:
            code = str(exc) if str(exc).startswith("normal_source_recovery:") else "recovery_invalid_envelope"
            return {"status": "failed", "task_id": task_id, "node_id": self.node_id,
                    "summary": code, "evidence_count": 0,
                    "details": {"failure_reason": code, "engine_started": False,
                                "economic_rerun": False, "recovery_read_started": False}}
        try:
            evidence, capsule = recover_sources(
                params, node_id=self.node_id, maintenance_claim=claim,
                results_root=self._freqtrade_layout({})["backtest_results_path"],
                evidence_root=self.evidence_dir,
            )
            evidence.update(status_ok=True, result_status="success")
            if capsule is not None:
                path = self.evidence_dir / ("native_source_recovery_" + evidence["source_pins"]["capsule"] + ".zip")
                temporary = path.with_name(path.name + "." + uuid.uuid4().hex + ".partial")
                try:
                    with temporary.open("xb") as handle:
                        handle.write(capsule)
                        handle.flush()
                        os.fsync(handle.fileno())
                    os.replace(temporary, path)
                finally:
                    temporary.unlink(missing_ok=True)
                upload = self.upload_evidence(task_id, str(path), CAPSULE_TYPE)
                evidence["source_capsule_upload"] = upload
                if not self._original_export_recovery_upload_ok(upload):
                    evidence.update(status_ok=False, result_status="partial",
                                    failure_reason="source_capsule_current_claim_receipt_missing")
        except Exception as exc:
            # Bound errors to diagnostic classes, never arbitrary exception text.
            code = str(exc) if isinstance(exc, ValueError) and str(exc).startswith("normal_source_recovery:") else "source_recovery_" + type(exc).__name__
            evidence = {"schema_version": "normal_run_source_recovery_evidence_v2",
                        "status_ok": False, "result_status": "failed",
                        "failure_reason": code, "maintenance_claim": claim}
        evidence.update(engine_started=False, economic_rerun=False, model_called=False,
                        no_trading_started=True, external_fetch_allowed=False)
        result = self._finalize_light_evidence(task_id, "freqtrade_original_export_recovery", evidence)
        if not self._original_export_recovery_upload_ok(result.get("upload")):
            result["status"] = "partial" if result["status"] == "success" else result["status"]
            evidence.update(status_ok=False, result_status=result["status"],
                            failure_reason="source_receipt_current_claim_receipt_missing")
            self._safe_write_json(Path(result["evidence_file"]), evidence)
        return result
