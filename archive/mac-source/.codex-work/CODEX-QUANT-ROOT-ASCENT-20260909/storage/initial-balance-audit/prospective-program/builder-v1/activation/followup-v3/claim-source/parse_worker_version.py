def parse_worker_version(version: str) -> tuple[int, int, int]:
    parts = []
    for raw in str(version or "0.0.0").replace("v", "").split("."):
        try:
            parts.append(int(raw))
        except ValueError:
            parts.append(0)
    while len(parts) < 3:
        parts.append(0)
    return tuple(parts[:3])