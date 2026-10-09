# Exact declarative parser excerpts; no canary import or execution.
import re, ntpath

class RoutingIdentityError(ValueError):
    pass


def _routing_local_path(value: str) -> str:
    """Only bounded local Windows paths, never UNC/devices/ADS or shell input."""
    if not isinstance(value, str) or len(value) > 1024 or len(re.split(r"[/\\]", value)) > 32:
        raise RoutingIdentityError("LOCAL_ABSOLUTE_PATH_REQUIRED")
    drive, tail = ntpath.splitdrive(value)
    if (not re.fullmatch(r"[A-Za-z]:", drive) or not tail.startswith(("\\", "/"))
            or any(c in value for c in '\x00\r\n"%!*?<>|')
            or ":" in tail or any(x in (".", "..") or x.endswith((" ", "."))
                                  for x in re.split(r"[/\\]", tail) if x)):
        raise RoutingIdentityError("LOCAL_ABSOLUTE_PATH_REQUIRED")
    return ntpath.normpath(value)


def _routing_shim_target(raw: bytes) -> str:
    """Recognize the whole npm Node CMD grammar, never execute the shim."""
    if len(raw) > 8192:
        raise RoutingIdentityError("NPM_SHIM_SIZE_LIMIT")
    try:
        lines = [line.strip() for line in raw.decode("utf-8-sig").splitlines() if line.strip()]
    except UnicodeError:
        raise RoutingIdentityError("NPM_SHIM_ENCODING_UNREVIEWED") from None
    head = ['@echo off', 'goto start', ':find_dp0', 'set dp0=%~dp0', 'exit /b',
            ':start', 'setlocal', 'call :find_dp0', 'if exist "%dp0%\\node.exe" (',
            'set "_prog=%dp0%\\node.exe"', ') else (', 'set "_prog=node"', ')']
    # npm/cmd-shim v6.0.2 places PATHEXT inside ELSE/SETLOCAL. Later
    # templates place it after ENDLOCAL. Recognize only these whole templates.
    branch_head = head[:-1] + ['set pathext=%pathext:;.js;=;%', ')']
    lowered = [line.lower() for line in lines]
    branch_form = len(lines) == 15 and lowered[:-1] == branch_head
    if not branch_form and not (len(lines) == 14 and lowered[:-1] == head):
        raise RoutingIdentityError("NPM_SHIM_GRAMMAR_UNREVIEWED")
    match = re.fullmatch(r'endlocal & goto #_undefined_# 2>nul \|\| title %comspec% & '
                         r'(?:set pathext=%pathext:;.js;=;% & )?"%_prog%" +"%dp0%\\([^"]+)" %\*', lines[-1], re.IGNORECASE)
    if not match:
        raise RoutingIdentityError("NPM_SHIM_GRAMMAR_UNREVIEWED")
    if branch_form and ' & set pathext=' in lowered[-1]:
        raise RoutingIdentityError("NPM_SHIM_MIXED_TEMPLATE_UNREVIEWED")
    target = match.group(1).replace("/", "\\")
    parts = target.split("\\")
    # npm permits a relative target outside a bin directory. Bound that traversal
    # to two explicit ancestors and require a reviewed package/entry below it.
    up = 0
    while parts and parts[0] == "..":
        up += 1
        parts.pop(0)
    if (up > 2 or not parts or len(parts) > 16
            or any(not re.fullmatch(r"[a-zA-Z0-9_@.+-]+", p) or p in (".", "..") for p in parts)
            or [p.lower() for p in parts[-4:]] != ['@deepseek-ai', 'dsh', 'lib', 'bin.js']
            or 'node_modules' not in [p.lower() for p in parts]):
        raise RoutingIdentityError("NPM_SHIM_TARGET_UNREVIEWED")
    return target


