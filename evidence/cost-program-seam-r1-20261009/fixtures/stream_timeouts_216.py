def _stream_timeouts(self) -> tuple[float, float, float]:
    """``(write, read, connect/pool)`` socket timeouts. Per-provider
    ``request_timeout_seconds`` wins over HERMES_API_TIMEOUT (1800s) and
    HERMES_STREAM_READ_TIMEOUT (120s); connect/pool cover the handshake, not
    inference: 30s, or capped at 60s when configured."""
    cfg = get_provider_request_timeout(self.agent.provider, self.agent.model)
    base = cfg if cfg is not None else env_float("HERMES_API_TIMEOUT", 1800.0)
    if cfg is not None:
        return base, cfg, min(base, 60.0)
    read = env_float("HERMES_STREAM_READ_TIMEOUT", 120.0)
    stale = self._stream_stale_timeout
    if read == 120.0 and self.agent.base_url and is_local_endpoint(self.agent.base_url):
        read = base  # local providers prefill for minutes
        logger.debug("Local provider detected (%s) — stream read timeout raised to %.0fs", self.agent.base_url, read)
    elif read == 120.0 and stale is not None and stale != float("inf") and stale > read:
        # Reasoning models pause mid-stream for minutes; the stale detector
        # tolerates that, so the raw read timeout must not fire first.
        read = stale
        logger.debug("Cloud reasoning stream — read timeout raised to %.0fs to match stale-stream detector", read)
    return base, read, 30.0
