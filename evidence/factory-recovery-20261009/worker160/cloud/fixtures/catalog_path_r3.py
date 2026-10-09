def catalog_path(value):
    """Only the local installed OS-component store; no task-supplied path."""
    need(isinstance(value, str) and len(value) < 260 and "\x00" not in value,
         "catalog_path_rejected")
    parent = CATALOG_ROOT + "\\{" + CATALOG_SUBSYSTEM + "}"
    p = PureWindowsPath(value)
    need(str(p) == value and str(p.parent).casefold() == parent.casefold()
         and re.fullmatch(r"[A-Za-z0-9_-][A-Za-z0-9_.-]{0,123}\.cat", p.name, re.I)
         and ".." not in p.name, "catalog_path_rejected")
    return value