def _routing_home_delegate_spec(lines):
    """One declarative home default and one literal delegate; not a CMD interpreter."""
    body = []
    for line in lines:
        if re.match(r"rem[ \t]", line, re.IGNORECASE):
            # Never invoke CMD or the relay. Arrows and expansion-looking text
            # in a REM annotation are data; command chains/continuations fail.
            if any(c in line for c in '&|^'):
                raise RoutingIdentityError("CMD_RELAY_COMMENT_UNREVIEWED")
        else:
            body.append(line)
    if len(body) != 2:
        return None
    home = re.fullmatch(r'if[ \t]+not[ \t]+defined[ \t]+DSH_HOME[ \t]+set[ \t]+(?:"DSH_HOME=([^"\r\n]+)"|DSH_HOME=([^"\r\n]+))', body[0], re.IGNORECASE)
    call = re.fullmatch(r'call[ \t]+"([^"\r\n]+)"[ \t]+%\*', body[1], re.IGNORECASE)
    if not home or not call:
        return None
    values = (home.group(1) or home.group(2), call.group(1))
    if any(any(c in value for c in '\t&|<>^%!;"') for value in values):
        raise RoutingIdentityError("CMD_RELAY_LITERAL_UNREVIEWED")
    home_path, delegate = (_routing_local_path(value) for value in values)
    if ntpath.basename(delegate).lower() != 'dsh.cmd':
        raise RoutingIdentityError("CMD_RELAY_TARGET_UNREVIEWED")
    return {"grammar": "CONDITIONAL_HOME_DSH_RELAY_V1", "home_absolute": home_path,
            "delegate_absolute": delegate}


def _routing_launcher_spec(raw: bytes) -> dict:
    """Whole-file declarative templates; never execute a wrapper or its CALL."""
    try:
        target = _routing_shim_target(raw)
    except RoutingIdentityError:
        pass
    else:
        last_line = [line.strip().lower() for line in raw.decode('utf-8-sig').splitlines() if line.strip()][-1]
        return {"grammar": "NPM_CMD_V1", "entry_relative": target,
                "node_search_strip_js": ' & set pathext=' in last_line}
    if not raw or len(raw) > 8192:
        raise RoutingIdentityError("CMD_LAUNCHER_SIZE_UNREVIEWED")
    # Literal paths must not depend on CMD codepage, expansion or continuation.
    if any(c < 32 and c not in (9, 10, 13) or c > 126 for c in raw):
        raise RoutingIdentityError("CMD_LITERAL_ENCODING_UNREVIEWED")
    text = raw.decode("ascii").replace("\r\n", "\n")
    if "\r" in text:
        raise RoutingIdentityError("CMD_LITERAL_LINE_ENDING_UNREVIEWED")
    lines = [line.strip(" \t") for line in text.split("\n") if line.strip(" \t")]
    if not lines or lines.pop(0).lower() != "@echo off":
        raise RoutingIdentityError("CMD_LAUNCHER_GRAMMAR_UNREVIEWED")
    relay = _routing_home_delegate_spec(lines)
    if relay is not None:
        return relay
    if lines and lines[0].lower() == "setlocal":
        lines.pop(0)
    # Bare EXIT /B preserves status; explicit codes / %ERRORLEVEL% are not this template.
    if lines and lines[-1].lower() == "exit /b":
        lines.pop()
    if len(lines) != 1:
        raise RoutingIdentityError("CMD_LAUNCHER_GRAMMAR_UNREVIEWED")
    call = re.fullmatch(r'"([^"\r\n]+)"[ \t]+"([^"\r\n]+)"[ \t]+%\*', lines[0])
    if not call:
        raise RoutingIdentityError("CMD_LAUNCHER_GRAMMAR_UNREVIEWED")
    paths = call.groups()
    if any(any(c in path for c in "\t&^") for path in paths):
        raise RoutingIdentityError("CMD_LITERAL_PATH_UNREVIEWED")
    node, entry = (_routing_local_path(path) for path in paths)
    if (ntpath.basename(node).lower() != "node.exe" or
            [p.lower() for p in entry.split("\\")[-4:]] != ["@deepseek-ai", "dsh", "lib", "bin.js"]):
        raise RoutingIdentityError("CMD_LITERAL_TARGET_UNREVIEWED")
    return {"grammar": "LITERAL_NODE_DSH_CMD_V1", "node_absolute": node, "entry_absolute": entry}
