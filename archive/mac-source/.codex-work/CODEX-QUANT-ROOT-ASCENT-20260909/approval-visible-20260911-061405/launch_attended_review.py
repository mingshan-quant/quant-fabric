"""Reuse the unchanged native guard after operator-controlled visible readiness."""
import hashlib
import importlib.util
from pathlib import Path

SOURCE = Path('/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/approval-20260910-055218/launch_attended_review.py')
SOURCE_SHA256 = '69b6bc06069a5b63575d6cafbdd45486d4a36b4cc039c8af3f7985c10d0bee9f'


def main():
    if hashlib.sha256(SOURCE.read_bytes()).hexdigest() != SOURCE_SHA256:
        raise RuntimeError('FROZEN_GUARD_IDENTITY_MISMATCH')
    spec = importlib.util.spec_from_file_location('unchanged_native_guard', SOURCE)
    guard = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(guard)
    guard.A = Path(__file__).resolve().parent
    guard.main()


if __name__ == '__main__':
    main()
