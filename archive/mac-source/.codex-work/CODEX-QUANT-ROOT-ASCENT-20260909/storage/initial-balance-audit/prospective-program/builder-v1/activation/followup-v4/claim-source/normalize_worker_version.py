def normalize_worker_version(value: str) -> str:
    text = str(value or "").strip()
    return text[1:] if text[:1].lower() == "v" else text