#!/usr/bin/env python3
"""Regression test for a terminal generic backfill masking a ready card."""

from __future__ import annotations

from unittest.mock import patch

from observer_candidate_bridge import candidate_is_already_deduplicated_today


def main() -> None:
    generic = {"candidate": "data_backfill_historical", "dedup_key": "terminal-generic"}
    with patch(
        "observer_candidate_bridge.get_bridged_today",
        return_value=({"terminal-generic"}, []),
    ):
        assert candidate_is_already_deduplicated_today(generic)
    with patch(
        "observer_candidate_bridge.get_bridged_today", return_value=(set(), [])
    ):
        assert not candidate_is_already_deduplicated_today(generic)
    assert not candidate_is_already_deduplicated_today({"candidate": "missing-key"})
    print("observer_terminal_generic_dedup_tests=PASS")


if __name__ == "__main__":
    main()
