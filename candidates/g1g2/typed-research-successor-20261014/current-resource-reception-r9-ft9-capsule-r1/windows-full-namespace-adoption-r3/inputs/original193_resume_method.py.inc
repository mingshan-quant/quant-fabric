    def _resume_interrupted_commit(self) -> dict:
        try:
            state = json.loads(self._active_task_state_path.read_text(encoding="utf-8"))
        except Exception:
            return {"resumed": False, "reason": "no_active_task_state"}
        if state.get("phase") != "COMMITTING":
            return {"resumed": False, "reason": f"phase:{state.get('phase')}"}
        result = state.get("result_record")
        task = state.get("task") if isinstance(state.get("task"), dict) else {}
        if not isinstance(result, dict) or not task.get("task_id"):
            return {"resumed": False, "reason": "commit_payload_missing"}
        response = self.submit_result(
            task["task_id"],
            result.get("status", "failed"),
            result.get("summary", ""),
            result.get("details") or {},
            task=task,
        )
        self.flush_outbox()
        if result.get("supervisor_restart_after_result"):
            self._write_active_task_state(task, "WAITING_SUPERVISOR_RESTART", result_response=response or {})
        elif result.get("restart_after_result"):
            self._write_active_task_state(
                task,
                "WAITING_HANDOFF",
                activation_pending=bool(result.get("activation_pending")),
                result_response=response or {},
            )
        elif not self._release_local_task_after_commit(task):
            self._write_active_task_state(task, "RESULT_QUEUED", result_response=response or {})
        return {"resumed": True, "task_id": task["task_id"], "response": response or {}}
