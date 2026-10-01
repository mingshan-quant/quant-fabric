def require_secure_bootstrap_transport(request: Request, auth: dict) -> None:
    """A bootstrap bearer may never traverse the plaintext worker backend."""
    if auth.get("scope") == "bootstrap_shared" and request.url.scheme.lower() != "https":
        raise HTTPException(
            status_code=426,
            detail="Bootstrap credential requires pinned HTTPS transport",
        )