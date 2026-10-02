#!/usr/bin/env python3
"""Prepare a repository-specific Hub key; never enroll it or print private bytes."""
import argparse
import base64
import binascii
import ipaddress
import json
import os
from pathlib import Path
import re
import stat
import subprocess

HOST_KEY = '[ssh.github.com]:443 ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIOMqqnkVzrm0SdG6UOoqKLsabgH5C9okWi0dh2l9GKJl\n'


def regular_file_exists(path, error):
    try:
        mode = path.lstat().st_mode
    except FileNotFoundError:
        return False
    if not stat.S_ISREG(mode):
        raise ValueError(error)
    return True


def valid_host(host):
    if host.startswith('|'):
        parts = host.split('|')
        try:
            return (len(parts) == 4 and parts[:2] == ['', '1'] and
                    all(len(base64.b64decode(value, validate=True)) == 20
                        for value in parts[2:]))
        except (ValueError, binascii.Error):
            return False
    if host.startswith('['):
        match = re.fullmatch(r'\[([A-Za-z0-9_.:-]+)\]:([0-9]{1,5})', host)
        return bool(match and valid_host(match[1]) and 0 < int(match[2]) <= 65535)
    if ':' in host or re.fullmatch(r'[0-9]+(?:\.[0-9]+){3}', host):
        try:
            ipaddress.ip_address(host)
            return True
        except ValueError:
            return False
    return (0 < len(host) <= 253 and
            all(re.fullmatch(r'[A-Za-z0-9_](?:[A-Za-z0-9_-]{0,61}[A-Za-z0-9_])?', label)
                for label in host.removesuffix('.').split('.')))


def validate_known_hosts(content):
    pinned_host, key_type, key_value = HOST_KEY.split()
    if any((ord(char) < 32 and char not in '\t\r\n') or ord(char) == 127
           for char in content):
        raise ValueError('HOST_KEY_FILE_CONFLICT')
    has_pin = False
    has_entry = False
    for line in content.splitlines():
        if not line.strip() or line.lstrip().startswith('#'):
            continue
        fields = line.split()
        hosts = fields[0].split(',')
        if (len(fields) < 3 or fields[1:3] != [key_type, key_value] or
                any(not valid_host(host) for host in hosts) or
                (len(hosts) > 1 and any(host.startswith('|') for host in hosts))):
            raise ValueError('HOST_KEY_FILE_CONFLICT')
        has_entry = True
        has_pin = has_pin or pinned_host in hosts
    if not has_entry:
        raise ValueError('HOST_KEY_FILE_CONFLICT')
    return has_pin


def prepare(directory):
    directory = Path(directory).absolute()
    if any(path.is_symlink() for path in (directory, *directory.parents)):
        raise ValueError('SYMLINK_PATH')
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    os.chmod(directory, 0o700)
    key = directory / 'quant-fabric-ed25519'
    public_file = key.with_suffix('.pub')
    known = directory / 'github_known_hosts'
    key_exists = regular_file_exists(key, 'INVALID_KEY_FILE')
    public_exists = regular_file_exists(public_file, 'INVALID_PUBLIC_KEY_FILE')
    known_exists = regular_file_exists(known, 'INVALID_HOST_KEY_FILE')
    known_content = None
    if known_exists:
        try:
            known_content = known.read_text(encoding='ascii')
        except UnicodeError:
            raise ValueError('HOST_KEY_FILE_CONFLICT') from None
        has_pin = validate_known_hosts(known_content)
    if not key_exists:
        if public_exists:
            raise ValueError('ORPHAN_PUBLIC_KEY')
        subprocess.run(['ssh-keygen', '-q', '-t', 'ed25519', '-N', '', '-C',
                        'cloud-hub-01 quant-fabric delivery', '-f', str(key)],
                       check=True, timeout=30, stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL)
    if not regular_file_exists(key, 'INVALID_KEY_FILE'):
        raise ValueError('INVALID_KEY_FILE')
    os.chmod(key, 0o600)
    public = subprocess.check_output(['ssh-keygen', '-y', '-f', str(key)], text=True,
                                     timeout=10, stderr=subprocess.DEVNULL,
                                     stdin=subprocess.DEVNULL).strip()
    if public.split()[0] != 'ssh-ed25519':
        raise ValueError('INVALID_KEY_TYPE')
    public_exists = regular_file_exists(public_file, 'INVALID_PUBLIC_KEY_FILE')
    if public_exists and public_file.read_text().split()[:2] != public.split()[:2]:
        raise ValueError('KEY_PAIR_MISMATCH')
    if not public_exists:
        public_file.write_text(public + '\n')
    os.chmod(public_file, 0o600)
    if not known_exists:
        known.write_text(HOST_KEY)
    elif not has_pin:
        # Alias-only files still need the canonical host for strict SSH lookup.
        known.write_text(known_content.rstrip('\n') + '\n' + HOST_KEY)
    os.chmod(known, 0o600)
    return {'key_path': str(key), 'private_bytes_disclosed': False,
            'public_key': public, 'known_hosts_path': str(known),
            'key_fingerprint': subprocess.check_output(['ssh-keygen', '-lf', str(public_file)],
                                                      text=True, timeout=10,
                                                      stderr=subprocess.DEVNULL,
                                                      stdin=subprocess.DEVNULL).strip(),
            'github_enrolled': False}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--directory', default='/opt/quant-fabric/09_configs/github-delivery')
    print(json.dumps(prepare(parser.parse_args().directory), sort_keys=True))
