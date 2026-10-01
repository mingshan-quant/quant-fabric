#!/usr/bin/env python3
"""Regression checks for bounded process-start/mtime clock tolerance."""

from daemon_runtime_hash_audit import process_predates_disk


def main() -> int:
    mismatch, delta = process_predates_disk(
        "2026-07-17T06:45:37.180000+00:00",
        "2026-07-17T06:45:37.811764+00:00",
    )
    assert mismatch is False
    assert round(delta or 0, 6) == 0.631764

    mismatch, delta = process_predates_disk(
        "2026-07-17T06:40:00+00:00",
        "2026-07-17T06:45:37+00:00",
    )
    assert mismatch is True
    assert delta == 337.0

    mismatch, delta = process_predates_disk("", "")
    assert mismatch is False
    assert delta is None
    print("DAEMON_RUNTIME_CLOCK_GRACE_PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
