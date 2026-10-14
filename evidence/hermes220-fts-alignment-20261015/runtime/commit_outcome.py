"""Carry alignment transaction outcome across CLI cleanup and output failures."""
import json
import os
import sys

class Outcome:
    def __init__(self):
        self.started = False
        self.commit_attempted = False
        self.committed = False
        self.rollback_confirmed = False
        self.receipt = None
        self.errors = []
    def core_phase(self, name):
        if name == "after_begin":
            self.started = True
        elif name == "commit_attempt":
            self.commit_attempted = True
        elif name == "commit_returned":
            self.commit_attempted = self.committed = True
        elif name == "rollback_confirmed":
            self.rollback_confirmed = True
    def error(self, phase, error):
        self.errors.append({"phase": phase, "error_type": type(error).__name__,
                            "actual_error": str(error)[:1024]})
    def cleanup(self, db, release):
        if db is None:
            return
        def step(name, operation):
            try:
                operation()
            except BaseException as error:
                self.error(name, error)
        step("cleanup_progress_handler", lambda: db.set_progress_handler(None, 0))
        def rollback():
            if db.in_transaction:
                if self.committed:
                    raise RuntimeError("KNOWN_COMMIT_UNEXPECTED_LATER_TRANSACTION_NOT_ROLLED_BACK")
                db.rollback()
                if db.in_transaction:
                    raise RuntimeError("CLEANUP_ROLLBACK_NOT_CONFIRMED")
                self.core_phase("rollback_confirmed")
        step("cleanup_rollback", rollback)
        step("cleanup_OFD_release", release)
        step("cleanup_DB_close", db.close)
    def document(self, failed=False, include_receipt=True):
        failed = failed or bool(self.errors)
        if self.committed:
            state = "ALREADY_COMMITTED_NOT_ADOPTED" if failed else "BASE_FTS_TRANSACTION_COMMITTED_NOT_ADOPTION"
        elif self.commit_attempted:
            state = "COMMIT_OUTCOME_UNKNOWN_NOT_ADOPTED"
        elif self.rollback_confirmed:
            state = "PRECOMMIT_ROLLBACK_CONFIRMED_NOT_ADOPTED"
        else:
            state = "NO_ALIGNMENT_COMMIT_KNOWN_REFUSED_NOT_ADOPTED"
        result = {"state": state, "alignment_transaction_started": self.started,
                  "commit_attempted": self.commit_attempted, "known_committed": self.committed,
                  "rollback_call_confirmed": self.rollback_confirmed,
                  "precommit_rollback_confirmed": self.rollback_confirmed and not self.commit_attempted,
                  "errors": self.errors, "retry_allowed": False, "production_adopted": False,
                  "acceptance_signed": False, "current_DB_WAL_rewind_allowed": False}
        if include_receipt and self.receipt is not None:
            result["transaction_receipt"] = self.receipt
        return result
    def emergency_bytes(self):
        result = self.document(failed=True, include_receipt=False)
        if not self.committed and not self.rollback_confirmed:
            result["state"] = "COMMIT_OUTCOME_UNKNOWN_NOT_ADOPTED" if self.commit_attempted else "TERMINATED_OUTCOME_UNKNOWN_NOT_ADOPTED"
        result["event"] = "watchdog190s_exit124"
        return (json.dumps(result) + "\n").encode()

def run_cli(operation, outcome, stdout=None, stderr=None, low_write=os.write):
    stdout = sys.stdout if stdout is None else stdout
    stderr = sys.stderr if stderr is None else stderr
    try:
        operation(outcome)
    except BaseException as error:
        outcome.error("operation", error)
    target = stderr if outcome.errors else stdout
    try:
        target.write(json.dumps(outcome.document()) + "\n")
        target.flush()
    except BaseException as error:
        outcome.error("receipt_output", error)
        try:
            stderr.write(json.dumps(outcome.document(failed=True, include_receipt=False)) + "\n")
            stderr.flush()
        except BaseException as fallback_error:
            outcome.error("receipt_stderr_fallback", fallback_error)
            try:
                low_write(2, (json.dumps(outcome.document(failed=True, include_receipt=False)) + "\n").encode())
            except BaseException as terminal_error:
                outcome.error("receipt_all_channels_unavailable", terminal_error)
    return 0 if outcome.committed and not outcome.errors else 2
