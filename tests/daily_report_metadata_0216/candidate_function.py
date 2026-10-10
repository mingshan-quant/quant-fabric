def hermes_runtime_version() -> str:
    """Known active source metadata only; no CLI or running-SDK measurement."""
    import stat
    unknown = "UNKNOWN [SOURCE_METADATA]"
    expected = Path("/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/factory-governance-sop219-20261009/hermes-upgrade-candidate/final/hermes-agent")
    if ROOT != Path("/opt/quant-fabric"):
        return unknown
    pointer = ROOT / "06_services/hermes/hermes-agent"
    stamp_path = expected / "install-stamp.json"
    def token(s):
        return (s.st_dev, s.st_ino, s.st_mode, s.st_size, s.st_mtime_ns, s.st_ctime_ns)
    try:
        pointer_before = pointer.lstat()
        if (not stat.S_ISLNK(pointer_before.st_mode) or os.readlink(pointer) != str(expected)
                or pointer.parent.resolve(strict=True) != pointer.parent
                or expected.resolve(strict=True) != expected or not expected.is_dir()):
            return unknown
        fd = os.open(stamp_path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        try:
            before = os.fstat(fd)
            if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1 or not 0 < before.st_size <= 65536:
                return unknown
            with os.fdopen(fd, "rb", closefd=False) as stream:
                raw = stream.read(65537)
            if (len(raw) != before.st_size or token(os.fstat(fd)) != token(before)
                    or token(stamp_path.lstat()) != token(before)):
                return unknown
        finally:
            os.close(fd)
        if hashlib.sha256(raw).hexdigest() != "fa7a6a033db896ed4658eafe5795a2dd752b43e96522e69adda8c0f2829db1a5":
            return unknown
        stamp = json.loads(raw)
        if (type(stamp) is not dict or stamp.get("schemaVersion") != 2
                or stamp.get("commit") != "818c13be1dc4fd28987e1e881a9408224afd4535"
                or stamp.get("baseVersion") != "0.21.6" or stamp.get("displayVersion") != "0.21.6"
                or stamp.get("dirty") is not False or stamp.get("distance") != 0):
            return unknown
        if (token(pointer.lstat()) != token(pointer_before) or os.readlink(pointer) != str(expected)
                or pointer.parent.resolve(strict=True) != pointer.parent
                or expected.resolve(strict=True) != expected or token(stamp_path.lstat()) != token(before)):
            return unknown
        return "v" + stamp["displayVersion"] + " [SOURCE_METADATA]"
    except (OSError, RuntimeError, ValueError):
        return unknown
