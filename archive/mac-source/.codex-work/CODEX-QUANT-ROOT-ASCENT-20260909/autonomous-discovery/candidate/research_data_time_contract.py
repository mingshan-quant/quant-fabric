"""Explicit UTC boundary semantics for research-data contracts.

The research timerange is half-open, while Binance Vision download dates are
inclusive.  Keeping that conversion here prevents a discovery contract from
asking a downloader for the first day of a sealed OOS window.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any


SCHEMA_VERSION = "research_data_time_boundary_v1"
UTC = "UTC"
TIMERANGE_SEMANTICS = "start_inclusive_end_exclusive_utc_v1"
INCLUSIVE_DATE_SEMANTICS = "inclusive_utc_date_v1"
SIDECAR_WINDOW_SEMANTICS = "start_inclusive_end_exclusive_utc_v1"


def _parse_date(value: Any, *, field: str) -> date:
    raw = str(value or "")
    for fmt in ("%Y%m%d", "%Y-%m-%d"):
        try:
            return datetime.strptime(raw, fmt).date()
        except ValueError:
            continue
    raise ValueError(f"{field}_invalid")


def parse_timerange(value: Any, *, field: str = "timerange") -> tuple[date, date]:
    raw = str(value or "")
    if len(raw) != 17 or raw[8] != "-":
        raise ValueError(f"{field}_invalid")
    start = _parse_date(raw[:8], field=f"{field}_start")
    end = _parse_date(raw[9:], field=f"{field}_end")
    if end <= start:
        raise ValueError(f"{field}_not_increasing")
    return start, end


def inclusive_end_from_timerange(value: Any) -> str:
    """Return the final allowed UTC observation date for a half-open range."""
    _start, end_exclusive = parse_timerange(value)
    return (end_exclusive - timedelta(days=1)).strftime("%Y%m%d")


def exclusive_boundary_after_inclusive_date(value: Any) -> str:
    return (_parse_date(value, field="inclusive_date") + timedelta(days=1)).strftime(
        "%Y%m%d"
    )


def build_time_boundary_contract(
    *, knowledge_cutoff: Any, discovery_timerange: Any, oos_timerange: Any
) -> dict[str, str]:
    cutoff = _parse_date(knowledge_cutoff, field="knowledge_cutoff")
    _discovery_start, discovery_end = parse_timerange(
        discovery_timerange, field="discovery_timerange"
    )
    _oos_start, _oos_end = parse_timerange(oos_timerange, field="oos_timerange")
    if discovery_end > cutoff + timedelta(days=1):
        raise ValueError("discovery_timerange_after_knowledge_cutoff")
    return {
        "schema_version": SCHEMA_VERSION,
        "timezone": UTC,
        "knowledge_cutoff_date_inclusive": cutoff.isoformat(),
        "discovery_timerange": str(discovery_timerange),
        "discovery_timerange_semantics": TIMERANGE_SEMANTICS,
        "historical_range_end_semantics": INCLUSIVE_DATE_SEMANTICS,
        "feature_sidecar_date_window_semantics": SIDECAR_WINDOW_SEMANTICS,
        "oos_timerange": str(oos_timerange),
        "oos_timerange_semantics": TIMERANGE_SEMANTICS,
    }


def data_time_requirements(
    *,
    knowledge_cutoff: Any,
    discovery_timerange: Any,
    oos_timerange: Any,
    informative_timeframes: list[str],
) -> dict[str, Any]:
    discovery_end = inclusive_end_from_timerange(discovery_timerange)
    oos_end = inclusive_end_from_timerange(oos_timerange)
    historical_ranges: dict[str, dict[str, str]] = {
        "1h": {"start_date": "2025-05-15", "end_date": discovery_end},
    }
    oos_historical_ranges: dict[str, dict[str, str]] = {
        "1h": {"start_date": "2025-05-15", "end_date": oos_end},
    }
    if "4h" in informative_timeframes:
        historical_ranges["4h"] = {
            "start_date": "2025-04-15", "end_date": discovery_end,
        }
        oos_historical_ranges["4h"] = {
            "start_date": "2025-04-15", "end_date": oos_end,
        }
    return {
        "historical_ranges": historical_ranges,
        "oos_historical_ranges": oos_historical_ranges,
        "time_boundary_contract": build_time_boundary_contract(
            knowledge_cutoff=knowledge_cutoff,
            discovery_timerange=discovery_timerange,
            oos_timerange=oos_timerange,
        ),
    }


def build_development_time_boundary_contract(*, knowledge_cutoff, discovery_timerange):
    cutoff = _parse_date(knowledge_cutoff, field='knowledge_cutoff')
    _, end = parse_timerange(discovery_timerange, field='discovery_timerange')
    if end > cutoff + timedelta(days=1):
        raise ValueError('discovery_timerange_after_knowledge_cutoff')
    return {'schema_version': 'development_time_boundary_contract_v1', 'timezone': UTC,
            'execution_scope': 'DEVELOPMENT_ONLY', 'allowed_stages': ['discovery'],
            'knowledge_cutoff_date_inclusive': cutoff.isoformat(), 'discovery_timerange': discovery_timerange,
            'discovery_timerange_semantics': TIMERANGE_SEMANTICS,
            'historical_range_end_semantics': INCLUSIVE_DATE_SEMANTICS,
            'feature_sidecar_date_window_semantics': SIDECAR_WINDOW_SEMANTICS}


def validate_research_data_time_contract(payload: dict[str, Any]) -> list[str]:
    """Return fail-closed errors without changing any research inputs."""
    errors: list[str] = []
    requirements = payload.get("data_requirements")
    requirements = requirements if isinstance(requirements, dict) else {}
    cutoff = payload.get("knowledge_cutoff")
    windows = payload.get("windows")
    windows = windows if isinstance(windows, dict) else {}
    discovery_timerange = windows.get("discovery") or payload.get("timerange")
    oos_timerange = windows.get("oos_validation") or payload.get("oos_timerange")
    time_contract = (
        requirements.get("time_boundary_contract")
        if isinstance(requirements.get("time_boundary_contract"), dict)
        else payload.get("time_boundary_contract")
    )
    time_contract = time_contract if isinstance(time_contract, dict) else {}
    historical_ranges = requirements.get("historical_ranges")
    if not isinstance(historical_ranges, dict):
        historical_ranges = payload.get("historical_ranges")
    historical_ranges = historical_ranges if isinstance(historical_ranges, dict) else {}
    sidecars = payload.get("feature_sidecars") or requirements.get("feature_sidecars") or []

    try:
        cutoff_date = _parse_date(cutoff, field="knowledge_cutoff")
        _discovery_start, discovery_end = parse_timerange(
            discovery_timerange, field="discovery_timerange"
        )
        if payload.get('execution_scope') == 'DEVELOPMENT_ONLY':
            if oos_timerange or payload.get('forward_timerange') or set(windows) - {'discovery'}:
                return ['development_only_forbids_other_windows']
            if payload.get('candidate_stage') != 'discovery' or payload.get('research_only') is not True:
                return ['development_only_stage_required']
            expected_contract = build_development_time_boundary_contract(
                knowledge_cutoff=cutoff, discovery_timerange=discovery_timerange)
        else:
            _oos_start, _oos_end = parse_timerange(oos_timerange, field="oos_timerange")
            expected_contract = build_time_boundary_contract(
                knowledge_cutoff=cutoff, discovery_timerange=discovery_timerange, oos_timerange=oos_timerange)
    except ValueError as exc:
        return [str(exc)]

    if time_contract != expected_contract:
        errors.append("time_boundary_contract_missing_or_mismatched")

    discovery_last_observation = discovery_end - timedelta(days=1)
    for timeframe, spec in sorted(historical_ranges.items()):
        if not isinstance(spec, dict):
            errors.append(f"historical_range_invalid:{timeframe}")
            continue
        try:
            start = _parse_date(spec.get("start_date"), field=f"historical_start:{timeframe}")
            end = _parse_date(spec.get("end_date"), field=f"historical_end:{timeframe}")
        except ValueError as exc:
            errors.append(str(exc))
            continue
        if end < start:
            errors.append(f"historical_range_reversed:{timeframe}")
        if end > cutoff_date:
            errors.append(f"historical_range_after_knowledge_cutoff:{timeframe}")
        if end > discovery_last_observation:
            errors.append(f"historical_range_after_discovery_window:{timeframe}")

    for index, sidecar in enumerate(sidecars):
        if not isinstance(sidecar, dict):
            errors.append(f"feature_sidecar_invalid:{index}")
            continue
        if sidecar.get("date_window_semantics") != SIDECAR_WINDOW_SEMANTICS:
            errors.append(f"feature_sidecar_window_semantics_invalid:{index}")
        if str(sidecar.get("knowledge_cutoff") or "") != str(cutoff or ""):
            errors.append(f"feature_sidecar_knowledge_cutoff_mismatch:{index}")
        try:
            start = _parse_date(sidecar.get("start_date"), field=f"sidecar_start:{index}")
            end = _parse_date(sidecar.get("end_date"), field=f"sidecar_end:{index}")
        except ValueError as exc:
            errors.append(str(exc))
            continue
        if end <= start:
            errors.append(f"feature_sidecar_window_reversed:{index}")
        if end > cutoff_date + timedelta(days=1):
            errors.append(f"feature_sidecar_after_knowledge_cutoff:{index}")
        if end > discovery_end:
            errors.append(f"feature_sidecar_after_discovery_window:{index}")
    return errors
