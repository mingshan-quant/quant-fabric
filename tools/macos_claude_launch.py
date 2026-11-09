"""Owner-authorized launchd entry points; Claude never updates the checkout itself."""
import argparse
from datetime import datetime
from zoneinfo import ZoneInfo
import json
import os
from pathlib import Path
import selectors
import signal
import subprocess

LOG_LIMIT = 5_000_000  # each stream; at most about 10 MB per service


def append_tail(path, data, limit=LOG_LIMIT):
    with path.open("a+b") as stream:
        stream.write(data)
        if stream.tell() > limit:
            stream.seek(-limit, os.SEEK_END)
            tail = stream.read(limit)
            stream.seek(0)
            stream.truncate()
            stream.write(tail)


def bounded_process(argv, logs):
    for path in logs:
        append_tail(path, b"")
    child = subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    previous = {}
    for sig in (signal.SIGTERM, signal.SIGINT):
        previous[sig] = signal.signal(sig, lambda signum, frame: child.send_signal(signum))
    try:
        with selectors.DefaultSelector() as selector:
            for stream, path in zip((child.stdout, child.stderr), logs):
                selector.register(stream, selectors.EVENT_READ, path)
            while selector.get_map():
                for key, _ in selector.select():
                    chunk = os.read(key.fd, 65536)
                    if chunk:
                        append_tail(key.data, chunk)
                    else:
                        selector.unregister(key.fileobj)
                        key.fileobj.close()
        return child.wait()
    finally:
        for sig, handler in previous.items():
            signal.signal(sig, handler)


def fast_forward(root):
    git = ["/usr/bin/git", "-C", str(root), "-c", "core.hooksPath=/dev/null",
           "-c", "core.fsmonitor=false"]
    if subprocess.check_output(git + ["branch", "--show-current"]).strip() != b"main":
        raise RuntimeError("field checkout is not main")
    if subprocess.check_output(git + ["status", "--porcelain", "--untracked-files=no"]):
        raise RuntimeError("field checkout has tracked changes")
    subprocess.run(git + ["fetch", "--no-tags", "origin", "main"], check=True, timeout=120)
    subprocess.run(git + ["merge", "--ff-only", "origin/main"], check=True, timeout=30)
    # This checkout is read-only to Claude; the next Main launcher may unlink files.
    for name in subprocess.check_output(git + ["ls-files", "-z"]).split(b"\0"):
        if name:
            path = root / os.fsdecode(name)
            if not path.is_symlink():
                path.chmod(0o555 if path.stat().st_mode & 0o111 else 0o444)


def field_command(claude, root, settings, read_directories=()):
    value = json.loads(settings.read_text())
    day = datetime.now(ZoneInfo("Asia/Tokyo")).strftime("%Y%m%d")
    value["permissions"]["allow"] = [rule.replace("daily_report_*.md", "daily_report_" + day + ".md")
        .replace("operating_daily/*/delivery.json", "operating_daily/qf-daily-" + day + "-bj0600/delivery.json")
        for rule in value["permissions"]["allow"]]
    session_settings = json.dumps(value, ensure_ascii=False)
    command = [claude, "-p", (root / "docs/CLAUDE_FIELD_CHECK.md").read_text(),
            "--model", "claude-sonnet-5-5", "--effort", "medium",
            "--tools", "Bash,Read,Glob,Grep", "--allowedTools",
            *value["permissions"]["allow"], "--restricted", "--settings", session_settings,
            "--append-system-prompt", "本机工具接入白名单（事实数据，不增加职责）：\n" + session_settings
            + "\n每个Bash调用只用一条白名单命令。最近评论用issue view含--json comments --jq的命令，队列用api含--jq的命令；完整读取其输出。",
            "--strict-mcp-config", "--mcp-config", '{"mcpServers":{}}',
            "--no-chrome", "--permission-mode", "dontAsk", "--permission-prompts", "none",
            "--no-session-persistence", "--output-format", "json"]
    if read_directories:
        command += ["--add-dir", *map(str, read_directories)]
    return command


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("remote-control", "field-check"))
    parser.add_argument("--claude", required=True)
    parser.add_argument("--project", type=Path, required=True)
    parser.add_argument("--logs", type=Path, required=True)
    parser.add_argument("--settings", type=Path)
    parser.add_argument("--evidence", type=Path)
    args = parser.parse_args()
    os.chdir(args.project)
    if args.mode == "field-check":
        fast_forward(args.project)
        command = field_command(args.claude, args.project, args.settings,
            (args.evidence, args.logs, Path.home() / "Library/LaunchAgents",
             Path.home() / ".local/state/quant-fabric/backups/research01"))
    else:
        command = [args.claude, "remote-control", "--name", "Mac mini Claude·独立审计",
                   "--spawn", "same-dir", "--permission-mode", "default"]
    prefix = "quant-fabric-claude-" + args.mode
    logs = [args.logs / (prefix + "." + stream + ".log") for stream in ("stdout", "stderr")]
    return bounded_process(command, logs)


if __name__ == "__main__":
    raise SystemExit(main())
