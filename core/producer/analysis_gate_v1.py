"""Strategy packaging requires original, successful analyses of the frozen input.

L1 lightweight results may remain UNKNOWN. Zero process exit alone is not PASS:
lookahead CSV must contain the requested strategy and no bias; recursive output
must report no variance and no indicator lookahead, with no variance table.
Ambiguous engine output fails closed and preserves the original evidence.
"""
import csv
import re
from copy import deepcopy
from pathlib import Path
import supply_core as S


class AnalysisEvidenceRequired(ValueError):
    """Preserve the unsigned result while scheduling other research.

    This wait is terminal only for the research plan, never evidence of PASS,
    delivery, or L4 qualification. A validated analysis helper must explicitly
    make the original job RESULT_READY again; this consumer never retries it.
    """


def _canonical_argv(root, item, tag, config_path, config, strategy, timerange):
    """Exact FT2026.9 run_analyses template, with no parser aliases/overrides."""
    common = ["--config", str(config_path), "--datadir", config["datadir"],
              "--userdir", str(Path(root)/"items"/item/"user_data"),
              "--strategy-path", str(Path(root)/"strategies"), "--strategy", strategy,
              "--timeframe", "1h", "--timerange", timerange]
    args = ["-m", "freqtrade", tag + "-analysis"] + common
    if tag == "lookahead":
        args += ["--lookahead-analysis-exportfilename", str(Path(root)/"items"/item/"lookahead.csv")]
    return args


def _original(root, item, tag, run, frozen, attempt):
    directory = Path(root) / "items" / item
    receipt = S.load(directory / (tag + ".execution.json"), {})
    if type(receipt) is not dict:
        raise ValueError("analysis_execution_evidence_required:" + tag)
    invocation = receipt.get("invocation", {})
    if type(invocation) is not dict:
        raise ValueError("analysis_execution_evidence_required:" + tag)
    argv = invocation.get("argv", [])
    if (type(run) is not dict or type(invocation) is not dict or type(argv) is not list
            or receipt.get("status") != "EXITED" or receipt.get("result") != run
            or S.digest(invocation) != receipt.get("binding")
            or run.get("invocation_binding") != receipt.get("binding")
            or invocation.get("input_binding") != frozen
            or invocation.get("attempt_id") != attempt or run.get("attempt_id") != attempt
            or argv[:3] != ["-m", "freqtrade", tag + "-analysis"]
            or run.get("exit_code") != 0 or run.get("timed_out") or run.get("resource_stop")):
        raise ValueError("analysis_execution_evidence_required:" + tag)
    logs = []
    for stream in ("stdout", "stderr"):
        path = directory / (tag + "." + stream + ".txt")
        if (path.is_symlink() or not path.is_file() or path.stat().st_size > 8 * 1024**2
                or str(path) != run.get(stream + "_path")
                or S.file_hash(path) != run.get(stream + "_sha256")):
            raise ValueError("analysis_log_original_required:" + tag)
        logs.append(path.read_text(encoding="utf-8", errors="strict"))
    return argv, "\n".join(logs)


def require_pass(root, result):
    try:
        return _require_pass(root, result)
    except AnalysisEvidenceRequired:
        raise
    except (ValueError, KeyError, TypeError, OSError, csv.Error, UnicodeError) as exc:
        raise AnalysisEvidenceRequired(str(exc)[:160] or type(exc).__name__) from exc


def _require_pass(root, result):
    if type(result) is not dict:
        raise AnalysisEvidenceRequired("analysis_result_identity_required")
    result = deepcopy(result)
    item = result.get("item")
    if type(item) is not str or not re.fullmatch(r"[1-9][0-9]{0,11}", item):
        raise ValueError("analysis_item_identity_required")
    attempt = result.get("attempt_id")
    if type(attempt) is not str or not re.fullmatch(r"(?:[0-9a-f]{32}|[0-9a-f]{64})", attempt):
        raise ValueError("analysis_attempt_identity_required")
    frozen = result.get("input_binding")
    sidecar_path = Path(root)/"items"/item/"strategy_analysis.json"
    if sidecar_path.exists():
        sidecar = S.load(sidecar_path)
        if (sidecar_path.is_symlink() or type(sidecar) is not dict
                or sidecar.get("schema_version") != 1
                or sidecar.get("research_result_sha256") != S.file_hash(Path(root)/"items"/item/"result.json")
                or sidecar.get("input_binding") != frozen
                or sidecar.get("candidate_hash") != result.get("candidate_hash")
                or sidecar.get("attempt_id") != result.get("attempt_id")):
            raise ValueError("strategy_analysis_original_binding")
        for tag in ("lookahead", "recursive"):
            result[tag] = sidecar.get(tag, {})
    strategy, timerange = result["strategy_class"], result["timerange"]
    if type(frozen) is not dict:
        raise ValueError("analysis_frozen_input_required")
    for tag in ("lookahead", "recursive"):
        argv, output = _original(root, item, tag, result.get(tag, {}), frozen, result.get("attempt_id"))
        # Only the fixed constructor's positional config token is inspected;
        # the entire argv must then equal its canonical output. Extra config,
        # strategy/data aliases, equals forms and parser abbreviations all fail.
        try:
            config_path = Path(argv[4])
            config = S.load(config_path)
        except (IndexError, TypeError, OSError):
            raise ValueError("analysis_config_data_required:" + tag) from None
        if (not config_path.is_absolute() or config_path.is_symlink()
                or S.file_hash(config_path) != frozen.get("config_sha256")
                or type(config) is not dict or type(config.get("datadir")) is not str
                or config.get("timeframe", "1h") != "1h"):
            raise ValueError("analysis_config_data_binding:" + tag)
        if argv != _canonical_argv(root, item, tag, config_path, config, strategy, timerange):
            raise ValueError("analysis_canonical_argv_required:" + tag)
        if tag == "lookahead":
            path = Path(root)/"items"/item/"lookahead.csv"
            if path.is_symlink() or not path.is_file() or path.stat().st_size > 50000:
                raise ValueError("lookahead_csv_required")
            if argv.count("--lookahead-analysis-exportfilename") != 1 or argv[argv.index("--lookahead-analysis-exportfilename") + 1] != str(path):
                raise ValueError("lookahead_csv_binding")
            # CSV is an artifact of this exact stage, not a cached adjacent file.
            expected = next((r for r in result[tag].get("artifacts", []) if r["path"] == str(path)), None)
            if not expected or S.file_hash(path) != expected["sha256"]:
                raise ValueError("lookahead_csv_original_required")
            with path.open(newline="", encoding="utf-8") as handle:
                rows = list(csv.DictReader(handle))
            if (len(rows) != 1 or rows[0].get("strategy") != strategy
                    or rows[0].get("has_bias") != "False"
                    or int(rows[0].get("total_signals", "0")) <= 0
                    or rows[0].get("biased_entry_signals") != "0"
                    or rows[0].get("biased_exit_signals") != "0"
                    or rows[0].get("biased_indicators") not in ("", None)):
                raise ValueError("lookahead_not_passed")
        elif ("No variance on indicator(s) found due to recursive formula." not in output
                or "No lookahead bias on indicators found." not in output
                or "Recursive Analysis" in output or "=> found lookahead in indicator" in output):
            raise ValueError("recursive_not_passed_or_unknown")
    return {"lookahead": "PASS", "recursive": "PASS", "input_binding": frozen,
            "sidecar_sha256": S.file_hash(sidecar_path) if sidecar_path.exists() else None}
