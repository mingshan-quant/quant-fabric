def _read_permanent_allowlist() -> set:
    """``command_allowlist`` of the active profile's config as a set (empty on malformed input)."""
    from hermes_cli.config import load_config_readonly
    config = load_config_readonly()
    raw = config.get("command_allowlist")
    legacy = isinstance(raw, str)
    if legacy:
        # Old config-set versions serialized list values as scalar strings.
        import yaml
        try:
            raw = yaml.safe_load(raw)
        except yaml.YAMLError:
            raw = False
    if raw is None and not legacy:
        raw = []
    if not isinstance(raw, list) or any(not isinstance(item, str) for item in raw):
        logger.warning("Ignoring malformed command_allowlist; configure a list of strings.")
        return set()
    if legacy:
        logger.warning("Recovered legacy string command_allowlist; re-save it as a list of strings.")
    return set(raw)


def load_permanent_allowlist() -> set:
    """Load ``command_allowlist`` from config and sync it into the approval state
    so is_approved() honors 'always' choices from previous sessions."""
    try:
        patterns = _read_permanent_allowlist()
        load_permanent(patterns)
        with _lock:
            _permanent_baseline_by_home[_baseline_key()] = set(patterns)
        return patterns
    except Exception as e:
        logger.warning("Failed to load permanent allowlist: %s", e)
        return set()


