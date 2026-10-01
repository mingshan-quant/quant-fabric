def require_node_auth(auth: dict, node_id: str) -> dict:
    """Bind every worker mutation to its authenticated node identity."""
    if node_id not in WORKER_NODE_IDS:
        raise HTTPException(status_code=403, detail="Unknown worker node")
    scope = str(auth.get("scope") or "")
    if scope in {"node_bound", "node_bound_legacy"}:
        if auth.get("node_id") != node_id:
            raise HTTPException(status_code=403, detail="Credential is bound to another node")
        return auth
    if scope == "bootstrap_shared":
        return auth
    raise HTTPException(
        status_code=403,
        detail="Shared worker bootstrap credential is disabled",
    )