#!/usr/bin/env python3
"""Install only the exact authorized user LaunchAgent and new vault entry."""
import json
import os
from pathlib import Path
import plistlib
import subprocess

from mac_handoff_pull import HERE, LABEL, initialize
from publication_contract import atomic_write, ContractError

PLIST = Path("/Users/dengmingshan/Library/LaunchAgents") / (LABEL + ".plist")


def configuration(legacy=False, inline_watchdog=False):
    script = str(HERE / "mac_handoff_pull.py")
    watchdog = ("import os,sys,_thread,time; "
                "_thread.start_new_thread(lambda: (time.sleep(80), os._exit(124)), ()); "
                "sys.path.insert(0,os.path.dirname(sys.argv[1])); sys.argv=sys.argv[1:]; "
                "exec(compile(open(sys.argv[0],encoding='utf-8').read(),sys.argv[0],'exec'),"
                "{'__name__':'__main__','__file__':sys.argv[0]})")
    process_watchdog = ("use POSIX (); my $p=fork(); defined($p) or exit 125; "
                        "if (!$p) { POSIX::setpgid(0,0)==0 or exit 125; exec @ARGV; exit 127; } "
                        "$SIG{ALRM}=sub { kill 9,-$p; waitpid($p,0); exit 124; }; "
                        "alarm 80; waitpid($p,0); alarm 0; "
                        "exit (($? & 127) ? 128+($? & 127) : $? >> 8);")
    if legacy:
        arguments = ["/opt/homebrew/bin/python3", "-B", script]
    elif inline_watchdog:
        arguments = ["/opt/homebrew/bin/python3", "-B", "-c", watchdog, script]
    else:
        arguments = ["/usr/bin/perl", "-e", process_watchdog, "--", "/opt/homebrew/bin/python3", "-B", script]
    return {"Label": LABEL,
            "ProgramArguments": arguments,
            "WorkingDirectory": str(HERE), "RunAtLoad": True, "StartInterval": 900,
            "ThrottleInterval": 60, "ProcessType": "Background", "Nice": 10,
            "LowPriorityIO": True, "StandardOutPath": "/dev/null", "StandardErrorPath": "/dev/null",
            "EnvironmentVariables": {"PYTHONDONTWRITEBYTECODE": "1"}}


def main():
    if os.getuid() != 501 or not PLIST.parent.is_dir():
        raise ContractError("MAC_USER_IDENTITY_MISMATCH")
    config = configuration()
    existing = plistlib.loads(PLIST.read_bytes()) if PLIST.exists() else None
    if existing is not None and existing not in (config, configuration(legacy=True), configuration(inline_watchdog=True)):
        raise ContractError("EXISTING_LAUNCHAGENT_CONFLICT")
    result = initialize()
    domain = "gui/" + str(os.getuid())
    if existing is not None and existing != config:
        subprocess.run(["/bin/launchctl", "bootout", domain + "/" + LABEL],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=15)
    if existing != config:
        atomic_write(PLIST, plistlib.dumps(config, sort_keys=True))
    loaded = subprocess.run(["/bin/launchctl", "print", domain + "/" + LABEL],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if loaded.returncode:
        proc = subprocess.run(["/bin/launchctl", "bootstrap", domain, str(PLIST)],
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=15)
        if proc.returncode:
            raise ContractError("LAUNCHAGENT_BOOTSTRAP_FAILED")
    print(json.dumps({"entry": result, "label": LABEL, "plist": str(PLIST),
                      "interval_seconds": 900, "watchdog_seconds": 80, "bootstrap": "LOADED"}))


if __name__ == "__main__":
    main()
