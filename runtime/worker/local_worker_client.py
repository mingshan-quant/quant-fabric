#!/usr/bin/env python3
"""
local_worker_client.py V1.1 — 分布式量化协作组 本地 Worker 客户端
===================================================================
V1.1 新增: 负载阀门 · 大模型调用阀门 · 中枢承载阀门 · 自省与自我免疫

功能: 注册 → 心跳(增强) → 领任务 → 执行 → 回传结果+证据 → 自省
依赖: Python 3.8+ (标准库 only)
"""
import sys as _qf_source_cache_sys
_qf_source_cache_sys.dont_write_bytecode = True

import argparse
import base64
import csv
import gzip
import http.client
import io
import json
import logging
from logging.handlers import RotatingFileHandler
import hashlib
import hmac
import math
import ntpath
import os
import platform
import re
import shutil
import signal
import socket
import ssl
import sqlite3
import subprocess
import sys
import threading
import time
import traceback
import uuid
import zipfile
from datetime import datetime, timezone, timedelta
from enum import Enum
from email.utils import parsedate_to_datetime
from pathlib import Path, PureWindowsPath
from typing import Dict, List, Optional, Tuple
from urllib.request import Request, urlopen
from urllib.error import URLError, HTTPError
from urllib.parse import urlparse

# Fixed immutable package-private resource namespace; no task/config-selected path.
_RESOURCE191_RUNTIME = Path(__file__).resolve().parent / "resource191" / "runtime"
if str(_RESOURCE191_RUNTIME) not in sys.path:
    sys.path.insert(0, str(_RESOURCE191_RUNTIME))

# ── Constants ────────────────────────────────────────────
VERSION = '1.1.23.212'
BOOTSTRAP_REGRESSION_MARKER = "v56_n_to_n_plus_1_system_workerhost_proof"
RETRY_BASE_DELAY = 2
RETRY_MAX_DELAY = 120
RETRY_BACKOFF = 2.0
NODE_TOKEN_CONTEXT = "quant-fabric/node-bound-worker-token/v1"


def reliable_memory_gb() -> Tuple[float, float, str]:
    """Return total/available memory in GiB with Windows-safe fallbacks.

    V1.1.21 could report 0.0GB on Windows when psutil was missing or a probe
    returned an unusable value. Treating that as real memory pressure forced
    cooldown, so V1.1.22 only returns zero after all probes fail.
    """
    probes: List[str] = []
    try:
        import psutil  # type: ignore
        m = psutil.virtual_memory()
        total = float(m.total) / (1024 ** 3)
        avail = float(m.available) / (1024 ** 3)
        if total > 0 and avail > 0:
            return total, avail, "psutil.virtual_memory.available"
        probes.append(f"psutil_invalid total={total} available={avail}")
    except Exception as exc:
        probes.append(f"psutil_failed:{exc}")

    if platform.system() == "Windows":
        try:
            import ctypes

            class MEMORYSTATUSEX(ctypes.Structure):
                _fields_ = [
                    ("dwLength", ctypes.c_ulong),
                    ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong),
                    ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong),
                    ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong),
                    ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("sullAvailExtendedVirtual", ctypes.c_ulonglong),
                ]

            status = MEMORYSTATUSEX()
            status.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
            ok = ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status))
            total = float(status.ullTotalPhys) / (1024 ** 3)
            avail = float(status.ullAvailPhys) / (1024 ** 3)
            if ok and total > 0 and avail > 0:
                return total, avail, "kernel32.GlobalMemoryStatusEx"
            probes.append(f"ctypes_invalid ok={ok} total={total} available={avail}")
        except Exception as exc:
            probes.append(f"ctypes_failed:{exc}")

        try:
            ps = (
                "$m = Get-CimInstance Win32_OperatingSystem; "
                "[PSCustomObject]@{Total=$m.TotalVisibleMemorySize; Free=$m.FreePhysicalMemory} | ConvertTo-Json -Compress"
            )
            proc = subprocess.run(
                ["powershell", "-NoProfile", "-Command", ps],
                capture_output=True,
                text=True,
                timeout=10,
            )
            if proc.returncode == 0 and proc.stdout.strip():
                data = json.loads(proc.stdout)
                total = float(data.get("Total", 0)) * 1024 / (1024 ** 3)
                avail = float(data.get("Free", 0)) * 1024 / (1024 ** 3)
                if total > 0 and avail > 0:
                    return total, avail, "powershell.Win32_OperatingSystem"
                probes.append(f"powershell_invalid total={total} available={avail}")
            else:
                probes.append(f"powershell_failed:{proc.stderr[-300:]}")
        except Exception as exc:
            probes.append(f"powershell_exception:{exc}")

    return 0.0, 0.0, "; ".join(probes[-3:])


# ═══════════════════════════════════════════════════════════
#  Helpers
# ═══════════════════════════════════════════════════════════

def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()

def normalize_worker_version(value: str) -> str:
    text = str(value or "").strip()
    return text[1:] if text[:1].lower() == "v" else text

def get_local_ip() -> str:
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.settimeout(1); s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]; s.close(); return ip
    except Exception:
        return "127.0.0.1"

def get_hostname() -> str:
    return socket.gethostname()

def get_system_info() -> dict:
    return {
        "hostname": get_hostname(),
        "os": f"{platform.system()} {platform.release()}",
        "python": platform.python_version(),
        "local_ip": get_local_ip(),
    }

def file_hash(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(8192), b""):
            h.update(chunk)
    return h.hexdigest()


def derive_node_bound_token(master_token: str, node_id: str) -> str:
    message = f"{NODE_TOKEN_CONTEXT}\0{node_id}".encode("utf-8")
    return hmac.new(master_token.encode("utf-8"), message, hashlib.sha256).hexdigest()


def atomic_write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.{uuid.uuid4().hex}.tmp")
    temporary.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    os.replace(str(temporary), str(path))

def _float_or(value, default=0.0) -> float:
    try:
        if value in ("", None, "config"):
            return float(default)
        return float(value)
    except Exception:
        return float(default)

# ═══════════════════════════════════════════════════════════
#  HTTP Client
# ═══════════════════════════════════════════════════════════

class ApiClient:
    def __init__(self, base_url: str, token: str, logger: logging.Logger,
                 default_timeout: int = 15, ca_file: Optional[str] = None):
        self.base_url = base_url.rstrip("/")
        self.token = token
        self.logger = logger
        self.default_timeout = max(3, int(default_timeout or 15))
        self.ca_file = str(ca_file or "")
        self.ssl_context = None
        if self.base_url.lower().startswith("https://"):
            if not self.ca_file or not Path(self.ca_file).is_file():
                raise RuntimeError("HTTPS Hub URL requires a pinned CA file")
            self.ssl_context = ssl.create_default_context(cafile=self.ca_file)

    def open(self, request: Request, timeout: int):
        """Pair the original package consumer with node-bound private delivery.

        Existing node credentials/CA stay in this ApiClient; none is exported to a
        Harness or copied to a transport helper. There is exactly one open attempt.
        """
        import hashlib
        import io
        import math
        import re
        import ssl
        import time
        from urllib.parse import urlsplit
        from urllib.request import Request, HTTPRedirectHandler, HTTPSHandler, ProxyHandler, build_opener

        def refuse(code):
            raise RuntimeError("private_package_" + code)

        def origin(value):
            try:
                value = urlsplit(str(value))
                port = value.port or (443 if value.scheme.lower() == "https" else 80)
            except (TypeError, ValueError):
                refuse("url_invalid")
            if value.username is not None or value.password is not None or not value.hostname:
                refuse("url_credentials_or_host")
            return value, (value.scheme.lower(), value.hostname.lower(), port)

        base, expected = origin(self.base_url)
        actual, received = origin(request.full_url)
        is_package = actual.path.startswith("/api/package/")
        has_auth = any(k.lower() == "authorization" for k, _ in request.header_items())
        if not is_package and not has_auth:
            # Preserve existing unrelated unauthenticated transport behavior.
            return urlopen(request, timeout=timeout, context=self.ssl_context)
        if received != expected or actual.fragment or actual.username is not None or actual.password is not None:
            refuse("origin_or_fragment")
        if type(timeout) not in (int, float) or not math.isfinite(timeout) or timeout <= 0:
            refuse("timeout_invalid")

        class NoCredentialRedirect(HTTPRedirectHandler):
            def redirect_request(self, req, fp, code, msg, headers, newurl):
                refuse("redirect_forbidden")

        context = self.ssl_context
        if expected[0] == "https" and (not isinstance(context, ssl.SSLContext) or context.verify_mode != ssl.CERT_REQUIRED or not context.check_hostname):
            refuse("pinned_CA_required")
        if not is_package:
            # Existing JSON/evidence bearer calls retain their body/headers/status,
            # timeout and original caller retry/lease semantics. Redirects cannot
            # move those credentials to another request/authority.
            opener = build_opener(HTTPSHandler(context=context), NoCredentialRedirect())
            return opener.open(request, timeout=timeout)
        if expected[0] != "https" or base.path not in ("", "/") or actual.query or actual.fragment:
            refuse("HTTPS_origin_required")
        name = actual.path[len("/api/package/"):]
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,179}", name):
            refuse("basename_invalid")
        if name.endswith(".zip"):
            limit = 4 * 1024 * 1024
        elif name.endswith(".json"):
            limit = 1024 * 1024
        elif name == "worker_admin_recovery_v112346.ps1":
            limit = 65536
        else:
            refuse("kind_unsupported")
        if not isinstance(self.token, str) or not 0 < len(self.token) <= 4096 or any(not 33 <= ord(c) <= 126 for c in self.token):
            refuse("node_credential_missing")
        if request.get_method() != "GET" or request.data is not None:
            refuse("GET_only")
        headers = {k:v for k,v in request.header_items() if k.lower() not in {"authorization", "proxy-authorization"}}
        if has_auth and request.get_header("Authorization") != "Bearer " + self.token:
            refuse("credential_override")
        headers.update({"Authorization":"Bearer " + self.token, "Accept-Encoding":"identity", "Cache-Control":"no-cache"})
        private_request = Request(request.full_url, headers=headers, method="GET")
        opener = build_opener(ProxyHandler({}), HTTPSHandler(context=context), NoCredentialRedirect())
        budget = min(float(timeout), 90.0)
        began = time.monotonic()
        with opener.open(private_request, timeout=min(budget, 10.0)) as response:
            if response.status != 200 or response.geturl() != request.full_url:
                refuse("response_or_redirect")
            if response.headers.get("X-QF-Package-Access") != "node-bound-v1":
                refuse("paired_server_required")
            if response.headers.get("Transfer-Encoding") or response.headers.get("Content-Encoding", "identity").lower() not in ("", "identity"):
                refuse("response_encoding")
            length = response.headers.get("Content-Length", "")
            if not re.fullmatch(r"[0-9]{1,10}", length) or not 0 < int(length) <= limit:
                refuse("response_length_bound")
            expected_hash = response.headers.get("X-Content-SHA256", "")
            if not re.fullmatch(r"[0-9a-f]{64}", expected_hash):
                refuse("response_hash_missing")
            cache = response.headers.get("Cache-Control", "").lower()
            vary = {item.strip().lower() for item in response.headers.get("Vary", "").split(",")}
            if "private" not in cache or "no-store" not in cache or "authorization" not in vary:
                refuse("private_cache_contract")
            # HTTPResponse.read(amt) may wait until amt bytes accumulate while a
            # drip-fed socket remains non-idle. read1 performs at most one
            # underlying read; there is no unbounded fallback to read(amt).
            read_once = getattr(response, "read1", None)
            if not callable(read_once):
                refuse("bounded_read1_required")
            chunks = []; size = 0; digest = hashlib.sha256()
            while True:
                if time.monotonic() - began >= budget:
                    refuse("read_time_bound")
                chunk = read_once(min(65536, limit + 1 - size))
                if time.monotonic() - began >= budget:
                    refuse("read_time_bound")
                if not chunk:
                    break
                size += len(chunk)
                if size > limit or size > int(length):
                    refuse("read_byte_bound")
                digest.update(chunk); chunks.append(chunk)
            if size != int(length) or digest.hexdigest() != expected_hash:
                refuse("length_or_hash_mismatch")
            data = b"".join(chunks)
            response_headers = response.headers
        # All package consumers, including metadata bundle callers, see only the
        # already-bounded/verified snapshot; original downstream hash/claim/manifest
        # checks remain necessary and unchanged.
        class VerifiedPackageSnapshot(io.BytesIO):
            status = 200
            headers = response_headers
            def geturl(self):
                return request.full_url
        return VerifiedPackageSnapshot(data)

    def _request(self, method: str, path: str, payload: Optional[dict] = None,
                 headers_extra: Optional[dict] = None, timeout: Optional[int] = None) -> dict:
        url = f"{self.base_url}{path}"
        headers = {"Authorization": f"Bearer {self.token}",
                   "Content-Type": "application/json", "Accept": "application/json"}
        if headers_extra: headers.update(headers_extra)
        data = json.dumps(payload, ensure_ascii=False).encode() if payload else None
        req = Request(url, data=data, headers=headers, method=method)
        effective_timeout = max(3, int(timeout or self.default_timeout))
        try:
            resp = self.open(req, timeout=effective_timeout)
            return json.loads(resp.read().decode()) if resp.status != 204 else {}
        except HTTPError as e:
            body = e.read().decode("utf-8", errors="replace")
            self.logger.warning(f"HTTP {e.code} {path}: {body[:200]}"); raise
        except URLError as e:
            self.logger.warning(f"Connection error {path}: {e.reason}"); raise

    def post(self, path, payload, **kw): return self._request("POST", path, payload=payload, **kw)
    def get(self, path, **kw): return self._request("GET", path, **kw)


# ═══════════════════════════════════════════════════════════
#  负载阀门 (Load Valve)
# ═══════════════════════════════════════════════════════════

class LoadMode(Enum):
    LIGHT = "light"
    MEDIUM = "medium"
    HEAVY = "heavy"
    COOLDOWN = "cooldown"

class LoadValve:
    """四档负载阀门：light / medium / heavy / cooldown"""

    def __init__(self, config: dict, logger: logging.Logger):
        self.config = config
        self.logger = logger
        self.current_mode = LoadMode(config.get("current_mode", "light"))
        self.allow_medium = config.get("allow_medium", True)
        self.allow_heavy = config.get("allow_heavy", "conditional")
        self.memory_class = config.get("memory_class", "16GB_laptop")

        self.round_start_time: Optional[float] = None
        self.round_duration_minutes: float = 0

    def evaluate(self) -> LoadMode:
        """Evaluate load mode. Script light tasks must not be blocked by model cooldown
        or by a stale heavy-round timer; only actual resource pressure can force
        worker-wide cooldown.
        """
        mem_total, mem_avail = self._get_memory()
        cpu_pct = self._get_cpu()
        try:
            disk_free_gb = shutil.disk_usage(Path.cwd()).free / (1024 ** 3)
        except Exception:
            disk_free_gb = 999.0

        mem_floor = float(self.config.get("cooldown_memory_gb", 2.0))
        cpu_ceiling = float(self.config.get("cooldown_cpu_percent", 95.0))
        disk_floor = float(self.config.get("cooldown_disk_free_gb", 2.0))

        if mem_avail < mem_floor:
            self.logger.warning(f"LoadValve: mem_avail={mem_avail:.1f}GB < {mem_floor:.1f}GB -> resource cooldown")
            return LoadMode.COOLDOWN
        if cpu_pct > cpu_ceiling:
            self.logger.warning(f"LoadValve: cpu={cpu_pct:.1f}% > {cpu_ceiling:.1f}% -> resource cooldown")
            return LoadMode.COOLDOWN
        if disk_free_gb < disk_floor:
            self.logger.warning(f"LoadValve: disk_free={disk_free_gb:.1f}GB < {disk_floor:.1f}GB -> resource cooldown")
            return LoadMode.COOLDOWN

        if self.current_mode == LoadMode.COOLDOWN and self.round_duration_minutes < self.config.get("cooldown_minutes", 10):
            return LoadMode.COOLDOWN

        # Do not auto-promote to heavy based only on free memory. Heavy must be
        # a task-level decision from Hub; download-data/min-backtest remain
        # light/medium script work.
        if mem_avail > 8 and self.allow_medium:
            return LoadMode.MEDIUM
        return LoadMode.LIGHT
    def start_round(self, mode: LoadMode):
        self.current_mode = mode
        self.round_start_time = time.time()
        self.round_duration_minutes = 0
        self.logger.info(f"LoadValve: entering {mode.value} mode")

    def tick(self):
        if self.round_start_time:
            self.round_duration_minutes = (time.time() - self.round_start_time) / 60

    def max_round_minutes(self) -> float:
        limits = {LoadMode.LIGHT: 120, LoadMode.MEDIUM: 40, LoadMode.HEAVY: 90, LoadMode.COOLDOWN: 0}
        return limits.get(self.current_mode, 60)

    def rest_minutes(self) -> float:
        rests = {LoadMode.LIGHT: 0, LoadMode.MEDIUM: 10, LoadMode.HEAVY: 30, LoadMode.COOLDOWN: 10}
        return rests.get(self.current_mode, 5)

    def round_exceeded(self) -> bool:
        return self.round_duration_minutes >= self.max_round_minutes()

    def current_task_count(self) -> int:
        return 0 if self.current_mode == LoadMode.COOLDOWN else 1

    def _get_memory(self):
        total, avail, source = reliable_memory_gb()
        if total <= 0 or avail <= 0:
            self.logger.warning(f"LoadValve: memory probe unavailable, not forcing cooldown; source={source}")
        return total, avail

    def _get_cpu(self):
        try:
            import psutil
            return psutil.cpu_percent(interval=0.5)
        except ImportError:
            return 0.0


# ═══════════════════════════════════════════════════════════
#  大模型调用阀门 (Model Call Valve)
# ═══════════════════════════════════════════════════════════

class ModelCallValve:
    """大模型调用阀门 V1.1 — task_driven：按任务价值调用，不设固定上限"""

    # 必须调用大模型的场景（任务驱动，不拦截）
    MUST_CALL_REASONS = [
        "error_attribution",
        "consecutive_failure",
        "strategy_explanation",
        "complex_report",
        "unclassified_problem",
        "self_repair_failed",
        "next_task_decomposition",
        "high_value_summary",
    ]

    # 禁止调用大模型的场景（浪费资源）
    MUST_NOT_CALL_REASONS = [
        "node_register", "heartbeat", "task_claim",
        "evidence_upload", "file_transfer", "simple_log_archive",
        "fixed_format_report", "script_check", "rule_based_status",
    ]

    def __init__(self, config: dict, logger: logging.Logger):
        self.policy = config.get("model_call_policy", "task_driven")
        self.calls_today: List[dict] = []       # 全部调用记录
        self.calls_by_task: Dict[str, List[dict]] = {}  # 按任务分组
        self.call_reasons: List[str] = []       # 当日调用原因汇总
        self.last_call_reason: str = ""
        self.last_call_result_path: str = ""
        self.logger = logger
        self._warning_emitted = False
        self.model_cooldown = False             # 仅模型通道冷却，不影响 worker
        self.model_cooldown_reason: str = ""
        self.model_cooldown_since: str = ""

    def enter_model_cooldown(self, reason: str):
        """仅暂停非必要模型调用，worker 继续执行脚本/规则任务"""
        if not self.model_cooldown:
            self.model_cooldown = True
            self.model_cooldown_reason = reason
            self.model_cooldown_since = now_iso()
            self.logger.warning(f"ModelValve: model_cooldown ACTIVE — reason={reason} (worker continues)")

    def exit_model_cooldown(self):
        if self.model_cooldown:
            self.model_cooldown = False
            self.model_cooldown_reason = ""
            self.model_cooldown_since = ""
            self.logger.info("ModelValve: model_cooldown released — model calls resumed")

    def may_call(self, reason: str) -> bool:
        """判断是否允许调用大模型 — task_driven 模式"""
        if self.policy == "disabled":
            self.logger.debug(f"ModelValve: policy=disabled, blocked: {reason}")
            return False

        # 模型通道冷却中 → 仅放行 MUST_CALL_REASONS
        if self.model_cooldown:
            if reason in self.MUST_CALL_REASONS:
                self.logger.info(f"ModelValve: model_cooldown active but MUST_CALL '{reason}' → allowed")
                return True
            self.logger.debug(f"ModelValve: model_cooldown active, blocked non-essential: {reason}")
            return False

        # 必须调用的场景 → 不阻断
        if reason in self.MUST_CALL_REASONS:
            self.logger.debug(f"ModelValve: must-call reason '{reason}' → allowed")
            return True

        # 禁止调用的场景 → 阻断
        if reason in self.MUST_NOT_CALL_REASONS:
            self.logger.debug(f"ModelValve: must-not-call reason '{reason}' → blocked, use local logic")
            return False

        # 未分类场景 → 首次放行但记录
        if not self._warning_emitted:
            self.logger.info(f"ModelValve: unclassified reason '{reason}' → allowed once, will audit")
        return True

    def record_call(self, reason: str, task_id: str, input_summary: str,
                    output_summary: str, evidence_path: str = ""):
        """记录一次大模型调用，带完整审计"""
        record = {
            "date": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
            "timestamp": now_iso(),
            "task_id": task_id,
            "reason": reason,
            "input_summary": input_summary,
            "output_summary": output_summary,
            "evidence_path": evidence_path,
        }
        self.calls_today.append(record)
        self.call_reasons.append(reason)
        self.last_call_reason = reason
        self.last_call_result_path = evidence_path

        # 按任务分组
        if task_id not in self.calls_by_task:
            self.calls_by_task[task_id] = []
        self.calls_by_task[task_id].append(record)

        self.logger.info(f"ModelValve: call recorded — task={task_id} reason={reason}")

    def calls_for_task(self, task_id: str) -> int:
        """某任务的模型调用次数"""
        return len(self.calls_by_task.get(task_id, []))

    def evidence_from_calls(self, task_id: str) -> int:
        """某任务模型调用中产生了多少证据落地"""
        records = self.calls_by_task.get(task_id, [])
        return sum(1 for r in records if r.get("evidence_path"))

    def detect_idle_calls(self, task_id: str) -> bool:
        """检测是否在空转：调用多但无证据产出"""
        calls = self.calls_for_task(task_id)
        evidence_count = self.evidence_from_calls(task_id)
        if calls >= 3 and evidence_count == 0:
            self.logger.warning(
                f"ModelValve: IDLE DETECTED — {calls} model calls for task {task_id} "
                f"but 0 evidence files produced. Consider script fallback or cooldown."
            )
            return True
        return False

    def daily_summary(self) -> dict:
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        today_calls = [c for c in self.calls_today if c["date"] == today]
        return {
            "total_calls": len(today_calls),
            "model_calls_by_task": {tid: len(recs) for tid, recs in self.calls_by_task.items()},
            "model_call_reasons": list(set(self.call_reasons[-20:])),
            "model_call_last_reason": self.last_call_reason,
            "model_call_last_result_path": self.last_call_result_path,
            "budget_status": "task_driven",  # 不设硬上限
            "calls": today_calls[-10:],
        }


# ═══════════════════════════════════════════════════════════
#  中枢承载阀门 (Hub Backpressure Valve)
# ═══════════════════════════════════════════════════════════

class HubBackpressureValve:
    """中枢承载阀门：匹配云端消化速度，避免无效推送"""

    def __init__(self, config: dict, logger: logging.Logger):
        self.push_policy = config.get("hub_push_policy", "evidence_first")
        self.max_pending_evidence = config.get("max_pending_evidence", 10)
        self.evidence_queue: List[str] = []  # pending evidence file paths
        self.consecutive_push_failures = 0
        self.logger = logger

    def should_push(self) -> bool:
        if self.consecutive_push_failures >= 5:
            self.logger.warning("HubValve: 5 consecutive push failures, pausing push")
            return False
        if len(self.evidence_queue) >= self.max_pending_evidence:
            self.logger.warning(f"HubValve: evidence queue full ({len(self.evidence_queue)}), pausing push")
            return False
        return True

    def enqueue_evidence(self, file_path: str):
        self.evidence_queue.append(file_path)
        self.logger.debug(f"HubValve: enqueued evidence {file_path} (total: {len(self.evidence_queue)})")

    def dequeue_evidence(self):
        if self.evidence_queue:
            return self.evidence_queue.pop(0)
        return None

    def record_success(self):
        self.consecutive_push_failures = 0

    def record_failure(self):
        self.consecutive_push_failures += 1

    @property
    def backlog(self) -> int:
        return len(self.evidence_queue)


# ═══════════════════════════════════════════════════════════
#  自省机制 (Self Reflection)
# ═══════════════════════════════════════════════════════════

class SelfReflection:
    """每轮任务结束后自省"""

    def __init__(self, logger: logging.Logger):
        self.logger = logger
        self.reflection_log: List[dict] = []

    def reflect(self, task_id: str, result: dict, metrics: dict, model_valve=None) -> dict:
        """生成自省报告 — 含模型空转检测"""
        details = result.get("details") or {}
        evidence_generated = (
            result.get("evidence_count", 0) > 0
            or bool(result.get("evidence_file") or result.get("evidence_id"))
            or bool(details.get("evidence_file") or details.get("evidence_id"))
        )
        cpu_ok = metrics.get("cpu_pct", 100) < 85
        memory_ok = metrics.get("mem_avail_gb", 0) > 3
        task_model_calls = metrics.get("model_calls_this_task", 0)
        hub_pressure = metrics.get("hub_push_failures", 0) > 3

        # 检测模型空转：调用多但无证据产出
        idle_detected = False
        if model_valve and task_model_calls >= 3:
            idle_detected = model_valve.detect_idle_calls(task_id)

        # 检测无效调用：调用存在但本次任务无证据
        model_calls_without_evidence = task_model_calls > 0 and not evidence_generated

        next_action = "continue"
        issues = []

        if not evidence_generated:
            issues.append("no_evidence_generated")
            if model_calls_without_evidence:
                issues.append("model_calls_without_evidence")

        if idle_detected:
            issues.append("model_idle_loop")
            next_action = "model_cooldown"

        if model_calls_without_evidence and not idle_detected:
            issues.append("ineffective_model_usage")
            if next_action == "continue":
                next_action = "degrade"

        if not cpu_ok or not memory_ok:
            issues.append("resource_pressure")
            if next_action == "continue" or next_action == "model_cooldown":
                next_action = "degrade"

        if hub_pressure:
            issues.append("hub_backpressure")
            next_action = "cooldown"

        reflection = {
            "timestamp": now_iso(),
            "task_id": task_id,
            "evidence_generated": evidence_generated,
            "cpu_status": "ok" if cpu_ok else "high",
            "memory_status": "ok" if memory_ok else "low",
            "model_usage": "ok" if not idle_detected and not model_calls_without_evidence else "needs_audit",
            "hub_status": "ok" if not hub_pressure else "backpressured",
            "issues": issues,
            "next_action": next_action,
            "recommendation": self._build_recommendation(next_action, issues),
        }
        self.reflection_log.append(reflection)
        self.logger.info(f"SelfReflection: {task_id} → {next_action} (issues: {issues})")
        return reflection

    def _build_recommendation(self, action: str, issues: list) -> str:
        if "model_idle_loop" in issues:
            return "模型空转检测：调用多但无证据产出。模型通道进入 cooldown，worker 继续执行脚本/规则任务。"
        if "model_calls_without_evidence" in issues:
            return "模型已调用但未产出证据，建议检查是否可改为脚本处理。"
        if action == "continue":
            return "系统正常，继续当前模式"
        elif action == "degrade":
            return "建议降载到 light 或 cooldown，释放资源"
        elif action == "cooldown":
            return "资源/中枢压力，worker 进入整体 cooldown"
        elif action == "model_cooldown":
            return "模型通道冷却中，worker 继续执行脚本/规则/离线计算任务"
        return "继续运行"


# ═══════════════════════════════════════════════════════════
#  自我免疫 (Self Immunity)
# ═══════════════════════════════════════════════════════════

class SelfImmunity:
    """自我免疫：去重、容错、错误归档、资源保护"""

    def __init__(self, work_dir: Path, logger: logging.Logger):
        self.submitted_evidence_hashes: set = set()
        self.error_archive_dir = work_dir / "error_archive"
        self.error_archive_dir.mkdir(parents=True, exist_ok=True)
        self.logger = logger

    def is_duplicate_evidence(self, file_path: str) -> bool:
        h = file_hash(file_path)
        if h in self.submitted_evidence_hashes:
            self.logger.warning(f"Immunity: duplicate evidence blocked — {file_path}")
            return True
        return False

    def mark_evidence_submitted(self, file_path: str):
        self.submitted_evidence_hashes.add(file_hash(file_path))

    def archive_error(self, task_id: str, error_info: dict):
        ts = now_iso().replace(":", "-")[:19]
        fname = f"error_{ts}_{task_id}.json"
        path = self.error_archive_dir / fname
        path.write_text(json.dumps(error_info, indent=2, ensure_ascii=False))
        self.logger.info(f"Immunity: error archived → {path}")

    def validate_evidence(self, evidence_path: str) -> bool:
        """验证证据是否真实（不是模型输出冒充）"""
        path = Path(evidence_path)
        if not path.exists():
            return False
        if path.stat().st_size < 10:
            self.logger.warning(f"Immunity: evidence too small ({path.stat().st_size}B), possibly fake")
            return False
        return True

    def can_accept_task(self, load_valve: 'LoadValve') -> bool:
        if load_valve.current_mode == LoadMode.COOLDOWN:
            return False
        mem_avail = load_valve._get_memory()[1]
        if mem_avail < 2:
            self.logger.warning(f"Immunity: memory critically low ({mem_avail:.1f}GB), rejecting task")
            return False
        return True


# ═══════════════════════════════════════════════════════════
#  Retry Wrapper
# ═══════════════════════════════════════════════════════════

def retry_request(fn, logger: logging.Logger, max_retries: int = 5):
    delay = RETRY_BASE_DELAY
    for attempt in range(max_retries):
        try:
            return fn()
        except (URLError, HTTPError, OSError, TimeoutError) as e:
            if attempt == max_retries - 1: raise
            logger.warning(f"Retry {attempt+1}/{max_retries} in {delay}s: {e}")
            time.sleep(delay)
            delay = min(delay * RETRY_BACKOFF, RETRY_MAX_DELAY)


# ═══════════════════════════════════════════════════════════
#  LocalWorker V1.1
# ═══════════════════════════════════════════════════════════

class LocalWorker:
    def __init__(self, config_path: str):
        self.config_path = Path(config_path).resolve()
        self.config = self._load_config(config_path)
        self.node_id = self.config["node_id"]
        self.display_name = self.config.get("display_name", self.node_id)
        self.api_url = self.config["hub_api_url"]
        self.token = self.config["worker_api_token"]
        default_ca = Path(__file__).resolve().parent / "cloud_hub_worker_ca.pem"
        self.ca_file = str(self.config.get("hub_ca_file") or default_ca)
        self.work_dir = Path(self.config.get("work_dir", "./work"))
        self.evidence_dir = Path(self.config.get("evidence_dir", "./evidence"))
        self.log_dir = Path(self.config.get("log_dir", "./logs"))
        self.outbox_dir = Path(self.config.get("outbox_dir", "./outbox"))
        self.evidence_outbox_dir = self.outbox_dir / "evidence"
        self.result_outbox_dir = self.outbox_dir / "results"

        for d in [self.work_dir, self.evidence_dir, self.log_dir, self.outbox_dir, self.evidence_outbox_dir, self.result_outbox_dir]:
            d.mkdir(parents=True, exist_ok=True)

        self.logger = self._setup_logging()
        self.client = ApiClient(
            self.api_url,
            self.token,
            self.logger,
            default_timeout=int(self.config.get("api_timeout_sec", 15)),
            ca_file=self.ca_file,
        )

        # V1.1 subsystems
        self.load_valve = LoadValve(self.config, self.logger)
        self.model_valve = ModelCallValve(self.config, self.logger)
        self.hub_valve = HubBackpressureValve(self.config, self.logger)
        self.reflection = SelfReflection(self.logger)
        self.immunity = SelfImmunity(self.work_dir, self.logger)

        self._running = False
        self._heartbeat_thread: Optional[threading.Thread] = None
        self._system_info = get_system_info()
        self._process_started_at = now_iso()
        self._runtime_instance_id = uuid.uuid4().hex
        self._runtime_source_hash = file_hash(str(Path(__file__).resolve()))
        self._instance_lock_handle = None
        self._instance_lock_path = self.work_dir / f"{self.node_id}.worker.instance.lock"
        self._runtime_identity_path = self.work_dir / "worker_runtime_identity.json"
        self._active_task_state_path = self.work_dir / "active_task_state.json"
        self._installed_identity_path = self.work_dir / "installed_package_identity.json"
        self._package_identity_cache: dict = {}
        self._package_identity_checked_monotonic = 0.0
        self._activation_nonce = str(
            os.environ.get("QUANT_FABRIC_ACTIVATION_NONCE") or ""
        ).strip()
        self._current_claim_context: dict = {}
        self._research_d_state_lock = threading.RLock()
        self._startup_owner = str(
            os.environ.get("QUANT_FABRIC_STARTUP_OWNER") or "worker_process"
        ).strip()
        self._last_cooldown_time: Optional[str] = None
        self._consecutive_task_results: List[dict] = []
        self._hub_http_health = {
            "status": "unknown",
            "last_success_at": "",
            "last_failure_at": "",
            "last_failure_path": "",
            "last_failure_type": "",
            "last_failure": "",
            "consecutive_failures": 0,
            "api_timeout_sec": int(self.config.get("api_timeout_sec", 15)),
        }
        import qf_d_controlled_parent_participants_v1 as _d_parent_participants
        _d_parent_participants.install_from_constructor(self)

    def _load_config(self, path):
        with open(path) as f: return json.load(f)

    def _setup_logging(self) -> logging.Logger:
        logger = logging.getLogger(f"worker-{self.node_id}")
        logger.setLevel(logging.DEBUG)
        # Keep rotation inside the owning process so Windows cannot leave an
        # externally truncated, locked log as the only recovery path.
        for existing in list(logger.handlers):
            logger.removeHandler(existing)
            try:
                existing.close()
            except Exception:
                pass
        max_bytes = max(262144, int(self.config.get("log_max_bytes", 16 * 1024 * 1024)))
        backup_count = max(1, min(20, int(self.config.get("log_backup_count", 5))))
        fh = RotatingFileHandler(
            self.log_dir / f"worker_{self.node_id}.log",
            maxBytes=max_bytes,
            backupCount=backup_count,
            encoding="utf-8",
            delay=True,
        )
        def _gzip_rotator(source, destination):
            with open(source, "rb") as source_file, gzip.open(destination, "wb", compresslevel=6) as dest_file:
                shutil.copyfileobj(source_file, dest_file)
            os.remove(source)

        fh.namer = lambda name: f"{name}.gz"
        fh.rotator = _gzip_rotator
        fh.setLevel(logging.DEBUG)
        fh.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(message)s", datefmt="%Y-%m-%dT%H:%M:%S"))
        logger.addHandler(fh)
        ch = logging.StreamHandler(sys.stdout)
        ch.setLevel(logging.INFO)
        ch.setFormatter(logging.Formatter("[%(levelname)s] %(message)s"))
        logger.addHandler(ch)
        return logger

    def _acquire_instance_lock(self) -> bool:
        """Own one worker instance without killing a healthy peer."""
        handle = self._instance_lock_path.open("a+b")
        handle.seek(0, os.SEEK_END)
        if handle.tell() == 0:
            handle.write(b"0")
            handle.flush()
        handle.seek(0)
        try:
            if platform.system() == "Windows":
                import msvcrt

                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except (OSError, IOError):
            handle.close()
            return False
        self._instance_lock_handle = handle
        return True

    def _release_instance_lock(self) -> None:
        from qf_typed_resource_heartbeat_r1 import retire_and_drain
        retire_and_drain(self, final=True)
        handle = self._instance_lock_handle
        if not handle:
            return
        try:
            handle.seek(0)
            if platform.system() == "Windows":
                import msvcrt

                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl

                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        except Exception:
            pass
        try:
            handle.close()
        finally:
            self._instance_lock_handle = None

    def _manifest_identity_hash(self, manifest: dict) -> str:
        encoded = json.dumps(
            manifest, ensure_ascii=False, sort_keys=True, separators=(",", ":")
        ).encode("utf-8")
        return hashlib.sha256(encoded).hexdigest()

    def _verify_manifest_files(
        self, manifest: dict, package_dir: Optional[Path] = None
    ) -> tuple[bool, list[dict]]:
        package_dir = package_dir or Path(__file__).resolve().parent
        mismatches = []
        for item in manifest.get("files") or []:
            if not isinstance(item, dict):
                continue
            relative = str(item.get("path") or "").replace("\\", "/")
            if not relative or relative.startswith("worker_config."):
                continue
            path = package_dir / relative
            expected = str(item.get("sha256") or "").lower()
            actual = file_hash(str(path)) if path.exists() and path.is_file() else ""
            if not expected or actual != expected:
                mismatches.append({
                    "path": relative,
                    "expected_sha256": expected,
                    "actual_sha256": actual,
                    "exists": path.exists(),
                })
        return not mismatches, mismatches

    def _identity_from_manifest(
        self, manifest: dict, *, status: str, package_dir: Optional[Path] = None
    ) -> dict:
        package_dir = package_dir or Path(__file__).resolve().parent
        actual_source_hash = file_hash(str(Path(__file__).resolve()))
        manifest_version = normalize_worker_version(
            manifest.get("worker_version") or manifest.get("current_worker_version")
        )
        expected_source_hash = str(manifest.get("source_hash") or "").lower()
        files_ok, mismatches = self._verify_manifest_files(manifest, package_dir)
        package_hash = str(manifest.get("package_hash") or "").lower()
        proven = bool(
            manifest_version == normalize_worker_version(VERSION)
            and len(package_hash) == 64
            and expected_source_hash == actual_source_hash
            and files_ok
        )
        runtime_source_hash = str(
            getattr(self, "_runtime_source_hash", "") or actual_source_hash
        )
        return {
            "worker_version": VERSION,
            "runtime_source_hash": runtime_source_hash,
            "disk_source_hash": actual_source_hash,
            "package_hash": package_hash if proven else "",
            "manifest_source_hash": expected_source_hash,
            "manifest_identity_hash": self._manifest_identity_hash(manifest),
            "package_identity_status": status if proven else "manifest_or_files_mismatch",
            "package_file_mismatches": mismatches[:20],
            "identity_proven": proven,
        }

    def _local_package_identity(self, force: bool = False) -> dict:
        now_mono = time.monotonic()
        if (
            not force
            and self._package_identity_cache
            and now_mono - self._package_identity_checked_monotonic < 30
        ):
            return dict(self._package_identity_cache)
        actual_source_hash = file_hash(str(Path(__file__).resolve()))
        identity = {
            "worker_version": VERSION,
            "runtime_source_hash": self._runtime_source_hash,
            "disk_source_hash": actual_source_hash,
            "package_hash": "",
            "manifest_source_hash": "",
            "manifest_identity_hash": "",
            "package_identity_status": "unproven",
            "identity_proven": False,
            "package_file_mismatches": [],
        }
        manifest_candidates = []
        release_manifest = Path(__file__).resolve().parent / "worker_release_manifest.json"
        if release_manifest.is_file():
            try:
                manifest_candidates.append((
                    "release_manifest_proof",
                    json.loads(release_manifest.read_text(encoding="utf-8")),
                ))
            except Exception as exc:
                identity["release_manifest_error"] = str(exc)[:500]
        if self._installed_identity_path.is_file():
            try:
                cached = json.loads(self._installed_identity_path.read_text(encoding="utf-8"))
                cached_manifest = cached.get("manifest")
                if isinstance(cached_manifest, dict):
                    manifest_candidates.append(("cached_manifest_proof", cached_manifest))
            except Exception as exc:
                identity["cached_manifest_error"] = str(exc)[:500]
        try:
            manifest_candidates.append((
                "manifest_and_files_proven",
                self._fetch_worker_manifest(timeout=8),
            ))
        except Exception as exc:
            identity["package_identity_error"] = str(exc)[:500]

        for status, manifest in manifest_candidates:
            candidate = self._identity_from_manifest(manifest, status=status)
            if not candidate.get("identity_proven", False):
                continue
            candidate["verified_at"] = now_iso()
            identity.update(candidate)
            if status == "manifest_and_files_proven":
                atomic_write_json(
                    self._installed_identity_path,
                    {**identity, "manifest": manifest},
                )
            break
        self._package_identity_cache = dict(identity)
        self._package_identity_checked_monotonic = now_mono
        return identity

    def _runtime_identity(self, state: str = "running") -> dict:
        package = self._local_package_identity()
        return {
            "schema_version": "worker_runtime_identity_v1",
            "node_id": self.node_id,
            "worker_version": VERSION,
            "package_hash": package.get("package_hash", ""),
            "package_identity_status": package.get("package_identity_status", ""),
            "runtime_source_hash": self._runtime_source_hash,
            "disk_source_hash": package.get("disk_source_hash", ""),
            "manifest_source_hash": package.get("manifest_source_hash", ""),
            "manifest_identity_hash": package.get("manifest_identity_hash", ""),
            "runtime_instance_id": self._runtime_instance_id,
            "runtime_pid": os.getpid(),
            "process_started_at": self._process_started_at,
            "heartbeat_at": now_iso(),
            "current_task": self.config.get("current_task", ""),
            "current_claim_id": self._current_claim_context.get("claim_id", ""),
            "lease_token": self._current_claim_context.get("lease_token", ""),
            "worker_generation": self._runtime_instance_id,
            "runtime_state": state,
            "activation_nonce": self._activation_nonce,
            "startup_owner": self._startup_owner,
            "supervision_contract": "single_owner_foreground_v1",
        }

    def _write_runtime_identity(self, state: str = "running") -> dict:
        payload = self._runtime_identity(state)
        atomic_write_json(self._runtime_identity_path, payload)
        return payload

    def _verify_existing_host_supervisor_readonly(self) -> dict:
        """Verify the actual old Host; never move its Task during a child update.

        The startup-owner string is only a required consistency field. Native
        process, Task, held-file, config, pointer and package checks below are
        the evidence. Failure never falls through to installer/Task repair.
        An actual new Host body or a non-Host startup uses the original explicit
        install/handoff route, not this existing-Host preservation branch.
        """
        try:
            from contextlib import ExitStack
            import xml.etree.ElementTree as ET
            import qf_d_config_origin as origin
            import qf_host_handoff as h
            h.require(self.node_id == "local-01" and
                      self._startup_owner == "task_scheduler_worker_host",
                      "actual_existing_Host_owner_required")
            identity = (self.node_id, self._runtime_instance_id, self._runtime_source_hash,
                        self._startup_owner, self._activation_nonce, os.getpid(), sys.executable)
            package = Path(__file__).resolve().parent
            manifest, manifest_sha = h.package()
            h.require(h.PACKAGE == package and Path(self.config_path) == h.CONFIG and
                      Path(self.work_dir) == h.WORK and
                      manifest["source_hash"] == self._runtime_source_hash and
                      normalize_worker_version(manifest.get("worker_version") or
                          manifest.get("current_worker_version")) == normalize_worker_version(VERSION),
                      "current_startup_package_identity")
            with ExitStack() as held:
                chain = held.enter_context(origin.HostProcessChain())
                proof = origin.host_metadata(self, chain)
                native = h.Native()
                snapshot = native.ps("snapshot", pid=os.getpid())
                process = snapshot["process"]
                parent = native.process(chain.host_pid)
                h.require(snapshot["owner_sid"] == "S-1-5-18" and
                          process["sid"] == parent["sid"] == "S-1-5-18" and
                          process["session_id"] == parent["session_id"] == 0 and
                          process["pid"] == os.getpid() and parent["pid"] == chain.host_pid and
                          str(process["created"]) == str(chain.rows[0]["created_100ns"]) and
                          str(parent["created"]) == str(chain.rows[-1]["created_100ns"]) and
                          Path(process["image"]) == Path(chain.rows[0]["image"]),
                          "actual_SYSTEM_session_and_chain_required")
                args = native.argv(process)
                h.require(len(args) == 4 and Path(args[1]) == package / "local_worker_client.py" and
                          args[2] == "-c" and Path(args[3]) == h.CONFIG and
                          Path(args[0]) in {Path(sys.executable),
                              Path(getattr(sys, "_base_executable", sys.executable))},
                          "actual_current_Worker_argv_required")
                actual_host = native.host_source(parent)
                h.require(actual_host == Path(proof["parent"]["host_path"]) ==
                          Path(proof["scheduled"]["host_path"]),
                          "actual_same_Host_path_required")
                host_dir = actual_host.parent
                task = snapshot["task"]
                expected = '-NoProfile -ExecutionPolicy Bypass -File "%s" -NodeId "local-01" -ConfigPath "%s"' % (actual_host, h.CONFIG)
                h.require(task["enabled"] is True and task["execute"].lower() in
                          {"powershell.exe", h.SYSTEM_POWERSHELL.lower()} and
                          task["arguments"] == expected and Path(task["working_directory"]) == host_dir and
                          re.fullmatch("[0-9a-f]{64}", task["definition_sha256"]) is not None,
                          "actual_existing_Task_binding_required")
                xml = task["xml"]
                h.require(type(xml) is str and len(xml.encode()) <= 65536 and
                          "<!DOCTYPE" not in xml.upper() and "<!ENTITY" not in xml.upper(),
                          "actual_existing_Task_XML_required")
                tree = ET.fromstring(xml)
                ns = "{http://schemas.microsoft.com/windows/2004/02/mit/task}"
                h.require(tree.tag == ns + "Task" and
                          len(tree.findall("./" + ns + "Principals/" + ns + "Principal")) == 1 and
                          tree.findtext("./" + ns + "Principals/" + ns + "Principal/" + ns + "UserId") in
                              {"SYSTEM", "S-1-5-18"} and
                          tree.findtext("./" + ns + "Settings/" + ns + "MultipleInstancesPolicy") == "IgnoreNew" and
                          tree.findtext("./" + ns + "Settings/" + ns + "ExecutionTimeLimit") == "PT0S" and
                          not any(node.tag == ns + "Repetition" for node in tree.iter()),
                          "actual_existing_Task_principal_settings_required")
                rows = manifest["files"]
                files = native.fs
                observed = []
                def hold(path, maximum):
                    handle = held.enter_context(files.handle(path))
                    before = files.facts(handle)
                    raw = files.bytes_from(handle, maximum)
                    h.require(before == files.facts(handle) and len(raw) == before["size"],
                              "held_Host_source_changed")
                    pin = hashlib.sha256(raw).hexdigest()
                    observed.append((path, handle, before, pin, maximum))
                    return before, pin
                body_pin = None
                for name in ("WorkerHost.ps1", "install_scheduled_task_local_01.ps1",
                             "Install-WorkerHostScheduledTask.ps1"):
                    selected = [row for row in rows if row["path"] == name]
                    h.require(len(selected) == 1, "installed_source_nonunique")
                    current, current_sha = hold(package / name, 65536)
                    old, old_sha = hold(host_dir / name, 65536)
                    h.require(current["size"] == old["size"] == selected[0]["size_bytes"] and
                              current_sha == old_sha == selected[0]["sha256"],
                              "existing_Host_and_installers_body_changed_explicit_handoff_required")
                    if name == "WorkerHost.ps1":
                        scheduled, scheduled_sha = hold(Path(proof["scheduled"]["host_path"]), 65536)
                        h.require(old == scheduled and old_sha == scheduled_sha,
                                  "actual_Host_physical_object_changed")
                        body_pin = current_sha
                origin.verify_host(proof, str(self.config_path), body_pin)
                hold(h.CONFIG, 256 * 1024)
                _, pointer_sha = hold(h.WORK / "active_worker_release.json", 524288)
                pointer = h.decode(h.read(h.WORK / "active_worker_release.json", 524288))
                h.require(Path(pointer["release_dir"]) == package and
                          pointer["source_hash"] == self._runtime_source_hash and
                          pointer["activation_nonce"] == self._activation_nonce and
                          normalize_worker_version(pointer["worker_version"]) == normalize_worker_version(VERSION),
                          "actual_current_release_pointer_required")
                chain.recheck()
                # Explicit arguments cannot re-enter this startup-only branch.
                result = self._ensure_persistent_supervisor_contract(installer_dir=host_dir, verify_only=True)
                h.require(result.get("status") == "installed", "original_VerifyOnly_failed")
                after = native.ps("snapshot", pid=os.getpid())
                h.require(after == snapshot and native.process(chain.host_pid) == parent and
                          h.package()[1] == manifest_sha and
                          hashlib.sha256(h.read(h.WORK / "active_worker_release.json", 524288)).hexdigest() == pointer_sha and
                          identity == (self.node_id, self._runtime_instance_id, self._runtime_source_hash,
                              self._startup_owner, self._activation_nonce, os.getpid(), sys.executable),
                          "existing_Host_Task_or_current_Worker_changed")
                again = origin.host_metadata(self, chain)
                origin.verify_host(again, str(self.config_path), body_pin)
                h.require(all(again.get(key) == proof.get(key) for key in
                              ("parent", "scheduled", "task_binding_sha256", "parent_pid", "principal", "token_sid")) and
                          all(files.facts(handle) == before and
                              files.fingerprint(path, maximum) == {"object": before, "sha256": pin}
                              for path, handle, before, pin, maximum in observed),
                          "existing_Host_custody_changed")
                chain.recheck()
            result.update(existing_Host_strictly_preserved=True,
                          new_Task_or_Host_requested=False,
                          direct_signer_or_research_authority=False)
            return result
        except Exception as error:
            return {"status": "failed", "durability_level": "HOLD_EXISTING_HOST_UNMODIFIED",
                    "reason": "existing_Host_verification_failed_no_automatic_reinstall",
                    "error_class": type(error).__name__, "raw_error_exported": False,
                    "new_Task_or_Host_requested": False}

    def _ensure_persistent_supervisor_contract(self, installer_dir=None, verify_only=False) -> dict:
        if platform.system() != "Windows":
            return {"status": "skipped", "reason": "non_windows"}
        if (installer_dir is None and not verify_only and self.node_id == "local-01"
                and self._startup_owner == "task_scheduler_worker_host"):
            return self._verify_existing_host_supervisor_readonly()
        package_dir = Path(installer_dir) if installer_dir else Path(__file__).resolve().parent
        installer = package_dir / f"install_scheduled_task_{self.node_id.replace('-', '_')}.ps1"
        if not installer.exists():
            return {"status": "failed", "reason": f"installer_missing:{installer}"}
        cmd = [
            "powershell",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(installer),
        ]
        if verify_only:
            cmd.append("-VerifyOnly")
        result = self._run_process(cmd, cwd=package_dir, timeout=90)
        stdout = str(result.get("stdout") or "")
        stderr = str(result.get("stderr") or "")
        returncode = result.get("returncode")
        parsed = {}
        for line in reversed(stdout.splitlines()):
            try:
                candidate = json.loads(line)
            except Exception:
                continue
            if candidate.get("schema_version") in {
                "worker_supervisor_install_result_v1",
                "worker_supervisor_install_result_v2",
            }:
                parsed = candidate
                break
        contract_status = str(parsed.get("status") or "")
        structured_ok = bool(parsed and stdout.strip())
        process_ok = returncode == 0 and not stderr.strip()
        status = (
            "installed"
            if process_ok and structured_ok and contract_status == "SCHEDULED_TASK_FULL"
            else "degraded"
            if process_ok and structured_ok and contract_status == "USER_STARTUP_FALLBACK"
            else "failed"
        )
        failure_reason = ""
        if not process_ok:
            failure_reason = "installer_process_failed_or_wrote_stderr"
        elif not structured_ok:
            failure_reason = "installer_structured_result_missing"
        elif contract_status not in {"SCHEDULED_TASK_FULL", "USER_STARTUP_FALLBACK"}:
            failure_reason = "installer_contract_status_unrecognized"
        return {
            "status": status,
            "durability_level": contract_status or "UNPROVEN",
            "installer": str(installer),
            "parsed_result": parsed,
            "result": result,
            "returncode": returncode,
            "stdout_nonempty": bool(stdout.strip()),
            "stderr_nonempty": bool(stderr.strip()),
            "structured_result_valid": structured_ok,
            "failure_reason": failure_reason,
        }

    def _write_active_task_state(self, task: dict, phase: str, **extra) -> None:
        with self._research_d_state_lock:
            payload = {
                "schema_version": "worker_active_task_state_v1",
                "node_id": self.node_id,
                "runtime_instance_id": self._runtime_instance_id,
                "task": task,
                "task_id": task.get("task_id", ""),
                "task_type": task.get("task_type", ""),
                "phase": phase,
                "updated_at": now_iso(),
            }
            payload.update(extra)
            io = getattr(self, "_research_d_io", None)
            if io is not None and hasattr(io, "preserve_received_lease"):
                payload = io.preserve_received_lease(payload)
            self._research_d_atomic_active_state(payload)

    def _research_d_atomic_active_state(self, payload):
        with self._research_d_state_lock:
            import qf_d_finite_positive_operational_bootstrap_v6 as _d_positive
            from qf_r19_owned_cli_v2 import control as _owned_control
            payload = _owned_control.preserve(self, payload)
            from qf_r19_owned_cli_v2.control import selected as _owned_selected
            _preserve = _owned_control.preserve if _owned_selected((payload.get('task') or {}).get('params')) else _d_positive.preserve_active_state
            payload = __import__('qf_active_state_results').prepare(self, payload, _preserve)
            __import__('qf_active_state_results').write(self, payload)

    def _claim_context_for_task(self, task_id: str) -> dict:
        context = dict(self._current_claim_context)
        if context.get("task_id") == task_id:
            return context
        try:
            state = json.loads(self._active_task_state_path.read_text(encoding="utf-8"))
            task = state.get("task") if isinstance(state.get("task"), dict) else {}
        except Exception:
            task = {}
        if str(task.get("task_id") or "") != task_id:
            return {}
        return {
            "task_id": task_id,
            "claim_id": task.get("claim_id", ""),
            "lease_token": task.get("lease_token", ""),
            "worker_generation": task.get("worker_generation", ""),
        }

    def _clear_active_task_state(self) -> None:
        with self._research_d_state_lock:
            from qf_r19_owned_cli_v2.control import clear_after_original_ack as _owned_clear
            if _owned_clear(self):
                return
            import qf_d_finite_positive_operational_bootstrap_v6 as _d_positive
            __import__('qf_active_state_results').guard_clear(self, _d_positive.require_active_state_clearable)
            try:
                self._active_task_state_path.unlink(missing_ok=True)
            except Exception as exc:
                self.logger.warning(f"Failed to clear active task state: {exc}")

    def _task_outbox_pending(self, task_id: str) -> bool:
        from qf_r19_owned_cli_v2.control import pending_original_result as _owned_pending
        _owned_has_pending = _owned_pending(self, task_id)
        if _owned_has_pending is not None:
            return _owned_has_pending
        directories = [self.result_outbox_dir, self.evidence_outbox_dir]
        io = getattr(self, "_research_d_io", None)
        if io is not None:
            directories.extend(io.outbox_dirs("result"))
            directories.extend(io.outbox_dirs("evidence"))
        for directory in directories:
            for meta_path in directory.glob("*.json"):
                try:
                    meta = json.loads(meta_path.read_text(encoding="utf-8"))
                except Exception:
                    continue
                payload = meta.get("payload") if isinstance(meta.get("payload"), dict) else meta
                if str(payload.get("task_id") or meta.get("task_id") or "") == task_id:
                    return True
        return False

    def _release_local_task_after_commit(self, task: dict) -> bool:
        from qf_r19_owned_cli_v2.control import release_original_result as _owned_release
        _owned_released = _owned_release(self, task)
        if _owned_released is not None:
            return _owned_released
        task_id = str(task.get("task_id") or "")
        if not task_id or self._task_outbox_pending(task_id):
            return False
        io = getattr(self, "_research_d_io", None)
        if io is not None:
            # Storage settlement failure holds reservation, not unrelated work.
            io.settle_before_release(task)
        from qf_host_handoff import note_settled
        if not note_settled(self, task):
            return False
        self._write_active_task_state(task, "ACKED", acknowledged_at=now_iso())
        self.config["current_task"] = ""
        self._current_claim_context = {}
        self._write_runtime_identity("running")
        self._clear_active_task_state()
        with self._research_d_state_lock:
            from qf_d_finite_positive_operational_cut_bridge_v2 import retire_after_original_release
            if not retire_after_original_release(self,task):
                return False
        return True

    def _release_deferred_commit_if_ready(self) -> bool:
        task_id = str(self.config.get("current_task") or "")
        if not task_id or self._task_outbox_pending(task_id):
            return False
        try:
            state = json.loads(self._active_task_state_path.read_text(encoding="utf-8"))
        except Exception:
            return False
        if state.get("phase") not in {"COMMITTING", "RESULT_QUEUED"}:
            return False
        task = state.get("task") if isinstance(state.get("task"), dict) else {"task_id": task_id}
        return self._release_local_task_after_commit(task)

    def _restore_durable_task_state(self) -> dict:
        try:
            state = __import__('qf_active_state_results').restore_state(self)
            state = __import__('qf_active_state_results').reconcile_recorded_ack_if_available(self, state)
        except FileNotFoundError:
            return {"restored": False, "reason": "no_active_task_state"}
        phase = str(state.get("phase") or "")
        task = state.get("task") if isinstance(state.get("task"), dict) else {}
        task_id = str(state.get("task_id") or task.get("task_id") or "")
        if phase == "ACKED" and __import__('qf_active_state_results').LEGACY_FIELD in state:
            if not self._release_local_task_after_commit(task):
                return {"restored": False, "reason": "legacy_ACKED_original_release_held"}
            __import__('qf_active_state_results').finish_legacy_release(self, task)
            return {"restored": False, "reason": "legacy_ACKED_original_release_complete"}
        if not task_id or phase in {"ACKED", "ABANDONED_BY_FENCE"}:
            self._clear_active_task_state()
            return {"restored": False, "reason": f"terminal_local_phase:{phase}"}
        if phase not in {
            "CLAIMED",
            "RUNNING",
            "RUNNING_CHECKPOINT",
            "COMMITTING",
            "RESULT_QUEUED",
            "WAITING_HANDOFF",
            "WAITING_SUPERVISOR_RESTART",
        }:
            return {"restored": False, "reason": f"unsupported_phase:{phase}"}
        self.config["current_task"] = task_id
        self._current_claim_context = {
            "task_id": task_id,
            "claim_id": task.get("claim_id", ""),
            "lease_token": task.get("lease_token", ""),
            "worker_generation": task.get("worker_generation", ""),
        }
        state["restored_at"] = now_iso()
        state["restored_by_runtime_instance_id"] = self._runtime_instance_id
        self._research_d_atomic_active_state(state)
        return {"restored": True, "task_id": task_id, "phase": phase}

    def _resume_interrupted_commit(self) -> dict:
        try:
            state = __import__('qf_active_state_results').read_state(self)
        except FileNotFoundError:
            return {"resumed": False, "reason": "no_active_task_state"}
        state = __import__('qf_active_state_results').recover_prepared(self, state)
        if state.get("phase") != "COMMITTING":
            return {"resumed": False, "reason": f"phase:{state.get('phase')}"}
        result = __import__('qf_active_state_results').result_record(self, state)
        task = state.get("task") if isinstance(state.get("task"), dict) else {}
        if not isinstance(result, dict) or not task.get("task_id"):
            return {"resumed": False, "reason": "commit_payload_missing"}
        response = self.submit_result(
            task["task_id"],
            result.get("status", "failed"),
            result.get("summary", ""),
            result.get("details") or {},
            task=task,
        )
        self.flush_outbox()
        if result.get("supervisor_restart_after_result"):
            self._write_active_task_state(task, "WAITING_SUPERVISOR_RESTART", result_response=response or {})
        elif result.get("restart_after_result"):
            self._write_active_task_state(
                task,
                "WAITING_HANDOFF",
                activation_pending=bool(result.get("activation_pending")),
                result_response=response or {},
            )
        elif not self._release_local_task_after_commit(task):
            self._write_active_task_state(task, "RESULT_QUEUED", result_response=response or {})
        __import__('qf_active_state_results').finish_legacy_release(self, task)
        return {"resumed": True, "task_id": task["task_id"], "response": response or {}}

    def _perform_update_handoff_if_ready(self) -> dict:
        try:
            state = json.loads(self._active_task_state_path.read_text(encoding="utf-8"))
        except Exception:
            return {"ok": False, "reason": "active_task_state_unavailable"}
        if state.get("phase") != "WAITING_HANDOFF":
            return {"ok": False, "reason": "handoff_not_pending"}
        task_id = str(state.get("task_id") or "")
        if self._task_outbox_pending(task_id):
            return {"ok": False, "reason": "result_or_evidence_outbox_pending"}
        from qf_typed_resource_heartbeat_r1 import retire_and_drain
        retire_and_drain(self)
        handoff = self._activate_staged_release_and_handoff()
        self._write_active_task_state(
            state.get("task") if isinstance(state.get("task"), dict) else {"task_id": task_id},
            "HANDOFF_LAUNCHED" if handoff.get("ok") else "WAITING_HANDOFF",
            handoff=handoff,
            handoff_retry_required=not handoff.get("ok"),
        )
        if handoff.get("ok"):
            self.config["current_task"] = ""
            self._current_claim_context = {}
            self._write_runtime_identity("draining_for_handoff")
            self._running = False
        return handoff

    def _perform_supervisor_restart_if_ready(self) -> dict:
        try:
            state = json.loads(self._active_task_state_path.read_text(encoding="utf-8"))
        except Exception:
            return {"ok": False, "reason": "active_task_state_unavailable"}
        if state.get("phase") != "WAITING_SUPERVISOR_RESTART":
            return {"ok": False, "reason": "supervisor_restart_not_pending"}
        task = state.get("task") if isinstance(state.get("task"), dict) else {}
        task_id = str(state.get("task_id") or task.get("task_id") or "")
        if not task_id or self._task_outbox_pending(task_id):
            return {"ok": False, "reason": "result_or_evidence_outbox_pending"}
        if self._startup_owner != "task_scheduler_worker_host":
            return {"ok": False, "reason": f"worker_host_not_owner:{self._startup_owner}"}
        try:
            from qf_host_handoff import note_settled, exit_decision
            decision = exit_decision(self, task) if note_settled(self, task) else "HOLD"
        except Exception:
            decision = "HOLD"
        if decision != "GO":
            if decision == "HOLD":
                self._write_active_task_state(task, "WAITING_SUPERVISOR_RESTART",
                    result_response=state.get("result_response") or {}, original_result_settled=True)
            return {"ok": False, "reason": "host_handoff_" + decision.lower()}
        from qf_typed_resource_heartbeat_r1 import retire_and_drain
        retire_and_drain(self)
        if not self._release_local_task_after_commit(task):
            return {"ok": False, "reason": "local_task_commit_not_released"}
        self._write_runtime_identity("supervisor_restart_requested")
        self._running = False
        return {"ok": True, "reason": "foreground_child_exit_for_worker_host_recovery"}


    def supported_task_types(self):
        return [
            "smoke_test", "environment_check", "environmentcheck",
            "install_freqtrade_native_windows", "install_freqtrade", "install-freqtrade", "freqtrade_install",
            "verify_freqtrade_install", "verify-freqtrade-install", "freqtrade_verify", "verify_freqtrade",
            "freqtrade_basic_doctor", "freqtrade_list_strategies", "freqtrade_create_sample_strategy",
            "freqtrade_download_sample_data", "freqtrade_min_backtest", "freqtrade_structured_backtest", "structured_backtest",
            "freqtrade_futures_data_continuity", "futures_data_continuity_check",
            "download_package", "deploy_package", "deploy_strategy_file", "strategy_file_deploy", "strategy_deploy",
            "config_file_deploy", "deploy_config_file", "freqtrade_config_deploy",
            "worker_evidence_freshness_probe", "evidence_freshness_probe", "freshness_probe", "worker_health_evidence",
            "freqtrade_parameter_matrix", "parameter_matrix", "freqtrade_param_matrix",
            "freqtrade_fee_sensitivity", "fee_sensitivity", "freqtrade_fee_matrix",
            "freqtrade_bias_analysis", "freqtrade_walk_forward_validation",
            "freqtrade_original_export_recovery", "research_paired_calibration", "research_paired_result_recovery",
            "worker_paired_readiness",
            "freqai_capability_check", "freqai_capability", "freqai_check",
            "freqtrade_dry_run_lifecycle",
            "worker_self_update", "self_update", "worker_update", "upgrade_worker",
            "worker_state_reset", "state_reset", "clear_stale_task",
            "worker_startup_governance_check", "startup_governance_check", "startup_check",
            "worker_system_observability", "system_observability",
            "network_endpoint_p0_probe",
            "worker_lease_continuity_canary", "lease_continuity_canary",
            "worker_supervisor_recovery_canary", "supervisor_recovery_canary",
            "worker_node_credential_activate", "node_credential_activate",
            "freqtrade_dependency_check", "freqtrade_dependency_doctor", "freqtrade_install_dependency",
            "deepseek_harness_attestation", "deepseek_harness_research_canary",
            "deepseek_harness_real_research", "deepseek_harness_blind_hypothesis",
            "deepseek_harness_profile_repair",
        ]

    def _verified_release_manifest_runtime_capabilities(self) -> List[str]:
        """Return only runtime capabilities bound to this verified release.

        The Hub routes on heartbeat capabilities, while the immutable release
        manifest is the package contract.  A plain manifest declaration must
        never be enough: it is projected only when the adjacent immutable
        release manifest proves the running source version, source hash, and
        declared package files.  A missing, malformed, or mismatched manifest
        therefore fails closed by advertising no additional capability.
        """
        release_manifest = Path(__file__).resolve().parent / "worker_release_manifest.json"
        try:
            manifest = json.loads(release_manifest.read_text(encoding="utf-8"))
            if not isinstance(manifest, dict):
                return []
            identity = self._identity_from_manifest(
                manifest, status="release_manifest_capability_projection"
            )
            if identity.get("identity_proven") is not True:
                return []
            declared = manifest.get("runtime_capabilities")
            if not isinstance(declared, list):
                return []
        except (OSError, TypeError, ValueError, json.JSONDecodeError):
            return []

        accepted: List[str] = []
        for capability in declared:
            if not isinstance(capability, str):
                continue
            capability = capability.strip()
            if not re.fullmatch(r"[a-z0-9][a-z0-9_.-]{0,159}", capability):
                continue
            if capability not in accepted:
                accepted.append(capability)
        return accepted

    def capabilities(self):
        static_capabilities = [
            'freqtrade_normal_run_source_recovery_v2',
            "worker_paired_readiness_v1",
            "research_paired_calibration_v1",
            "freqtrade_trade_cashflow_evidence_v1",
            "native_profit_decimal_serialization_v1123_105",
            "native_stake_rounding_interval_v1123_105",
            "freqtrade_original_export_recovery_v1123_105",
            "freqtrade_native_execution_conformance_v1123_108",
            "research_artifact_compact_workspace_v1",
            "worker_host_observability_v1",
            "worker_claim_custody_readonly_v1",
            "heartbeat_version_report", "capability_report", "worker_self_update",
            "worker_self_update_idempotent",
            "worker_self_update_drain_first_v1123_42",
            "worker_runtime_source_identity_v1123_42",
            "worker_single_instance_lock_v1123_42",
            "worker_persistent_supervisor_v1123_42",
            "worker_lease_continuity_canary_v1123_42",
            "worker_immutable_release_pointer_v1123_42",
            "worker_supervisor_recovery_canary_v1123_43",
            "worker_transactional_supervisor_install_v1123_44",
            "worker_preexit_host_handoff_v1123_44",
            "worker_node_bound_credential_migration_v1123_46",
            "worker_random_node_credential_activation_v1123_46",
            "worker_bootstrap_to_random_credential_v1123_47",
            "worker_pinned_tls_transport_v1123_46",
            "worker_self_update_task_pinned_supply_chain_v1123_46",
            "worker_state_reset", "state_stale_recovery", "reset_not_needed_guard",
            "state_reset_event_dedupe", "single_active_task_guard", "outbox_retry",
            "evidence_result_retry", "freqtrade_native_windows", "freqtrade_verify",
            "freqtrade_light_tasks", "binance_vision_public_data",
            "binance_vision_zip_path_download", "incremental_split_download",
            "legacy_process_dedupe_retired", "single_instance_lock_process_ownership",
            "startup_governance_check", "background_hidden_startup",
            "scheduled_task_startup",
            "worker_system_observability_v1123_48",
            "worker_time_sync_diagnostic_v1123_48",
            "worker_log_rotation_v1123_48",
            "worker_gateway_persistence_observability_v1123_48",
            "network_endpoint_p0_probe_v1123_51",
            "install_idempotent_satisfied", "stale_current_task_self_clear",
            "freqtrade_dry_run_lifecycle", "dry_run_tech_verify",
            "dry_run_safe_stop", "dry_run_db_evidence",
            "dry_run_effective_no_signal_proof", "dry_run_order_lifecycle_status",
            "dry_run_isolated_paths",
            "freqtrade_structured_backtest", "backtest_export_trades_parse",
            "strategy_money_loop_evidence", "freqtrade_parameter_matrix",
            "freqtrade_fee_sensitivity_v1123_27",
            "freqtrade_fee_sensitivity_v1123_28",
            "fee_override_single_variable_v1123_27",
            "fee_sensitivity_failure_classifier_v1123_28",
            "fee_sensitivity_retry_metadata_v1123_28",
            "freqtrade_fee_sensitivity_v1123_29",
            "fee_sensitivity_wall_clock_success_decoupled_v1123_29",
            "fee_sensitivity_cache_control_v1123_29",
    "freqtrade_fee_sensitivity_v1123_30",
    "fee_sensitivity_false_timeout_guard_v1123_30",
    "fee_sensitivity_cross_sample_trade_count_guard_v1123_30",
            "fee_sensitivity_baseline_drift_warning_v1123_30",
            "strategy_family_bias_analysis_v1123_33",
            "freqtrade_list_strategies_one_column_exact_v1123_41",
            "freqtrade_lookahead_analysis_v1123_33",
            "freqtrade_recursive_analysis_v1123_33",
            "frozen_walk_forward_validation_v1123_33",
            "ephemeral_research_artifact_cleanup_v1123_33",
            "informative_pair_data_bridge_v1123_34",
            "futures_exact_window_continuity_v1123_35",
            "futures_mark_price_history_v1123_35",
            "futures_funding_history_v1123_35",
            "futures_mark_price_api_gap_repair_v1123_36",
            "futures_microstructure_sidecar_v1123_37",
            "microstructure_dataset_manifest_sha256_v1123_37",
            "futures_microstructure_sidecar_v1123_38",
            "microstructure_source_quality_proof_v1123_38",
            "futures_microstructure_sidecar_gap_exclusion_v1123_82",
            "freqtrade_offline_market_metadata_bundle_v1123_83",
            "freqtrade_offline_market_metadata_fail_closed_v1123_83",
            "deterministic_validator_metadata_semantics_v1",
            "freqtrade_offline_market_metadata_filename_contract_v1123_84",
            "freqtrade_offline_market_metadata_preflight_evidence_v1123_84",
            "research_input_artifact_handoff_v1123_85",
            "research_input_artifact_hub_https_v1123_85",
            "research_input_artifact_fail_closed_v1123_85",
            "research_input_artifact_bounded_transport_v1123_104",
            "freqtrade_offline_research_artifact_v1123_85",
            "freqtrade_python_module_launcher_v1123_39",
            "historical_calendar_date_normalization_v1123_40",
            "backtest_export_sidecar_exclusion_v1123_40",
            "nested_fee_samples_v1123_27",
            "freqtrade_2026_6_disabled_service_schema_v1123_27",
            "strategy_parameter_effectiveness_probe_v1123_17",
            "strategy_parameter_consumption_proof_v1123_17",
            "exit_signal_mode_matrix_v1123_17",
            "entry_signal_parameter_effectiveness_v1123_19",
            "enter_tag_evidence_v1123_19",
            "event_triggered_regime_entry_v1123_23",
            "bnb_strategy_family_radar_v1123_24",
            "donchian_breakout_family_v1123_24",
            "bollinger_mean_reversion_family_v1123_24",
            "radar_cost_adjusted_gate_v1123_24",
            "radar_sample_expansion_v1123_25",
            "historical_timerange_backfill_v1123_26",
            "multi_timeframe_historical_backfill_v1123_26",
            "data_coverage_fingerprint_v1123_26",
            "freqai_capability_check",
            "worker_evidence_freshness_probe", "freshness_degraded_recovery",
            "five_dimension_self_summary", "safe_no_trade", "evidence_first_result",
            "load_valve_memory_probe_v1122", "process_tree_kill_v1122",
            "config_preserve_merge_v1122", "aiohttp_socks_dependency_v1122",
            "daemon_live_snapshot_ready_v1122",
            "binance_vision_to_freqtrade_json_v1123",
            "multi_timeframe_backtest_data_bridge_v1123",
            "pitfall21_market_identity_immunity_v1123",
            "payload_driven_freqtrade_config_v1123",
            "binance_vision_timestamp_normalization_v1123",
            "download_package_strategy_deploy_v1123_3",
            "min_backtest_custom_strategy_payload_v1123_3",
            "strategy_file_url_deploy_v1123_3",
            "strategy_file_content_deploy_v1123_3",
            "strategy_file_sha256_precheck_v1123_3",
            "worker_http_timeout_retry_v1123_8",
            "worker_http_fail_fast_health_v1123_8",
            "config_file_deploy_v1123_14",
            "freqai_futures_config_preflight_v1123_14",
            "config_file_backup_rollback_v1123_14",
            "config_file_merge_existing_v1123_14",
            "deepseek_harness_attestation_v1123_60",
            "deepseek_harness_headless_research_v1123_60",
            "deepseek_harness_fixed_fixture_guard_v1123_60",
            "deepseek_harness_cost_measurement_v1123_60",
            "deepseek_harness_no_trade_guard_v1123_60",
            "deepseek_harness_nonfixture_research_v1123_62",
            "deepseek_harness_artifact_lineage_v1123_62",
            "deepseek_harness_usage_observation_v1123_62",
            "deepseek_harness_attestation_v1123_63",
            "dsh_routing_attestation_v1",
            "deepseek_harness_runtime_path_resolution_v1123_63",
            "deepseek_harness_nonfixture_research_v1123_63",
            "deepseek_harness_usage_observation_v1123_63",
            "deepseek_harness_contract_projection_v1123_66",
            "deepseek_harness_windows_output_encoding_v1123_67",
            "deepseek_harness_cmd_wrapper_v1123_68",
            "deepseek_harness_cmd_call_wrapper_v1123_69",
            "deepseek_harness_compressed_session_usage_v1123_70",
            "deepseek_harness_dsh_home_session_lineage_v1123_71",
            "deepseek_harness_session_inventory_lineage_v1123_72",
            "deepseek_harness_explicit_session_overlay_lineage_v1123_73",
            "deepseek_harness_blind_hypothesis_v1123_74",
            "deepseek_harness_hypothesis_contract_v2_v1123_74",
            "deepseek_harness_outcome_blind_input_gate_v1123_74",
            "deepseek_harness_compact_blind_packet_v1123_75",
            "deepseek_harness_compact_blind_packet_handler_v1123_77",
            "deepseek_harness_batch_safe_blind_prompt_v1123_78",
            "deepseek_harness_full_stdout_json_capture_v1123_79",
            "deepseek_harness_full_probe_envelope_capture_v1123_81",
            "deepseek_harness_headless_profile_repair_v1123_96",
            "deepseek_harness_headless_profile_repair_v1123_97",
            "deepseek_harness_headless_profile_repair_v1123_98",
            "deepseek_harness_headless_profile_repair_v1123_99",
            "deepseek_harness_headless_profile_repair_v1123_100",
            "deepseek_harness_headless_profile_repair_v1123_101",
            "deepseek_harness_structured_stderr_semantics_v1123_102",
            "paired_live_preflight_v1",
        ]
        return list(
            dict.fromkeys(
                [*static_capabilities, *self._verified_release_manifest_runtime_capabilities()]
            )
        )

    def _record_hub_http_success(self, path: str):
        self._hub_http_health.update({
            "status": "ok",
            "last_success_at": now_iso(),
            "last_success_path": path,
            "consecutive_failures": 0,
        })

    def _record_hub_http_failure(self, path: str, exc: Exception):
        self._hub_http_health.update({
            "status": "degraded",
            "last_failure_at": now_iso(),
            "last_failure_path": path,
            "last_failure_type": type(exc).__name__,
            "last_failure": str(exc)[:500],
            "consecutive_failures": int(self._hub_http_health.get("consecutive_failures", 0)) + 1,
        })

    def _manifest_url(self):
        return f"{self.api_url}/api/package/local-worker-client_windows_v1_manifest.json"

    def _fetch_worker_manifest(self, url=None, timeout=30):
        manifest_url = url or self._manifest_url()
        from urllib.parse import urlsplit
        value = urlsplit(str(manifest_url))
        if not value.path.startswith("/api/package/") or not value.path.endswith(".json"):
            raise RuntimeError("private_package_manifest_route_required")
        req = Request(manifest_url, headers={"User-Agent": f"quant-fabric-worker/{VERSION}"})
        with self.client.open(req, timeout=timeout) as response:
            raw = response.read(1024 * 1024 + 1)
        if not 0 < len(raw) <= 1024 * 1024:
            raise RuntimeError("private_package_manifest_byte_bound")
        value = json.loads(raw.decode("utf-8"))
        if type(value) is not dict:
            raise RuntimeError("private_package_manifest_object")
        return value

    def _local_package_hash(self):
        return str(self._local_package_identity().get("package_hash") or "")

    def _download_url_to_file(self, url, dest, timeout=300):
        from urllib.parse import urlsplit
        from pathlib import Path
        import hashlib
        import os
        import stat
        value = urlsplit(str(url))
        if not value.path.startswith("/api/package/") or not value.path.endswith(".zip"):
            raise RuntimeError("private_package_ZIP_route_required")
        req = Request(url, headers={"User-Agent": f"quant-fabric-worker/{VERSION}"})
        with self.client.open(req, timeout=timeout) as response:
            payload = response.read(4 * 1024 * 1024 + 1)
        if not 0 < len(payload) <= 4 * 1024 * 1024:
            raise RuntimeError("private_package_ZIP_byte_bound")
        destination = Path(dest).absolute()
        if destination.parent.resolve(strict=True) != destination.parent or destination.is_symlink():
            raise RuntimeError("private_package_destination_alias")
        if os.path.lexists(destination):
            before = destination.lstat()
            if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1 or before.st_size != len(payload):
                raise RuntimeError("private_package_destination_conflict")
            with destination.open("rb") as handle:
                existing = handle.read(len(payload) + 1)
                after = os.fstat(handle.fileno())
            signature = lambda s:(s.st_dev,s.st_ino,s.st_mode,s.st_nlink,s.st_size,s.st_mtime_ns,s.st_ctime_ns)
            if signature(before) != signature(after) or signature(before) != signature(destination.lstat()) or existing != payload:
                raise RuntimeError("private_package_destination_conflict")
            return dest  # Same immutable received bytes: no second write/download task.
        # Payload already passed the transport length/hash bounds before a write.
        # A disk failure retains the partial original destination for reconciliation;
        # no overwrite/delete/retry/fallback of that evidence is performed here.
        with destination.open("xb") as handle:
            if handle.write(payload) != len(payload):
                raise RuntimeError("private_package_destination_short_write")
            handle.flush(); os.fsync(handle.fileno())
        return dest

    @staticmethod
    def _metadata_bundle_destination_error(operation, exc):
        """Return a finite, redacted code for one local bundle operation."""
        if isinstance(exc, PermissionError):
            suffix = "permission_denied"
        elif isinstance(exc, FileNotFoundError):
            suffix = "path_not_found"
        elif isinstance(exc, FileExistsError):
            suffix = "temporary_collision"
        elif isinstance(exc, IsADirectoryError):
            suffix = "path_is_directory"
        else:
            suffix = "failed"
        return RuntimeError(f"metadata_bundle_destination_{operation}_{suffix}")

    @staticmethod
    def _metadata_compact_workspace(layout, run_dir, bundle_sha256, contract_sha256):
        """Choose a bounded local workspace for one immutable metadata input.

        Worker task identifiers and Hub bundle filenames are intentionally
        descriptive and can exceed the legacy Windows path boundary when they
        are nested below a structured-backtest run directory. The local
        materialization path is therefore derived from immutable identities,
        never from a mutable filename. The original contract filename remains
        the Hub retrieval identity; this compact name is only a local storage
        representation and is re-hashed before use.
        """
        root = Path(layout["backtest_results_path"]) / ".qf_meta"
        seed = "\x00".join(
            (str(run_dir), str(bundle_sha256).lower(), str(contract_sha256).lower())
        )
        workspace_id = hashlib.sha256(seed.encode("utf-8")).hexdigest()[:24]
        workspace = root / workspace_id
        bundle_path = workspace / "bundle.json"
        audit_path = workspace / "runtime_audit.json"
        # Keep a fixed safety margin below Windows MAX_PATH without relying on
        # a machine-wide long-path policy. A too-long configured base remains
        # explicit and fail-closed rather than degrading to a live fetch.
        if max(len(str(bundle_path)), len(str(audit_path))) > 200:
            raise RuntimeError("metadata_bundle_destination_path_budget_exceeded")
        return workspace, bundle_path, audit_path

    def _download_metadata_bundle_atomically(self, url, dest, timeout=90):
        """Fetch an offline bundle without leaving a partial destination file.

        This metadata-specific path is intentionally separate from generic
        package download behavior.  It reports only finite safe failure codes;
        the original exception stays local as the chained cause.
        """
        destination = Path(dest)
        try:
            req = Request(url, headers={"User-Agent": f"quant-fabric-worker/{VERSION}"})
            with self.client.open(req, timeout=timeout) as response:
                payload = response.read()
        except Exception as exc:
            raise RuntimeError("metadata_bundle_transport_download_failed") from exc
        try:
            destination.parent.mkdir(parents=True, exist_ok=True)
        except Exception as exc:
            raise self._metadata_bundle_destination_error("prepare", exc) from exc
        temporary = destination.parent / (
            f".{destination.name}.{uuid.uuid4().hex}.partial"
        )
        try:
            with temporary.open("xb") as handle:
                handle.write(payload)
        except Exception as exc:
            raise self._metadata_bundle_destination_error("write", exc) from exc
        try:
            with temporary.open("r+b") as handle:
                handle.flush()
        except Exception as exc:
            raise self._metadata_bundle_destination_error("flush", exc) from exc
        try:
            with temporary.open("r+b") as handle:
                os.fsync(handle.fileno())
        except Exception as exc:
            raise self._metadata_bundle_destination_error("sync", exc) from exc
        try:
            os.replace(temporary, destination)
        except Exception as exc:
            raise self._metadata_bundle_destination_error("activate", exc) from exc
        finally:
            try:
                if temporary.exists():
                    temporary.unlink()
            except OSError:
                pass
        return destination

    def _research_artifact_url_allowed(self, url):
        """Allow only immutable research artifacts served by this Hub.

        Research input delivery is intentionally not a general proxy.  The
        task may name a manifest and ZIP, but both must resolve to the same
        pinned HTTPS authority and the dedicated artifact endpoint.
        """
        expected = urlparse(str(self.api_url))
        actual = urlparse(str(url))
        expected_port = expected.port or (443 if expected.scheme == "https" else 80)
        actual_port = actual.port or (443 if actual.scheme == "https" else 80)
        return bool(
            expected.scheme == "https"
            and actual.scheme == expected.scheme
            and actual.hostname
            and actual.hostname.lower() == (expected.hostname or "").lower()
            and actual_port == expected_port
            and not actual.username
            and not actual.password
            and not actual.query
            and not actual.fragment
            and actual.path.startswith("/api/research-artifact/")
            and re.fullmatch(
                r"qf_research_artifact_[A-Za-z0-9][A-Za-z0-9_.-]{1,180}\.(?:zip|json)",
                Path(actual.path).name,
            )
        )

    @staticmethod
    def _research_artifact_sha256(value):
        return bool(re.fullmatch(r"[0-9a-f]{64}", str(value or "").lower()))

    @staticmethod
    def _research_artifact_canonical_json(value):
        return json.dumps(
            value, ensure_ascii=True, sort_keys=True, separators=(",", ":")
        ).encode("utf-8")

    @staticmethod
    def _research_artifact_member_name(value):
        raw = str(value or "").replace("\\", "/")
        parts = raw.split("/")
        if (
            not raw
            or raw.startswith("/")
            or any(part in {"", ".", ".."} for part in parts)
            or any("\x00" in part for part in parts)
            or any(re.search(r'[<>:"|?*\x00-\x1f]', part) or part.endswith((".", " "))
                   or (ntpath.isreserved(part) if hasattr(ntpath, "isreserved")
                       else PureWindowsPath(part).is_reserved()) for part in parts)
        ):
            return ""
        return "/".join(parts)

    @staticmethod
    def _research_artifact_path_budget(path):
        # Budget absolute UTF-16 code units, including the transport partial
        # suffix at its call site. Do not depend on target long-path policy.
        if len(os.path.abspath(str(path)).encode("utf-16-le")) // 2 > 240:
            raise RuntimeError("artifact_workspace_path_budget_exceeded")

    @classmethod
    def _research_artifact_local_path(cls, root, relative):
        name = cls._research_artifact_member_name(relative)
        if not name:
            raise RuntimeError("artifact_local_path_invalid")
        target = root / name
        cls._research_artifact_path_budget(target)
        for candidate in (root, *(root / path for path in target.relative_to(root).parents)):
            if candidate.is_symlink() or getattr(candidate, "is_junction", lambda: False)():
                raise RuntimeError("artifact_local_path_link")
        if target.is_symlink() or getattr(target, "is_junction", lambda: False)():
            raise RuntimeError("artifact_local_path_link")
        if root.resolve() not in target.resolve().parents:
            raise RuntimeError("artifact_local_path_escape")
        if target.is_file() and target.stat().st_nlink != 1:
            raise RuntimeError("artifact_local_path_link")
        return target

    def _research_artifact_compact_workspace(self, identity):
        """Full immutable identity selects a cache; attempts never name task IDs."""
        workspace_id = hashlib.sha256(self._research_artifact_canonical_json(identity)).hexdigest()
        io = getattr(self, "_research_d_io", None)
        root = io.active_path("artifact") if io is not None and io.active else self.work_dir / ".qf_ra"
        final = root / workspace_id
        stage = root / ("." + uuid.uuid4().hex + ".part")
        for path in (self.work_dir, root, final, stage):
            if path.is_symlink() or getattr(path, "is_junction", lambda: False)():
                raise RuntimeError("artifact_local_path_link")
        for parent in (final, stage):
            for name in ("manifest.json", ".materialization.json", "transport.zip",
                         "manifest.sidecar.json"):
                self._research_artifact_path_budget(parent / name)
        for name in ("transport.zip", "manifest.sidecar.json"):
            self._research_artifact_path_budget(stage / ("." + name + "." + "0" * 32 + ".partial"))
        return root, final, stage

    def _research_artifact_identity_from_params(self, params):
        spec = params.get("research_input_artifact")
        if not isinstance(spec, dict):
            return {}
        # The task is canonical.  Never let a producer-supplied artifact
        # identity redefine the task it is attached to.
        return {
            key: params.get(key)
            for key in (
                "candidate_id",
                "strategy_artifact_sha256",
                "strategy_contract_sha256",
                "execution_contract_sha256",
                "pair",
                "pairs",
                "timeframe",
                "timerange",
            )
            if params.get(key) is not None
        }

    def _research_artifact_load_rows(self, path):
        try:
            rows = json.loads(Path(path).read_text(encoding="utf-8"))
        except Exception as exc:
            return [], [f"rows_json_invalid:{type(exc).__name__}"]
        if not isinstance(rows, list):
            return [], ["rows_must_be_list"]
        timestamps = []
        errors = []
        previous_timestamp = None
        for index, row in enumerate(rows):
            if not isinstance(row, list) or len(row) < 6:
                errors.append(f"row_{index}_shape_invalid")
                continue
            try:
                timestamp = int(row[0])
            except (TypeError, ValueError):
                errors.append(f"row_{index}_timestamp_invalid")
                continue
            if timestamp <= 0:
                errors.append(f"row_{index}_timestamp_nonpositive")
                continue
            if previous_timestamp is not None and timestamp <= previous_timestamp:
                errors.append(f"row_{index}_timestamp_not_strictly_increasing")
            for position, value in enumerate(row[1:6], 1):
                try:
                    if not math.isfinite(float(value)):
                        errors.append(f"row_{index}_value_{position}_not_finite")
                except (TypeError, ValueError):
                    errors.append(f"row_{index}_value_{position}_invalid")
            timestamps.append(timestamp)
            previous_timestamp = timestamp
        duplicates = len(timestamps) - len(set(timestamps))
        if duplicates:
            errors.append(f"duplicate_timestamps:{duplicates}")
        return rows, errors

    def _research_artifact_prepared_result(self, root, manifest, bundle_sha, manifest_sha):
        components = {}
        for item in manifest.get("components") or []:
            if not isinstance(item, dict):
                continue
            component = str(item.get("component") or item.get("kind") or "").lower()
            relative = self._research_artifact_member_name(item.get("artifact_path"))
            path = root / relative if relative else Path("")
            if not component or not relative or not path.is_file():
                return {"ok": False, "errors": ["materialized_component_missing"]}
            actual = file_hash(str(path))
            if actual != str(item.get("sha256") or "").lower():
                return {
                    "ok": False,
                    "errors": [f"materialized_component_hash_mismatch:{component}"],
                }
            components[component] = {
                "component": component,
                "relative_path": relative,
                "path": str(path),
                "sha256": actual,
                "row_count": item.get("row_count"),
                "manifest": item,
            }
        return {
            "ok": True,
            "requested": True,
            "artifact_id": manifest.get("artifact_id"),
            "artifact_version": manifest.get("artifact_version"),
            "bundle_sha256": bundle_sha,
            "manifest_sha256": manifest_sha,
            "manifest": manifest,
            "root": str(root),
            "data_root": str(root / "data"),
            "components": components,
            "source_mode": manifest.get("source_mode"),
            "research_identity": manifest.get("research_identity"),
            "verification": "revalidated_materialized_artifact",
        }

    def _prepare_research_input_artifact(self, task_id, params):
        """Verify and materialize one Hub-prepared research input bundle.

        The artifact is a research-input contract, not economic evidence.  A
        successful download proves transport/member integrity only; continuity
        and economic gates remain the deterministic validator's responsibility.
        """
        spec = params.get("research_input_artifact")
        if spec is None:
            return {"ok": True, "requested": False, "source_mode": "worker_self_fetch"}
        if not isinstance(spec, dict):
            return {"ok": False, "requested": True, "errors": ["artifact_spec_not_object"]}
        if spec.get("source_mode") != "hub_prepared_offline":
            return {"ok": False, "requested": True, "errors": ["artifact_source_mode_invalid"]}
        bundle_url = str(spec.get("bundle_url") or "")
        manifest_url = str(spec.get("manifest_url") or "")
        if not self._research_artifact_url_allowed(bundle_url):
            return {"ok": False, "requested": True, "errors": ["artifact_bundle_url_not_hub_artifact_endpoint"]}
        if not self._research_artifact_url_allowed(manifest_url):
            return {"ok": False, "requested": True, "errors": ["artifact_manifest_url_not_hub_artifact_endpoint"]}
        bundle_sha = str(spec.get("bundle_sha256") or "").lower()
        manifest_sha = str(spec.get("manifest_sha256") or "").lower()
        if not self._research_artifact_sha256(bundle_sha):
            return {"ok": False, "requested": True, "errors": ["artifact_bundle_sha256_invalid"]}
        if not self._research_artifact_sha256(manifest_sha):
            return {"ok": False, "requested": True, "errors": ["artifact_manifest_sha256_invalid"]}
        artifact_id = str(spec.get("artifact_id") or "")
        artifact_version = str(spec.get("artifact_version") or "")
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{1,160}", artifact_id):
            return {"ok": False, "requested": True, "errors": ["artifact_id_invalid"]}
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,80}", artifact_version):
            return {"ok": False, "requested": True, "errors": ["artifact_version_invalid"]}

        expected_identity = self._research_artifact_identity_from_params(params)
        if not isinstance(expected_identity, dict) or not expected_identity.get("candidate_id"):
            return {"ok": False, "requested": True, "errors": ["research_identity_missing"]}
        declared_task_identity = spec.get("research_identity")
        if not isinstance(declared_task_identity, dict) or declared_task_identity != expected_identity:
            return {"ok": False, "requested": True, "errors": ["task_artifact_research_identity_mismatch"]}
        expected_identity_hash = hashlib.sha256(
            self._research_artifact_canonical_json(expected_identity)
        ).hexdigest()
        declared_identity_hash = str(spec.get("research_identity_sha256") or "").lower()
        if declared_identity_hash and declared_identity_hash != expected_identity_hash:
            return {"ok": False, "requested": True, "errors": ["task_research_identity_hash_mismatch"]}

        required = params.get("required_components") or spec.get("required_components") or []
        if isinstance(required, str):
            required = [required]
        aliases = {
            "funding_rate": "funding",
            "funding": "funding",
            "mark_price": "mark",
            "mark": "mark",
            "ohlcv": "ohlcv",
        }
        required = {
            aliases.get(str(value).lower(), str(value).lower())
            for value in required
        }
        required = {value for value in required if value}
        if not required:
            return {"ok": False, "requested": True, "errors": ["artifact_required_components_missing"]}

        workspace_identity = {
            "schema_version": "research_input_artifact_materialization_v2",
            "task_id": str(task_id), "consumer_node": self.node_id,
            "artifact_id": artifact_id, "artifact_version": artifact_version,
            "bundle_sha256": bundle_sha, "manifest_sha256": manifest_sha,
            "research_identity_sha256": expected_identity_hash,
        }
        from qf_research_artifact_transport import ArtifactDownloadError, download_atomic
        transport_events = []
        artifact_stage = "workspace_preflight"
        stage_root = None
        stage_created = False

        def observe_transport(event):
            transport_events.append(event)
            logger = getattr(self, "logger", None)
            if logger:
                logger.info("research_artifact_transport %s", json.dumps(event, sort_keys=True))

        try:
            root_parent, final_root, stage_root = self._research_artifact_compact_workspace(workspace_identity)
            cache_hit = final_root.exists()
            material_root = final_root if cache_hit else stage_root
            bundle_path = self._research_artifact_local_path(material_root, "transport.zip")
            manifest_path = self._research_artifact_local_path(
                material_root, "manifest.json" if cache_hit else "manifest.sidecar.json")
            if cache_hit:
                artifact_stage = "cache_validation"
                marker = self._research_artifact_local_path(final_root, ".materialization.json")
                marker_data = json.loads(marker.read_bytes())
                if not isinstance(marker_data, dict) or any(
                    marker_data.get(key) != value for key, value in workspace_identity.items()
                ):
                    raise RuntimeError("artifact_cached_identity_mismatch")
                if file_hash(str(bundle_path)) != bundle_sha:
                    raise RuntimeError("artifact_cached_bundle_hash_mismatch")
            else:
                stage_root.mkdir(parents=True, exist_ok=False)
                stage_created = True
                artifact_stage = "manifest_download"
                download_atomic(
                    manifest_url, manifest_path, manifest_sha, stage="manifest",
                    ca_file=self.client.ca_file, user_agent=f"quant-fabric-worker/{VERSION}",
                    max_bytes=1024 * 1024, total_seconds=120, observe=observe_transport,
                )
            artifact_stage = "manifest_validation"
            if file_hash(str(manifest_path)) != manifest_sha:
                raise RuntimeError("artifact_manifest_hash_mismatch")
            manifest_bytes = manifest_path.read_bytes()
            manifest = json.loads(manifest_bytes.decode("utf-8"))
            if not isinstance(manifest, dict):
                raise RuntimeError("artifact_manifest_not_object")
            if manifest.get("schema_version") != "quant_fabric_research_input_artifact_v1":
                raise RuntimeError("artifact_manifest_schema_invalid")
            if manifest.get("artifact_id") != artifact_id or str(manifest.get("artifact_version")) != artifact_version:
                raise RuntimeError("artifact_manifest_identity_mismatch")
            if manifest.get("source_mode") != "hub_prepared_offline":
                raise RuntimeError("artifact_manifest_source_mode_invalid")
            if manifest.get("producer_node") != "cloud-hub-01":
                raise RuntimeError("artifact_manifest_producer_invalid")
            consumers = manifest.get("consumer_nodes") or []
            if self.node_id not in consumers:
                raise RuntimeError("artifact_manifest_consumer_not_authorized")
            if manifest.get("source_identity") != "hub_retained_research_archive":
                raise RuntimeError("artifact_source_identity_invalid")
            if not str(manifest.get("source_provenance") or "").strip():
                raise RuntimeError("artifact_source_provenance_missing")
            acquisition = manifest.get("acquisition")
            if not isinstance(acquisition, dict) or acquisition.get("method") != "hub_prepared_from_retained_archive":
                raise RuntimeError("artifact_acquisition_semantics_invalid")
            if acquisition.get("network_fetch_during_packaging") is not False:
                raise RuntimeError("artifact_packaging_network_fetch_not_false")
            try:
                acquired_at = datetime.fromisoformat(
                    str(acquisition.get("acquired_at_utc") or "").replace("Z", "+00:00")
                )
                if acquired_at.tzinfo is None:
                    raise ValueError("naive_timestamp")
            except Exception as exc:
                raise RuntimeError("artifact_acquisition_timestamp_invalid") from exc
            if manifest.get("semantic_separation") != {
                "file_integrity": "transport/member hashes",
                "data_completeness": "consumer continuity or declared exclusion semantics",
                "time_semantic_validity": "UTC boundaries and declared cadence/event semantics",
                "research_identity_validity": "task-bound identity hash",
                "economic_evidence": "not_proven_by_artifact",
            }:
                raise RuntimeError("artifact_semantic_separation_invalid")
            manifest_identity = manifest.get("research_identity")
            if manifest_identity != expected_identity:
                raise RuntimeError("artifact_research_identity_mismatch")
            if hashlib.sha256(
                self._research_artifact_canonical_json(manifest_identity)
            ).hexdigest() != expected_identity_hash:
                raise RuntimeError("artifact_research_identity_hash_invalid")
            time_semantics = manifest.get("time_semantics")
            if not isinstance(time_semantics, dict) or time_semantics.get("timezone") != "UTC":
                raise RuntimeError("artifact_time_semantics_invalid")
            if time_semantics.get("boundary") != "start_inclusive_end_exclusive_utc_v1":
                raise RuntimeError("artifact_time_boundary_invalid")
            for key in ("completeness_policy", "duplicate_policy", "missing_data_policy", "fill_policy"):
                if not manifest.get(key):
                    raise RuntimeError(f"artifact_{key}_missing")
            if manifest.get("fill_policy") != "forbidden":
                raise RuntimeError("artifact_fill_policy_not_forbidden")
            requested_bounds = self._timerange_bounds_ms(params.get("timerange"))
            declared_window = manifest.get("requested_window")
            if requested_bounds and isinstance(declared_window, dict):
                if (
                    int(declared_window.get("end_exclusive_ms") or -1) != requested_bounds[1]
                    or int(declared_window.get("start_inclusive_ms") or -1) > requested_bounds[0]
                    or declared_window.get("semantics") != "start_inclusive_end_exclusive_utc_v1"
                ):
                    raise RuntimeError("artifact_requested_window_mismatch")
            components = manifest.get("components")
            if not isinstance(components, list) or not components:
                raise RuntimeError("artifact_components_missing")
            component_names = set()
            declared_paths = set()
            windows_paths = set()
            expected_pairs = params.get("data_pairs") or params.get("pairs") or [params.get("pair")]
            if isinstance(expected_pairs, str):
                expected_pairs = [expected_pairs]
            expected_pairs = {str(value) for value in expected_pairs if value}
            expected_timeframe = str(params.get("timeframe") or "")
            for item in components:
                if not isinstance(item, dict):
                    raise RuntimeError("artifact_component_not_object")
                component = str(item.get("component") or item.get("kind") or "").lower()
                relative = self._research_artifact_member_name(item.get("artifact_path"))
                if not component or component in component_names:
                    raise RuntimeError("artifact_component_duplicate_or_missing")
                if not relative or not relative.startswith("data/") or relative.casefold() in windows_paths:
                    raise RuntimeError("artifact_component_path_duplicate_or_invalid")
                self._research_artifact_local_path(material_root, relative)
                self._research_artifact_local_path(final_root, relative)
                if item.get("artifact_type") != "freqtrade_json_rows_v1":
                    raise RuntimeError(f"artifact_component_type_invalid:{component}")
                if not self._research_artifact_sha256(item.get("sha256")):
                    raise RuntimeError(f"artifact_component_hash_invalid:{component}")
                try:
                    if int(item.get("row_count")) < 1 or int(item.get("expected_cadence_ms")) < 1:
                        raise ValueError
                except (TypeError, ValueError):
                    raise RuntimeError(f"artifact_component_shape_invalid:{component}")
                if expected_pairs and str(item.get("pair") or "") not in expected_pairs:
                    raise RuntimeError(f"artifact_component_pair_mismatch:{component}")
                if expected_timeframe and str(item.get("timeframe") or "") != expected_timeframe:
                    raise RuntimeError(f"artifact_component_timeframe_mismatch:{component}")
                component_names.add(component)
                declared_paths.add(relative)
                windows_paths.add(relative.casefold())
            if not required.issubset(component_names):
                raise RuntimeError(
                    "artifact_required_components_missing:" + ",".join(sorted(required - component_names))
                )
            if not cache_hit:
                artifact_stage = "bundle_download"
                download_atomic(
                    bundle_url, bundle_path, bundle_sha, stage="bundle",
                    ca_file=self.client.ca_file, user_agent=f"quant-fabric-worker/{VERSION}",
                    max_bytes=128 * 1024 * 1024, total_seconds=300, observe=observe_transport,
                )
            artifact_stage = "bundle_validation"
            if file_hash(str(bundle_path)) != bundle_sha:
                raise RuntimeError("artifact_bundle_hash_mismatch")
            total_uncompressed = 0
            member_names = set()
            with zipfile.ZipFile(str(bundle_path), "r") as archive:
                infos = archive.infolist()
                if len(infos) > 256:
                    raise RuntimeError("artifact_member_count_exceeded")
                for info in infos:
                    name = self._research_artifact_member_name(info.filename)
                    if not name or name in member_names:
                        raise RuntimeError("artifact_member_name_invalid_or_duplicate")
                    member_names.add(name)
                    total_uncompressed += int(info.file_size or 0)
                    if total_uncompressed > 1024 * 1024 * 1024:
                        raise RuntimeError("artifact_uncompressed_size_exceeded")
                    if name == "manifest.json":
                        continue
                    if not name.startswith("data/"):
                        raise RuntimeError("artifact_member_outside_data_root")
                    if name not in declared_paths:
                        raise RuntimeError("artifact_member_not_declared_in_manifest")
                    target = self._research_artifact_local_path(material_root, name)
                    if not cache_hit:
                        target.parent.mkdir(parents=True, exist_ok=True)
                        with archive.open(info, "r") as source, target.open("xb") as dest:
                            shutil.copyfileobj(source, dest, length=1024 * 1024)
                bundle_manifest = archive.read("manifest.json")
            if declared_paths - member_names:
                raise RuntimeError("artifact_declared_component_missing_from_bundle")
            if hashlib.sha256(bundle_manifest).hexdigest() != manifest_sha or bundle_manifest != manifest_bytes:
                raise RuntimeError("artifact_bundle_manifest_mismatch")
            for item in components:
                component = str(item.get("component") or item.get("kind") or "").lower()
                relative = self._research_artifact_member_name(item.get("artifact_path"))
                if not relative or not relative.startswith("data/"):
                    raise RuntimeError(f"artifact_component_path_invalid:{component}")
                path = self._research_artifact_local_path(material_root, relative)
                if not path.is_file():
                    raise RuntimeError(f"artifact_component_file_missing:{component}")
                actual = file_hash(str(path))
                if actual != str(item.get("sha256") or "").lower():
                    raise RuntimeError(f"artifact_component_hash_mismatch:{component}")
                rows, row_errors = self._research_artifact_load_rows(path)
                if row_errors:
                    raise RuntimeError(f"artifact_component_rows_invalid:{component}:{';'.join(row_errors[:4])}")
                if int(item.get("row_count") or -1) != len(rows):
                    raise RuntimeError(f"artifact_component_row_count_mismatch:{component}")
                if rows:
                    timestamps = [int(row[0]) for row in rows if isinstance(row, list) and row]
                    if item.get("first_timestamp_ms") != min(timestamps) or item.get("last_timestamp_ms") != max(timestamps):
                        raise RuntimeError(f"artifact_component_coverage_mismatch:{component}")
                    declared_coverage = item.get("coverage") if isinstance(item.get("coverage"), dict) else {}
                    start_ms = declared_coverage.get("start_inclusive_ms")
                    end_ms = declared_coverage.get("end_exclusive_ms")
                    if start_ms is None or end_ms is None or any(
                        int(ts) < int(start_ms) or int(ts) >= int(end_ms) for ts in timestamps
                    ):
                        raise RuntimeError(f"artifact_component_declared_coverage_mismatch:{component}")
                    if requested_bounds and any(int(ts) >= requested_bounds[1] for ts in timestamps):
                        raise RuntimeError(f"artifact_component_future_data:{component}")
                if item.get("data_completeness") not in {"complete", "partial", "excluded_buckets_declared"}:
                    raise RuntimeError(f"artifact_component_completeness_semantics_invalid:{component}")
            if cache_hit:
                prepared = self._research_artifact_prepared_result(
                    final_root, manifest, bundle_sha, manifest_sha)
                prepared["cache_hit"] = True
                return prepared
            stage_manifest = stage_root / "manifest.json"
            stage_manifest.write_bytes(manifest_bytes)
            marker_data = dict(workspace_identity, materialized_at=now_iso())
            (stage_root / ".materialization.json").write_text(
                json.dumps(marker_data, ensure_ascii=True, sort_keys=True, indent=2) + "\n",
                encoding="utf-8",
            )
            root_parent.mkdir(parents=True, exist_ok=True)
            if final_root.exists():
                raise RuntimeError("artifact_materialization_path_collision")
            os.replace(str(stage_root), str(final_root))
            prepared = self._research_artifact_prepared_result(
                final_root, manifest, bundle_sha, manifest_sha
            )
            prepared["transport_events"] = transport_events
            return prepared
        except Exception as exc:
            try:
                if stage_created:
                    shutil.rmtree(stage_root, ignore_errors=True)
            except Exception:
                pass
            detail = exc.detail if isinstance(exc, ArtifactDownloadError) else {}
            retryable = bool(detail.get("family") == "transport" and detail.get("transient"))
            transport_failure = None
            if retryable:
                code = detail.get("code", "")
                error_code = (
                    "http_transient" if code.startswith("http_")
                    else "connection_reset" if code in {"connection_interrupted", "body_truncated"}
                    else "connect_timeout" if detail.get("phase") == "open"
                    else "read_timeout"
                )
                transport_failure = {
                    "schema_version": "research_artifact_transport_failure_v1",
                    "retryable": True, "stage": artifact_stage,
                    "error_code": error_code, "attempts": detail.get("attempts", 0),
                    "max_attempts": 3, "engine_started": False,
                    "economic_outcome": False, "same_economic_intent_only": True,
                    "manifest_sha256": manifest_sha, "bundle_sha256": bundle_sha,
                    "research_identity_sha256": expected_identity_hash,
                }
            # Only the finite code prefix is exported; never exception text,
            # URLs, paths, server bodies or component-supplied suffixes.
            safe_code = str(exc).split(":", 1)[0]
            if not re.fullmatch(r"artifact_[a-z_]+", safe_code):
                safe_code = "artifact_preparation_failed"
            return {
                "ok": False,
                "requested": True,
                "artifact_id": artifact_id,
                "artifact_version": artifact_version,
                "bundle_sha256": bundle_sha,
                "manifest_sha256": manifest_sha,
                "errors": ["artifact_transport_retry_exhausted" if retryable else safe_code],
                "failure_family": detail.get("family", "semantic"),
                "failure_stage": artifact_stage,
                "download_failure": detail,
                "transport_failure": transport_failure,
                "transport_events": transport_events,
                "source_mode": "hub_prepared_offline",
            }

    def _copy_update_tree(self, src_dir, dst_dir):
        preserved_names = {"worker_config.local-01.json", "worker_config.local-02.json", "worker_config.local-01.example.json", "worker_config.local-02.example.json"}
        skipped_dirs = {"logs", "evidence", "work", "__pycache__"}
        copied = []
        for src in src_dir.rglob("*"):
            rel = src.relative_to(src_dir)
            if any(part in skipped_dirs for part in rel.parts):
                continue
            if src.is_dir() or src.name in preserved_names:
                continue
            dst = dst_dir / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
            copied.append(str(dst))
        return copied

    def _activate_staged_release_and_handoff(self) -> dict:
        """Atomically activate a staged release after result/evidence commit.

        A persistent WorkerHost is the normal restart owner.  A one-shot
        handoff launcher is used only while migrating an older installation;
        launcher creation/health is proven before the current worker exits.
        """
        import qf_worker_lifecycle as lifecycle

        pending_path = self.work_dir / "pending_worker_release.json"
        active_path = self.work_dir / "active_worker_release.json"
        try:
            pending = json.loads(pending_path.read_text(encoding="utf-8"))
        except Exception as exc:
            return {"ok": False, "reason": f"pending_release_unreadable:{exc}"}
        release_dir = Path(str(pending.get("release_dir") or ""))
        source_path = release_dir / "local_worker_client.py"
        if not release_dir.is_dir() or not source_path.is_file():
            return {"ok": False, "reason": "staged_release_missing"}
        actual_source_hash = file_hash(str(source_path))
        expected_source_hash = str(pending.get("source_hash") or "")
        if actual_source_hash != expected_source_hash:
            return {
                "ok": False,
                "reason": "staged_release_source_hash_mismatch",
                "expected": expected_source_hash,
                "actual": actual_source_hash,
            }
        try:
            active = lifecycle.activate_pointer(self.work_dir, pending, {
                "release_dir": str(Path(__file__).resolve().parent),
                "worker_version": VERSION,
                "source_hash": self._runtime_source_hash,
            }, now_iso())
        except Exception as exc:
            return {"ok": False, "reason": "release_pointer_custody_failed",
                    "error_class": type(exc).__name__}
        activation_nonce = active["activation_nonce"]
        active_sha256 = hashlib.sha256(lifecycle._encoded(active)).hexdigest()
        pending["status"] = "ACTIVATING"
        pending["activated_at"] = active["activated_at"]
        atomic_write_json(pending_path, pending)

        def rollback_pointer(reason: str) -> dict:
            lifecycle.rollback_pointer(self.work_dir, active_sha256)
            pending["status"] = "STAGED_HANDOFF_RETRY"
            pending["last_handoff_error"] = reason
            pending["last_handoff_attempt_at"] = now_iso()
            atomic_write_json(pending_path, pending)
            return {"ok": False, "reason": reason, "active_pointer_rolled_back": True}

        if self._startup_owner == "task_scheduler_worker_host":
            return {
                "ok": True,
                "restart_owner": "task_scheduler_worker_host",
                "activation_nonce": activation_nonce,
                "active_pointer": str(active_path),
            }

        package_dir = Path(__file__).resolve().parent
        worker_host = package_dir / "WorkerHost.ps1"
        (self.work_dir / "worker_host_stop_requested.json").unlink(missing_ok=True)
        try:
            creationflags = 0
            if platform.system() == "Windows":
                creationflags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(
                    subprocess, "CREATE_NEW_PROCESS_GROUP", 0
                )
                creationflags |= getattr(subprocess, "CREATE_NO_WINDOW", 0)
            host = subprocess.Popen(
                [
                    "powershell",
                    "-NoProfile",
                    "-ExecutionPolicy",
                    "Bypass",
                    "-File",
                    str(worker_host),
                    "-NodeId",
                    self.node_id,
                    "-ConfigPath",
                    str(self.config_path),
                ],
                cwd=str(package_dir),
                creationflags=creationflags,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                close_fds=True,
            )
            time.sleep(1.5)
            if host.poll() not in {None, 0}:
                failed = rollback_pointer(f"worker_host_exited:{host.returncode}")
                failed["worker_host_pid"] = host.pid
                return failed
        except Exception as exc:
            return rollback_pointer(f"worker_host_start_failed:{exc}")
        return {
            "ok": True,
            "restart_owner": "migration_worker_host",
            "worker_host_pid": host.pid,
            "activation_nonce": activation_nonce,
            "active_pointer": str(active_path),
            "worker_host": str(worker_host),
        }

    def _dedupe_legacy_worker_processes(self):
        """Retired destructive process dedupe.

        A new instance must never kill a healthy task owner.  The OS-held
        single-instance lock is the only active-owner decision.  Historical
        process cleanup is audit-only and belongs to an explicit maintenance
        task after current_task/result/evidence are known terminal.
        """
        return {
            "status": "retired",
            "reason": "single_instance_lock_replaces_commandline_kill",
            "destructive_action": False,
        }


    def _queue_evidence_outbox(self, task_id, file_path, evidence_type, error):
        import qf_d_controlled_parent_participants_v1 as _d_parent_participants
        _d_parent_permit = _d_parent_participants.enter(self, '_queue_evidence_outbox')
        if _d_parent_permit is None:
            return _d_parent_participants.held_result('_queue_evidence_outbox')
        try:
            try:
                directory = self._research_outbox_for(task_id, "evidence", self.evidence_outbox_dir)
                src = Path(file_path)
                queued_name = f"{task_id}_{int(time.time())}_{src.name}"
                queued_file = directory / queued_name
                shutil.copy2(src, queued_file)
                meta = {
                    "kind": "evidence",
                    "task_id": task_id,
                    "node_id": self.node_id,
                    "evidence_type": evidence_type,
                    "source_path": str(src),
                    "queued_file": str(queued_file),
                    "error": str(error)[:500],
                    "queued_at": now_iso(),
                    "attempts": 0,
                    "claim_context": self._claim_context_for_task(task_id),
                }
                meta_path = directory / f"{queued_name}.json"
                meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
                return {"status": "queued_outbox", "outbox_meta": str(meta_path), "queued_file": str(queued_file), "error": str(error)}
            except Exception as exc:
                return {"status": "failed", "error": f"queue_evidence_outbox_failed: {exc}; original={error}"}
        finally:
            _d_parent_participants.leave(self, _d_parent_permit)

    def _queue_pending_result(self, payload, error):
        from qf_r19_owned_cli_v2.control import queue_original_result as _owned_queue
        _owned_queued = _owned_queue(self, payload, error)
        if _owned_queued is not None:
            return _owned_queued
        import qf_d_controlled_parent_participants_v1 as _d_parent_participants
        _d_parent_permit = _d_parent_participants.enter(self, '_queue_pending_result')
        if _d_parent_permit is None:
            return _d_parent_participants.held_result('_queue_pending_result')
        try:
            import qf_worker_lifecycle as lifecycle

            try:
                if type(error) is __import__('qf_active_state_results').PreparedRecord:
                    return __import__('qf_active_state_results').stage_in_original_queue(self, payload, error)
                directory = self._research_outbox_for(payload["task_id"], "result", self.result_outbox_dir)
                return lifecycle.queue_result(directory, payload, error, now_iso())
            except Exception as exc:
                return {"status": "failed", "error": "queue_pending_result_failed",
                        "error_class": type(exc).__name__}
        finally:
            _d_parent_participants.leave(self, _d_parent_permit)

    def _upload_evidence_once(
        self, task_id, file_path, evidence_type, claim_context: Optional[dict] = None,
        timeout_seconds: Optional[float] = None
    ):
        boundary = f"----FormBoundary{os.urandom(8).hex()}"
        with open(file_path, "rb") as f:
            content = f.read()
        body = self._encode_multipart({"node_id": self.node_id, "task_id": task_id,
                                       "evidence_type": evidence_type},
                                      {"file": (os.path.basename(file_path), content)}, boundary)
        headers = {
            "Authorization": f"Bearer {self.token}",
            "Content-Type": f"multipart/form-data; boundary={boundary}",
            "node-id": self.node_id,
            "task-id": task_id,
            "evidence-type": evidence_type,
        }
        claim = claim_context or self._claim_context_for_task(task_id)
        if claim.get("claim_id"):
            headers["claim-id"] = claim["claim_id"]
        if claim.get("lease_token"):
            headers["lease-token"] = claim["lease_token"]
        if claim.get("worker_generation"):
            headers["worker-generation"] = claim["worker_generation"]
        url = f"{self.api_url}/api/evidence/upload"
        req = Request(url, data=body, headers=headers, method="POST")
        timeout = int(self.config.get("upload_timeout_sec", 180))
        if timeout_seconds is not None:
            if type(timeout_seconds) not in (int, float) or not 0 < timeout_seconds <= 120:
                raise ValueError("bounded_upload_timeout_invalid")
            timeout = min(timeout, timeout_seconds)
        resp = self.client.open(req, timeout=timeout)
        return json.loads(resp.read().decode())

    def flush_outbox(self):
        self._flush_evidence_outbox()
        self._flush_result_outbox()
        io = getattr(self, "_research_d_io", None)
        if io is not None:
            for directory in io.outbox_dirs("evidence"):
                self._flush_evidence_outbox(directory)
            for directory in io.outbox_dirs("result"):
                self._flush_result_outbox(directory)

    def _research_outbox_for(self, task_id, kind, default):
        io = getattr(self, "_research_d_io", None)
        return io.outbox_for(task_id, kind, default) if io is not None else default

    def _research_note_ack(self, payload, response):
        from qf_r19_owned_cli_v2.control import note_original_ack as _owned_note_ack
        if _owned_note_ack(self, payload, response):
            return
        with self._research_d_state_lock:
            from qf_d_finite_positive_operational_cut_bridge_v2 import note_original_result_ack
            note_original_result_ack(self,payload,response)
        io = getattr(self, "_research_d_io", None)
        if io is not None:
            try:
                io.observe_ack(payload, response)
            except Exception:
                self.logger.warning("Research storage ACK checkpoint held; reservation unchanged")

    def _flush_evidence_outbox(self, directory=None):
        import qf_d_controlled_parent_participants_v1 as _d_parent_participants
        _d_parent_permit = _d_parent_participants.enter(self, '_flush_evidence_outbox')
        if _d_parent_permit is None:
            return None
        try:
            directory = self.evidence_outbox_dir if directory is None else directory
            for meta_path in sorted(directory.glob("*.json")):
                meta_valid = False
                try:
                    if meta_path.is_symlink() or getattr(meta_path.lstat(), "st_file_attributes", 0) & 0x400:
                        continue
                    if meta_path.name.startswith(('source-capsule-', 'ft9-result-')) and meta_path.name.endswith(('.zip.json', '.evidence.json')):
                        import qf_ft9_evidence_transport_r1 as _ft9_evidence
                        from qf_typed_migration_r2 import loaded as _ft9_loaded
                        _ft9_loaded.module(_ft9_evidence)
                        _ft9_evidence.replay(self, meta_path, directory)
                        continue
                    meta = json.loads(meta_path.read_text(encoding="utf-8"))
                    # Payload JSON and retry metadata share this directory. Only an
                    # exact sibling sidecar may drive upload, mutation or deletion.
                    if not isinstance(meta, dict) or meta.get("kind") != "evidence":
                        continue
                    queued_name = meta.get("queued_file")
                    if not isinstance(queued_name, str) or not queued_name:
                        continue
                    queued_file = Path(queued_name)
                    if (queued_file.parent.resolve() != directory.resolve()
                            or meta_path.name != queued_file.name + ".json"
                            or not isinstance(meta.get("task_id"), str) or not meta["task_id"]
                            or not isinstance(meta.get("evidence_type"), str) or not meta["evidence_type"]):
                        continue
                    meta_valid = True
                    if (not queued_file.is_file() or queued_file.is_symlink()
                            or getattr(queued_file.lstat(), "st_file_attributes", 0) & 0x400):
                        raise ValueError("outbox_payload_missing_or_not_plain")
                    result = self._upload_evidence_once(
                        meta.get("task_id", ""),
                        str(queued_file),
                        meta.get("evidence_type", "generic"),
                        claim_context=meta.get("claim_context") or None,
                    )
                    if result.get("status") == "stored" or result.get("file_id"):
                        self.logger.info(f"Outbox evidence flushed: {meta.get('task_id')} -> {result.get('file_id')}")
                        queued_file.unlink(missing_ok=True)
                        meta_path.unlink(missing_ok=True)
                        self.hub_valve.record_success()
                except Exception as exc:
                    try:
                        if meta_path.name.startswith(('source-capsule-', 'ft9-result-')) and meta_path.name.endswith(('.zip.json', '.evidence.json')):
                            continue
                        if not meta_valid:
                            continue
                        meta = json.loads(meta_path.read_text(encoding="utf-8"))
                        meta["attempts"] = int(meta.get("attempts", 0)) + 1
                        meta["last_error"] = type(exc).__name__
                        meta["last_attempt_at"] = now_iso()
                        meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
                    except Exception:
                        pass
                    self.logger.warning(f"Outbox evidence flush delayed: {meta_path.name}: {type(exc).__name__}")
        finally:
            _d_parent_participants.leave(self, _d_parent_permit)

    def _flush_result_outbox(self, directory=None):
        from qf_r19_owned_cli_v2.control import flush_original_results as _owned_flush
        if _owned_flush(self, directory):
            return
        import qf_d_controlled_parent_participants_v1 as _d_parent_participants
        _d_parent_permit = _d_parent_participants.enter(self, '_flush_result_outbox')
        if _d_parent_permit is None:
            return None
        try:
            import qf_worker_lifecycle as lifecycle

            directory = self.result_outbox_dir if directory is None else directory
            for meta_path in sorted(directory.glob("*.json")):
                raw = None
                try:
                    if __import__('qf_active_state_results').flush_managed(self, meta_path):
                        continue
                    if lifecycle.result_is_held(meta_path):
                        continue
                    raw, meta = lifecycle.read_result(meta_path)
                    payload = meta["payload"]
                    resp = retry_request(lambda: lifecycle.post_result(self.client, payload), self.logger, max_retries=2)
                    from qf_host_handoff import note_ack
                    note_ack(self, payload, resp)
                    self._research_note_ack(payload, resp)
                    self.logger.info(f"Outbox result flushed: {payload.get('task_id')} -> {resp.get('status')}")
                    lifecycle.remove_acked_result(meta_path, raw)
                except __import__('qf_active_state_results').StateCustodyError:
                    self._active_state_recovery_held = True
                    self.logger.warning("Active result custody held; original result and state retained")
                except lifecycle.ResultConflict as exc:
                    try:
                        lifecycle.hold_result(meta_path, raw, exc.reason, now_iso())
                        self.logger.warning("Outbox result held for original Hub reconciliation; not accepted")
                    except Exception as preservation_error:
                        self.logger.error("Outbox result preservation incomplete: %s", type(preservation_error).__name__)
                except Exception as exc:
                    try:
                        if raw is not None:
                            lifecycle.record_retry(meta_path, raw, meta, exc, now_iso())
                    except Exception:
                        pass
                    self.logger.warning("Outbox result flush delayed: %s", type(exc).__name__)
        finally:
            _d_parent_participants.leave(self, _d_parent_permit)

    # ── API Actions ──────────────────────────────────────

    def _commit_node_bound_credential(
        self, token: str, credential_id: str, scope: str = "node_bound"
    ) -> None:
        updated = dict(self.config)
        updated["worker_api_token"] = token
        updated["worker_credential_id"] = credential_id
        updated["worker_credential_scope"] = scope
        updated["worker_credential_bound_node"] = self.node_id
        updated["worker_credential_migrated_at"] = now_iso()
        temporary = self.config_path.with_name(
            f".{self.config_path.name}.{os.getpid()}.credential.tmp"
        )
        temporary.write_text(
            json.dumps(updated, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        os.replace(str(temporary), str(self.config_path))
        self.config = updated
        self.token = token
        self.client.token = token
        self.logger.info(
            "Node-bound Hub credential activated "
            f"scope={scope} id={credential_id} node={self.node_id}"
        )

    def _commit_secure_transport(
        self, https_base_url: str, ca_file: Path, ca_sha256: str,
        client: ApiClient,
    ) -> None:
        from qf_resource_observer_custody_r6 import publication
        with publication(self):
            updated = dict(self.config)
            updated["hub_api_url"] = https_base_url
            updated["hub_ca_file"] = str(ca_file)
            updated["hub_ca_sha256"] = ca_sha256
            updated["hub_transport_scope"] = "tls_pinned_ca"
            updated["hub_transport_migrated_at"] = now_iso()
            temporary = self.config_path.with_name(
                f".{self.config_path.name}.{os.getpid()}.transport.tmp"
            )
            temporary.write_text(
                json.dumps(updated, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
            os.replace(str(temporary), str(self.config_path))
            self.config = updated
            self.api_url = https_base_url
            self.ca_file = str(ca_file)
            self.client = client
            self.logger.info(
                f"Pinned TLS Hub transport activated url={https_base_url} "
                f"ca={ca_sha256[:16]}"
            )

    def _migrate_secure_transport(
        self, response: dict, registration_payload: dict
    ) -> dict:
        contract = response.get("secure_transport")
        if not isinstance(contract, dict) or contract.get("required") is not True:
            return response
        https_base_url = str(contract.get("https_base_url") or "").rstrip("/")
        ca_sha256 = str(contract.get("ca_sha256") or "").lower()
        ca_filename = str(contract.get("ca_filename") or "cloud_hub_worker_ca.pem")
        if not https_base_url.startswith("https://") or len(ca_sha256) != 64:
            raise RuntimeError("Hub secure transport contract is incomplete")
        if self.api_url.rstrip("/") == https_base_url:
            if not Path(self.ca_file).is_file() or file_hash(self.ca_file) != ca_sha256:
                raise RuntimeError("Pinned Hub CA file is missing or has drifted")
            return response
        ca_file = Path(__file__).resolve().parent / ca_filename
        if not ca_file.is_file() or file_hash(str(ca_file)) != ca_sha256:
            raise RuntimeError("Packaged Hub CA does not match transport contract")
        candidate_client = ApiClient(
            https_base_url,
            self.token,
            self.logger,
            default_timeout=int(self.config.get("api_timeout_sec", 15)),
            ca_file=str(ca_file),
        )
        proof = retry_request(
            lambda: candidate_client.post("/api/node/register", registration_payload),
            self.logger,
            max_retries=3,
        )
        secure_proof = proof.get("secure_transport") or {}
        if (
            str(secure_proof.get("https_base_url") or "").rstrip("/")
            != https_base_url
            or str(secure_proof.get("ca_sha256") or "").lower() != ca_sha256
        ):
            raise RuntimeError("Hub TLS proof response does not match pinned contract")
        self._commit_secure_transport(
            https_base_url, ca_file, ca_sha256, candidate_client
        )
        return proof

    def _secure_transport_fallback(self, registration_payload: dict) -> dict:
        """Recover when the single public endpoint is atomically switched to TLS."""
        if not self.api_url.lower().startswith("http://"):
            raise RuntimeError("secure transport fallback is not applicable")
        ca_file = Path(__file__).resolve().parent / "cloud_hub_worker_ca.pem"
        if not ca_file.is_file():
            raise RuntimeError("packaged Hub CA is unavailable")
        https_base_url = "https://" + self.api_url[len("http://"):].rstrip("/")
        candidate_client = ApiClient(
            https_base_url,
            self.token,
            self.logger,
            default_timeout=int(self.config.get("api_timeout_sec", 15)),
            ca_file=str(ca_file),
        )
        proof = retry_request(
            lambda: candidate_client.post("/api/node/register", registration_payload),
            self.logger,
            max_retries=3,
        )
        contract = proof.get("secure_transport") or {}
        ca_sha256 = file_hash(str(ca_file))
        if (
            contract.get("required") is not True
            or str(contract.get("https_base_url") or "").rstrip("/")
            != https_base_url
            or str(contract.get("ca_sha256") or "").lower() != ca_sha256
        ):
            raise RuntimeError("TLS fallback reached a Hub with an untrusted contract")
        self._commit_secure_transport(
            https_base_url, ca_file, ca_sha256, candidate_client
        )
        return proof

    def _migrate_node_bound_credential(
        self, response: dict, registration_payload: dict
    ) -> dict:
        if response.get("node_token_migration_required") is not True:
            return response
        derivation = response.get("node_token_derivation")
        if not isinstance(derivation, dict):
            raise RuntimeError("Hub requested node credential migration without contract")
        if (
            derivation.get("algorithm") != "HMAC-SHA256"
            or derivation.get("context") != NODE_TOKEN_CONTEXT
            or derivation.get("node_id") != self.node_id
        ):
            raise RuntimeError("Hub node credential derivation contract mismatch")
        candidate = derive_node_bound_token(self.token, self.node_id)
        candidate_client = ApiClient(
            self.api_url,
            candidate,
            self.logger,
            default_timeout=int(self.config.get("api_timeout_sec", 15)),
            ca_file=self.ca_file,
        )
        proof = retry_request(
            lambda: candidate_client.post("/api/node/register", registration_payload),
            self.logger,
            max_retries=3,
        )
        if (
            proof.get("credential_scope") not in {"node_bound", "node_bound_legacy"}
            or proof.get("credential_node_id") != self.node_id
            or not proof.get("credential_id")
        ):
            raise RuntimeError("Node-bound credential proof was not accepted by Hub")
        self._commit_node_bound_credential(
            candidate,
            str(proof["credential_id"]),
            str(proof.get("credential_scope") or "node_bound_legacy"),
        )
        return proof

    def _activate_random_node_credential(
        self, response: dict, registration_payload: dict
    ) -> dict:
        from qf_resource_observer_custody_r6 import publication
        with publication(self):
            """Promote a TLS bootstrap session before task claiming can begin."""
            activation = response.get("node_credential_activation")
            if response.get("random_node_credential_required") is not True:
                return response
            if not isinstance(activation, dict) or activation.get("required") is not True:
                raise RuntimeError("Hub requested random node credential without activation contract")
            if activation.get("endpoint") != "/api/node/credential/activate":
                raise RuntimeError("Hub node credential activation endpoint mismatch")
            if not self.api_url.lower().startswith("https://"):
                raise RuntimeError("Random node credential activation requires pinned HTTPS transport")
            issued = retry_request(
                lambda: self.client.post("/api/node/credential/activate", registration_payload),
                self.logger,
                max_retries=2,
            )
            token = str(issued.get("token") or "")
            credential_id = str(issued.get("credential_id") or "")
            if (
                issued.get("status") != "issued"
                or issued.get("node_id") != self.node_id
                or issued.get("credential_scope") != "node_bound"
                or len(token) < 32
                or not credential_id
            ):
                raise RuntimeError("Hub random node credential activation proof was incomplete")
            candidate_client = ApiClient(
                self.api_url,
                token,
                self.logger,
                default_timeout=int(self.config.get("api_timeout_sec", 15)),
                ca_file=self.ca_file,
            )
            proof = retry_request(
                lambda: candidate_client.post("/api/node/register", registration_payload),
                self.logger,
                max_retries=3,
            )
            if (
                proof.get("credential_scope") != "node_bound"
                or proof.get("credential_node_id") != self.node_id
                or proof.get("credential_id") != credential_id
            ):
                raise RuntimeError("Hub rejected the newly issued node-bound credential")
            self._commit_node_bound_credential(token, credential_id, "node_bound")
            self.client = candidate_client
            return proof

    def _registration_payload(self) -> dict:
        runtime = self._write_runtime_identity("registering")
        return {
            "node_id": self.node_id,
            "hostname": self._system_info["hostname"],
            "os": self._system_info["os"],
            "cpu_cores": os.cpu_count() or 1,
            "memory_gb": self._get_memory_total(),
            "worker_version": VERSION,
            "package_hash": self._local_package_hash(),
            "source_hash": runtime.get("disk_source_hash", ""),
            "runtime_source_hash": runtime.get("runtime_source_hash", ""),
            "package_identity_status": runtime.get("package_identity_status", ""),
            "manifest_identity_hash": runtime.get("manifest_identity_hash", ""),
            "runtime_instance_id": self._runtime_instance_id,
            "runtime_pid": os.getpid(),
            "process_started_at": self._process_started_at,
            "activation_nonce": self._activation_nonce,
            "startup_owner": self._startup_owner,
            "capabilities": self.capabilities(),
            "supported_task_types": self.supported_task_types(),
        }

    def register(self):
        self.logger.info(f"Registering node '{self.node_id}' (V{VERSION})...")
        payload = self._registration_payload()
        try:
            resp = retry_request(lambda: self.client.post("/api/node/register", payload), self.logger)
            resp = self._migrate_secure_transport(resp, payload)
            resp = self._activate_random_node_credential(resp, payload)
            resp = self._migrate_node_bound_credential(resp, payload)
            self._record_hub_http_success("/api/node/register")
        except Exception as exc:
            try:
                resp = self._secure_transport_fallback(payload)
                resp = self._activate_random_node_credential(resp, payload)
                resp = self._migrate_node_bound_credential(resp, payload)
                self._record_hub_http_success("/api/node/register:tls_fallback")
            except Exception:
                self._record_hub_http_failure("/api/node/register", exc)
                raise
        self.logger.info(f"Registered: {resp}")
        return resp

    def heartbeat(self):
        mem_total, mem_avail = self._get_memory_full()
        summary = self.model_valve.daily_summary()
        runtime = self._write_runtime_identity("running")
        payload = {
            "node_id": self.node_id,
            "hostname": self._system_info["hostname"],
            "status": self.load_valve.current_mode.value,
            "cpu_percent": self._get_cpu(),
            "memory_used_gb": round(mem_total - mem_avail, 1),
            "disk_free_gb": self._get_disk_free(),
            "worker_version": VERSION,
            "package_hash": self._local_package_hash(),
            "source_hash": runtime.get("disk_source_hash", ""),
            "runtime_source_hash": runtime.get("runtime_source_hash", ""),
            "package_identity_status": runtime.get("package_identity_status", ""),
            "manifest_identity_hash": runtime.get("manifest_identity_hash", ""),
            "runtime_instance_id": self._runtime_instance_id,
            "runtime_pid": os.getpid(),
            "process_started_at": self._process_started_at,
            "activation_nonce": self._activation_nonce,
            "startup_owner": self._startup_owner,
            "capabilities": self.capabilities(),
            "supported_task_types": self.supported_task_types(),
            "last_seen": now_iso(),
            # V1.1 extended fields
            "cpu_status": "ok" if self._get_cpu() < 85 else "high",
            "memory_total": round(mem_total, 1),
            "memory_available": round(mem_avail, 1),
            "memory_probe_source": getattr(self, "_last_memory_probe_source", ""),
            "disk_free": round(self._get_disk_free(), 1),
            "network_status": self._get_network_status(),
            "ac_power_status": self._get_power_status(),
            "current_mode": self.load_valve.current_mode.value,
            "current_task": self.config.get("current_task", ""),
            "current_claim_id": self._current_claim_context.get("claim_id", ""),
            "lease_token": self._current_claim_context.get("lease_token", ""),
            "worker_generation": self._runtime_instance_id,
            "last_cooldown_time": self._last_cooldown_time or "never",
            "model_calls_today": summary["total_calls"],
            "model_calls_by_task": summary["model_calls_by_task"],
            "model_call_reasons": summary["model_call_reasons"],
            "model_call_last_reason": summary["model_call_last_reason"],
            "model_call_last_result_path": summary["model_call_last_result_path"],
            "model_budget_status": summary["budget_status"],
            "model_cooldown": self.model_valve.model_cooldown,
            "hub_backlog_status": "ok" if self.hub_valve.backlog < 5 else "backlogged",
            "hub_http_health": dict(self._hub_http_health),
        }
        from qf_typed_resource_heartbeat_r1 import projection, note_renewal
        payload["deterministic_resources"] = projection(self)
        try:
            from qf_r19_owned_cli_v2.entry import heartbeat_sample as _owned_v2_sample
            payload["owned_leaf_native_sample"] = _owned_v2_sample()
        except Exception:
            payload["owned_leaf_native_sample"] = {"schema": "owned_leaf_native_resources_v1", "status": "UNKNOWN", "predicate": "SOURCE_OR_NATIVE_SAMPLE_UNPROVEN"}
        try:
            resp = retry_request(lambda: self.client.post("/api/node/heartbeat", payload), self.logger, max_retries=2)
            self._record_hub_http_success("/api/node/heartbeat")
            self.logger.debug(f"Heartbeat: {resp.get('status')}")
            io = getattr(self, "_research_d_io", None)
            if io is not None and hasattr(io, "note_original_lease_renewal"):
                note_renewal(self, io, resp, payload)
            release_signal = bool(
                resp.get("stale_current_task_recovered")
                or resp.get("current_task_terminal_released")
            )
            if release_signal and self.config.get("current_task"):
                try:
                    state = json.loads(self._active_task_state_path.read_text(encoding="utf-8"))
                except Exception:
                    state = {}
                if state.get("phase") in {"CLAIMED", "RUNNING", "RUNNING_CHECKPOINT"}:
                    self._write_active_task_state(
                        state.get("task") if isinstance(state.get("task"), dict) else {
                            "task_id": self.config.get("current_task", "")
                        },
                        "ABANDONED_BY_FENCE",
                        hub_recovery_response=resp,
                    )
                    self.config["current_task"] = ""
                    self._current_claim_context = {}
                    self._clear_active_task_state()
                elif resp.get("current_task_terminal_released") and not __import__("qf_host_handoff_bridge_v1").hold_terminal_release(self, state):
                    # Hub has result/evidence truth for this task. Clear any
                    # handoff/queued local phase; retaining it would block
                    # every future claim after a successful update.
                    self.config["current_task"] = ""
                    self._current_claim_context = {}
                    self._write_runtime_identity("running")
                    self._clear_active_task_state()
        except Exception as e:
            self._record_hub_http_failure("/api/node/heartbeat", e)
            self.logger.warning(f"Heartbeat failed: {e}")
            try:
                self._secure_transport_fallback(self._registration_payload())
                fallback_reply = retry_request(
                    lambda: self.client.post("/api/node/heartbeat", payload),
                    self.logger,
                    max_retries=2,
                )
                self._record_hub_http_success("/api/node/heartbeat:tls_fallback")
                io = getattr(self, "_research_d_io", None)
                if io is not None and hasattr(io, "note_original_lease_renewal"):
                    note_renewal(self, io, fallback_reply, payload)
            except Exception as fallback_exc:
                self.logger.warning(f"TLS transport fallback delayed: {fallback_exc}")

    def claim_task(self) -> Optional[dict]:
        if getattr(self, '_active_state_recovery_held', False):
            return None
        from qf_host_handoff import claim_allowed
        if not claim_allowed(self):
            return None
        if self.config.get("current_task"):
            self.logger.info(f"Skip claim: active current_task={self.config.get('current_task')}")
            return None
        try:
            resp = retry_request(
                lambda: self.client.post("/api/task/claim", {
                    "node_id": self.node_id,
                    "worker_generation": self._runtime_instance_id,
                    "runtime_source_hash": self._runtime_source_hash,
                }), self.logger, max_retries=2)
            self._record_hub_http_success("/api/task/claim")
            if resp.get("status") == "claimed":
                task = resp.get("task", {})
                for key in ("claim_id", "lease_token", "worker_generation", "lease_expires_at"):
                    if resp.get(key):
                        task[key] = resp[key]
                self._current_claim_context = {
                    "task_id": task.get("task_id", ""),
                    "claim_id": task.get("claim_id", ""),
                    "lease_token": task.get("lease_token", ""),
                    "worker_generation": task.get("worker_generation") or self._runtime_instance_id,
                }
                self.logger.info(f"Task claimed: {task.get('task_id')} ({task.get('task_type')})")
                if (str(task.get("task_type", "")).lower().replace("-", "_") in {"system_observability", "worker_system_observability"}
                        and isinstance(task.get("params"), dict)
                        and "D_operational_source_diagnostic" in task["params"]):
                    with self._research_d_state_lock:
                        if getattr(self, "_research_d_io", None) is not None:
                            return task
                        self._write_active_task_state(task, "CLAIMED")
                        import qf_d_operational_source_carrier_v1 as _d_source_claim_only
                        _d_source_claim_only.capture_claim(self, task, resp, '996203871c5952be9bb85099d03b1822d4ab20ad15d9a5e6c1b597400dac70a6')
                        return task
                self._write_active_task_state(task, "CLAIMED")
                return task
            return None
        except Exception as e:
            self._record_hub_http_failure("/api/task/claim", e)
            self.logger.warning(f"Task claim failed: {e}"); return None

    def _five_dimension_score(self, task_type: str, status: str, evidence_quality: int = 4) -> dict:
        task_text = str(task_type or "").lower()
        profit_relevance = 4 if any(key in task_text for key in ["freqtrade", "backtest", "data", "strategy"]) else 2
        if status != "success":
            evidence_quality = min(evidence_quality, 3)
        return {
            "profit_relevance": profit_relevance,
            "efficiency": 4 if status == "success" else 3,
            "stability": 4 if status == "success" else 3,
            "evidence_quality": evidence_quality,
            "evolution_gain": 4 if status in {"success", "partial"} else 3,
        }

    def _autonomy_fields(self, task_id: str, task_type: str, status: str, failure_reason: str = "", next_action: str = "") -> dict:
        failed = status not in {"success", "ok"}
        return {
            "lesson_learned": "Task produced auditable evidence/result for cloud-hub-01 governance.",
            "failure_reason": failure_reason if failed else "",
            "self_improvement": "Preserve evidence-first flow, retry transient Hub/network failures through durable outbox, and avoid asking主控 unless resource/authorization is required.",
            "next_action": next_action or ("continue_without_human" if not failed else "retry_or_escalate_by_rule"),
            "resource_request": "" if not failed else "none unless official public data source remains unreachable after retries",
            "can_continue_without_human": not failed,
            "needs_codex": False,
            "needs_master_resource": False,
            "five_dimension_score": self._five_dimension_score(task_type, "success" if not failed else status),
        }

    def _ensure_autonomy_result_fields(self, task_id: str, status: str, summary: str, details: dict) -> dict:
        details = dict(details or {})
        task_type = details.get("task_type") or details.get("evidence_type") or "unknown"
        autonomy = self._autonomy_fields(
            task_id,
            task_type,
            status,
            details.get("failure_reason", ""),
            details.get("next_action", ""),
        )
        for key, value in autonomy.items():
            details.setdefault(key, value)
        return details

    def submit_result(self, task_id: str, status: str, summary: str, details: dict = None, task: dict = None):
        import qf_worker_lifecycle as lifecycle

        managed = __import__('qf_active_state_results').submit_active(self, task_id, status, summary, details, task or {})
        if managed is not None:
            return managed
        details = self._ensure_autonomy_result_fields(task_id, status, summary, details or {})
        task = task or {}
        payload = {"node_id": self.node_id, "task_id": task_id, "status": status,
                   "summary": summary, "details": details or {},
                   "claim_id": task.get("claim_id", ""),
                   "lease_token": task.get("lease_token", ""),
                   "worker_generation": task.get("worker_generation") or self._runtime_instance_id}
        max_retries = int(self.config.get("result_max_retries", 6))
        try:
            from qf_r19_owned_cli_v2.control import check_result_payload as _owned_result_check
            if _owned_result_check(self, payload):
                from qf_r19_owned_cli_v2.transport import result_once as _owned_result_once
                resp = _owned_result_once(self, payload)
            else:
                resp = retry_request(lambda: lifecycle.post_result(self.client, payload), self.logger, max_retries=max_retries)
            from qf_host_handoff import note_ack
            note_ack(self, payload, resp)
            self._research_note_ack(payload, resp)
            self._record_hub_http_success("/api/task/result")
            self.logger.info(f"Result submitted: {task_id} -> {status}")
            return resp
        except Exception as e:
            self._record_hub_http_failure("/api/task/result", e)
            self.logger.error("Failed to submit result; preserving pending result: %s", type(e).__name__)
            return self._queue_pending_result(payload, e)


    def upload_evidence(self, task_id: str, file_path: str, evidence_type: str = "generic"):
        if self.immunity.is_duplicate_evidence(file_path):
            self.logger.warning(f"Skipping duplicate evidence: {file_path}")
            return {"status": "skipped_duplicate", "evidence_id": "duplicate_local"}
        if not self.immunity.validate_evidence(file_path):
            self.logger.warning(f"Evidence validation failed: {file_path}")
            return {"status": "invalid_evidence"}

        if not self.hub_valve.should_push():
            queued = self._queue_evidence_outbox(task_id, file_path, evidence_type, "hub_backpressure")
            self.logger.info(f"Evidence queued (hub backpressure): {file_path}")
            return queued

        self.logger.info(f"Uploading evidence: {file_path}")
        delay = RETRY_BASE_DELAY
        max_retries = int(self.config.get("upload_max_retries", 6))
        last_error = None
        for attempt in range(1, max_retries + 1):
            try:
                result = self._upload_evidence_once(task_id, file_path, evidence_type)
                self.immunity.mark_evidence_submitted(file_path)
                self.hub_valve.record_success()
                self.logger.info(f"Evidence uploaded: {result.get('file_id')} attempt={attempt}")
                return result
            except (HTTPError, URLError, OSError, TimeoutError) as e:
                last_error = e
                self.hub_valve.record_failure()
                self.logger.warning(f"Evidence upload attempt {attempt}/{max_retries} failed for {file_path}: {e}")
                if attempt < max_retries:
                    time.sleep(delay)
                    delay = min(delay * RETRY_BACKOFF, RETRY_MAX_DELAY)
            except Exception as e:
                last_error = e
                self.hub_valve.record_failure()
                self.logger.warning(f"Evidence upload attempt {attempt}/{max_retries} failed for {file_path}: {e}")
                if attempt < max_retries:
                    time.sleep(delay)
                    delay = min(delay * RETRY_BACKOFF, RETRY_MAX_DELAY)
        self.logger.error(f"Failed to upload evidence after retries, queued outbox: {file_path}: {last_error}")
        return self._queue_evidence_outbox(task_id, file_path, evidence_type, last_error)


    def _encode_multipart(self, fields, files, boundary):
        parts = []
        for k, v in fields.items():
            parts.append(f"--{boundary}\r\nContent-Disposition: form-data; name=\"{k}\"\r\n\r\n{v}\r\n".encode())
        for name, (fname, data) in files.items():
            parts.append(f"--{boundary}\r\nContent-Disposition: form-data; name=\"{name}\"; filename=\"{fname}\"\r\nContent-Type: application/octet-stream\r\n\r\n".encode())
            parts.append(data + b"\r\n")
        parts.append(f"--{boundary}--\r\n".encode())
        return b"".join(parts)

    # ── Task Execution ───────────────────────────────────

    def execute_task(self, task: dict) -> dict:
        task_id = task.get("task_id", "unknown")
        task_type = task.get("task_type", "unknown")
        params = task.get("params", {})
        from qf_r19_owned_cli_v2 import probe as _owned_probe
        if _owned_probe.selected(task):
            return _owned_probe.dispatch(self, task)
        from qf_r19_owned_cli_v2.contract import selected as _owned_v2_selected
        if _owned_v2_selected(params):
            from qf_r19_owned_cli_v2.entry import dispatch as _owned_v2_dispatch
            return _owned_v2_dispatch(self, task)
        if (str(task_type).lower().replace("-", "_") in {"worker_system_observability", "system_observability"}
                and isinstance(params, dict) and "D_operational_source_diagnostic" in params
                and getattr(self, "_research_d_io", None) is not None):
            return {"status": "failed", "summary": "D_source_carrier_unadopted_parent_required", "details": {"schema": "bounded_operational_source_carrier_v1", "stage": "CUSTODY", "predicate": "CUSTODY", "failure_reason": "D_SOURCE_DIAGNOSTIC_CUSTODY", "first_failure_preserved": True, "source_probe": None, "D_initialization_effect_attempted": False, "engine_started": False, "admission_issued": False, "automatic_retry": False, "raw_error_exported": False}, "evidence_count": 0}
        self.config["current_task"] = task_id
        self._write_active_task_state(task, "RUNNING")
        self._write_runtime_identity("task_running")

        self.logger.info(f"Executing {task_type} task: {task_id} (mode={self.load_valve.current_mode.value})")
        try:
            normalized_type = str(task_type).lower().replace("-", "_")
            if (normalized_type in {"worker_system_observability", "system_observability"}
                    and "D_operational_source_diagnostic" in params):
                import qf_d_operational_source_carrier_v1 as _d_source_only
                with open(_d_source_only.__file__, "rb") as _d_source_file:
                    _d_source_raw = _d_source_file.read(262145)
                _d_source_codes = compile(_d_source_raw, str(Path(_d_source_only.__file__)), "exec", dont_inherit=True)
                if (len(_d_source_raw) > 262144 or __import__("hashlib").sha256(_d_source_raw).hexdigest() != '996203871c5952be9bb85099d03b1822d4ab20ad15d9a5e6c1b597400dac70a6'
                        or _d_source_only.run.__globals__ is not vars(_d_source_only)
                        or _d_source_only.run.__code__ != next((c for c in _d_source_codes.co_consts if getattr(c, "co_name", None) == "run"), None)):
                    return {"status": "failed", "summary": "D_source_carrier_loaded_source_held", "details": {"failure_reason": "D_SOURCE_DIAGNOSTIC_LOADED_SOURCE", "engine_started": False, "admission_issued": False, "automatic_retry": False, "raw_error_exported": False}, "evidence_count": 0}
                return _d_source_only.run(self, task, '996203871c5952be9bb85099d03b1822d4ab20ad15d9a5e6c1b597400dac70a6')
            if (normalized_type in {"worker_system_observability", "system_observability"}
                    and params.get("D_effect_participant") == "original_D_finite_effect_participant_stage_v1"):
                import qf_d_finite_effect_stage_v1 as _d_effect_stage
                return _d_effect_stage.run(self, task)
            if (normalized_type in {"worker_system_observability", "system_observability"}
                    and params.get("D_first_adopt") == "original_finite_positive_D_operational_bootstrap_v2"):
                import qf_d_finite_positive_operational_config_v6 as _d_positive
                try:
                    return _d_positive.run(self, task)
                except Exception as error:
                    return _d_positive.held_result(error)
            """Method insertion before actual182's v3 branch; this is not a Worker overlay.

            The pinned runtime produces the nonsecret predicate from its sealed first-error
            receipt. No exception string, traceback, task body or path is projected here.
            """
            if normalized_type in {'worker_system_observability', 'system_observability'} and params.get('D_source_preflight') == 'original_ft2026_8_claimed_source_preflight_v7_shared180':
                run_D_source_preflight = None
                D_preflight_failure_projection = None
                D_preflight_projected_predicates = None
                D_preflight_safe_classes = None
                try:
                    from qf_d_ft2026_8_unadopted_preflight_v7 import run as run_D_source_preflight, failure_projection as D_preflight_failure_projection, PROJECTED_PREDICATES as D_preflight_projected_predicates, SAFE_EXCEPTION_CLASSES as D_preflight_safe_classes
                    return run_D_source_preflight(self, task)
                except Exception as error:
                    safe_classes = ('ValueError', 'OSError', 'FileNotFoundError', 'PermissionError', 'TimeoutError', 'KeyError', 'TypeError', 'RuntimeError', 'AttributeError', 'OverflowError', 'ModuleNotFoundError', 'ImportError')
                    if type(D_preflight_safe_classes) is frozenset:
                        safe_classes = D_preflight_safe_classes
                    exception_class = type(error).__name__ if type(error).__name__ in safe_classes else 'OTHER'
                    diagnostic = {
                        'schema': 'bounded_claimed_preflight_first_failure_v4',
                        'stage': 'ENTRY', 'predicate': 'UNAVAILABLE',
                        'exception_class': exception_class,
                        'first_failure_preserved': False, 'raw_error_exported': False,
                        'admission_issued': False, 'engine_started': False,
                        'native_child': None,
                    }
                    if D_preflight_failure_projection is not None:
                        try:
                            projected = D_preflight_failure_projection(self, task, error)
                            def bounded_native_child(value):
                                if value is None:
                                    return True
                                if type(value) is not dict or set(value) != {'schema', 'operation', 'root_ordinal', 'source_sha256', 'returncode', 'timeout', 'tree_exit_confirmed', 'process_outcome', 'child', 'source_recheck', 'raw_error_exported'}:
                                    return False
                                if not (value['schema'] == 'bounded_native_page_process_failure_v4'
                                    and value['operation'] in ('head', 'changes', 'directory', 'verify_roots', 'UNAVAILABLE')
                                    and (value['root_ordinal'] is None or type(value['root_ordinal']) is int and 0 <= value['root_ordinal'] <= 10)
                                    and type(value['source_sha256']) is str and len(value['source_sha256']) == 64
                                    and all(char in '0123456789abcdef' for char in value['source_sha256'])
                                    and (value['returncode'] is None or type(value['returncode']) is int and -2**31 <= value['returncode'] < 2**32)
                                    and (value['timeout'] is None or type(value['timeout']) is bool)
                                    and (value['tree_exit_confirmed'] is None or type(value['tree_exit_confirmed']) is bool)
                                    and value['process_outcome'] in ('UNAVAILABLE', 'RUNNER_EXCEPTION', 'TERMINAL_UNPROVEN', 'RESULT_SHAPE_UNKNOWN')
                                    and value['source_recheck'] in ('UNOBSERVED', 'MATCH', 'CHANGED')
                                    and value['raw_error_exported'] is False):
                                    return False
                                child = value['child']
                                if child is None:
                                    return True
                                from qf_d_project_native_pages_diagnostic_v7 import NATIVE_FAILURE_CODES
                                return (type(child) is dict and set(child) == {'schema', 'stage', 'operation', 'source_sha256', 'predicate', 'exception_class', 'raw_error_exported'}
                                    and child['schema'] == 'bounded_native_page_child_failure_v4'
                                    and child['stage'] in ('CHILD_ENTRY', 'CHILD_CONTRACT', 'CHILD_NATIVE', 'CHILD_TERMINAL')
                                    and child['operation'] == value['operation']
                                    and child['source_sha256'] == value['source_sha256']
                                    and child['predicate'] in NATIVE_FAILURE_CODES | {'D_DIAGNOSTIC_UNCLASSIFIED_EXCEPTION'}
                                    and child['exception_class'] in ('ValueError', 'ZoneInfoNotFoundError', 'FileNotFoundError', 'PermissionError', 'OSError', 'TimeoutError', 'KeyError', 'TypeError', 'ImportError', 'ModuleNotFoundError', 'JSONDecodeError', 'OTHER')
                                    and child['raw_error_exported'] is False)
                            # The runtime authenticates its own receipt/error identity and
                            # selects static predicate tokens. This checks its finite wire
                            # contract without reading a caller-supplied worker dictionary.
                            if (type(projected) is dict and set(projected) == set(diagnostic)
                                and projected['schema'] == diagnostic['schema']
                                and projected['stage'] in ('ENTRY', 'ENTRY_CONTRACT', 'CUSTODY', 'PACKAGE', 'SOURCE_PINS', 'STATE_LOCK', 'NATIVE_PAGES', 'CHECKPOINT', 'RESOURCE_OBSERVATION', 'COMPUTE_OBSERVATION', 'RESOURCE_PROJECTION', 'TERMINAL', 'UNAVAILABLE')
                                and type(D_preflight_projected_predicates) is frozenset
                                and projected['predicate'] in D_preflight_projected_predicates | {'UNAVAILABLE', 'UNMAPPED'}
                                and projected['exception_class'] == exception_class
                                and type(projected['first_failure_preserved']) is bool
                                and projected['raw_error_exported'] is False
                                and projected['admission_issued'] is False
                                and projected['engine_started'] is False):
                                if bounded_native_child(projected['native_child']):
                                    diagnostic = projected
                        except Exception:
                            # Projection failure cannot replace the original task failure.
                            pass
                    return {'status': 'failed', 'summary': 'D_claimed_source_preflight_held',
                        'details': {'exception_class': exception_class, 'error_text_exported': False,
                            'engine_started': False, 'admission_issued': False, 'automatic_retry': False,
                            'D_preflight_failure': diagnostic}, 'evidence_count': 0}
            """Method insertion before actual182's v3 branch; this is not a Worker overlay.

            The pinned runtime produces the nonsecret predicate from its sealed first-error
            receipt. No exception string, traceback, task body or path is projected here.
            """
            if normalized_type in {'worker_system_observability', 'system_observability'} and params.get('D_source_preflight') == 'original_ft2026_8_claimed_source_preflight_v6_shared180':
                run_D_source_preflight = None
                D_preflight_failure_projection = None
                D_preflight_projected_predicates = None
                D_preflight_safe_classes = None
                try:
                    from qf_d_ft2026_8_unadopted_preflight_v6 import run as run_D_source_preflight, failure_projection as D_preflight_failure_projection, PROJECTED_PREDICATES as D_preflight_projected_predicates, SAFE_EXCEPTION_CLASSES as D_preflight_safe_classes
                    return run_D_source_preflight(self, task)
                except Exception as error:
                    safe_classes = ('ValueError', 'OSError', 'FileNotFoundError', 'PermissionError', 'TimeoutError', 'KeyError', 'TypeError', 'RuntimeError', 'AttributeError', 'OverflowError', 'ModuleNotFoundError', 'ImportError')
                    if type(D_preflight_safe_classes) is frozenset:
                        safe_classes = D_preflight_safe_classes
                    exception_class = type(error).__name__ if type(error).__name__ in safe_classes else 'OTHER'
                    diagnostic = {
                        'schema': 'bounded_claimed_preflight_first_failure_v4',
                        'stage': 'ENTRY', 'predicate': 'UNAVAILABLE',
                        'exception_class': exception_class,
                        'first_failure_preserved': False, 'raw_error_exported': False,
                        'admission_issued': False, 'engine_started': False,
                        'native_child': None,
                    }
                    if D_preflight_failure_projection is not None:
                        try:
                            projected = D_preflight_failure_projection(self, task, error)
                            def bounded_native_child(value):
                                if value is None:
                                    return True
                                if type(value) is not dict or set(value) != {'schema', 'operation', 'root_ordinal', 'source_sha256', 'returncode', 'timeout', 'tree_exit_confirmed', 'process_outcome', 'child', 'source_recheck', 'raw_error_exported'}:
                                    return False
                                if not (value['schema'] == 'bounded_native_page_process_failure_v4'
                                    and value['operation'] in ('head', 'changes', 'directory', 'verify_roots', 'UNAVAILABLE')
                                    and (value['root_ordinal'] is None or type(value['root_ordinal']) is int and 0 <= value['root_ordinal'] <= 10)
                                    and type(value['source_sha256']) is str and len(value['source_sha256']) == 64
                                    and all(char in '0123456789abcdef' for char in value['source_sha256'])
                                    and (value['returncode'] is None or type(value['returncode']) is int and -2**31 <= value['returncode'] < 2**32)
                                    and (value['timeout'] is None or type(value['timeout']) is bool)
                                    and (value['tree_exit_confirmed'] is None or type(value['tree_exit_confirmed']) is bool)
                                    and value['process_outcome'] in ('UNAVAILABLE', 'RUNNER_EXCEPTION', 'TERMINAL_UNPROVEN', 'RESULT_SHAPE_UNKNOWN')
                                    and value['source_recheck'] in ('UNOBSERVED', 'MATCH', 'CHANGED')
                                    and value['raw_error_exported'] is False):
                                    return False
                                child = value['child']
                                if child is None:
                                    return True
                                from qf_d_project_native_pages_diagnostic_v6 import NATIVE_FAILURE_CODES
                                return (type(child) is dict and set(child) == {'schema', 'stage', 'operation', 'source_sha256', 'predicate', 'exception_class', 'raw_error_exported'}
                                    and child['schema'] == 'bounded_native_page_child_failure_v4'
                                    and child['stage'] in ('CHILD_ENTRY', 'CHILD_CONTRACT', 'CHILD_NATIVE', 'CHILD_TERMINAL')
                                    and child['operation'] == value['operation']
                                    and child['source_sha256'] == value['source_sha256']
                                    and child['predicate'] in NATIVE_FAILURE_CODES | {'D_DIAGNOSTIC_UNCLASSIFIED_EXCEPTION'}
                                    and child['exception_class'] in ('ValueError', 'ZoneInfoNotFoundError', 'FileNotFoundError', 'PermissionError', 'OSError', 'TimeoutError', 'KeyError', 'TypeError', 'ImportError', 'ModuleNotFoundError', 'JSONDecodeError', 'OTHER')
                                    and child['raw_error_exported'] is False)
                            # The runtime authenticates its own receipt/error identity and
                            # selects static predicate tokens. This checks its finite wire
                            # contract without reading a caller-supplied worker dictionary.
                            if (type(projected) is dict and set(projected) == set(diagnostic)
                                and projected['schema'] == diagnostic['schema']
                                and projected['stage'] in ('ENTRY', 'ENTRY_CONTRACT', 'CUSTODY', 'PACKAGE', 'SOURCE_PINS', 'STATE_LOCK', 'NATIVE_PAGES', 'CHECKPOINT', 'RESOURCE_OBSERVATION', 'COMPUTE_OBSERVATION', 'RESOURCE_PROJECTION', 'TERMINAL', 'UNAVAILABLE')
                                and type(D_preflight_projected_predicates) is frozenset
                                and projected['predicate'] in D_preflight_projected_predicates | {'UNAVAILABLE', 'UNMAPPED'}
                                and projected['exception_class'] == exception_class
                                and type(projected['first_failure_preserved']) is bool
                                and projected['raw_error_exported'] is False
                                and projected['admission_issued'] is False
                                and projected['engine_started'] is False):
                                if bounded_native_child(projected['native_child']):
                                    diagnostic = projected
                        except Exception:
                            # Projection failure cannot replace the original task failure.
                            pass
                    return {'status': 'failed', 'summary': 'D_claimed_source_preflight_held',
                        'details': {'exception_class': exception_class, 'error_text_exported': False,
                            'engine_started': False, 'admission_issued': False, 'automatic_retry': False,
                            'D_preflight_failure': diagnostic}, 'evidence_count': 0}
            """Method insertion before actual182's v3 branch; this is not a Worker overlay.

            The pinned runtime produces the nonsecret predicate from its sealed first-error
            receipt. No exception string, traceback, task body or path is projected here.
            """
            if normalized_type in {'worker_system_observability', 'system_observability'} and params.get('D_source_preflight') == 'original_ft2026_8_claimed_source_preflight_v5_shared180':
                run_D_source_preflight = None
                D_preflight_failure_projection = None
                D_preflight_projected_predicates = None
                D_preflight_safe_classes = None
                try:
                    from qf_d_ft2026_8_unadopted_preflight_v5 import run as run_D_source_preflight, failure_projection as D_preflight_failure_projection, PROJECTED_PREDICATES as D_preflight_projected_predicates, SAFE_EXCEPTION_CLASSES as D_preflight_safe_classes
                    return run_D_source_preflight(self, task)
                except Exception as error:
                    safe_classes = ('ValueError', 'OSError', 'FileNotFoundError', 'PermissionError', 'TimeoutError', 'KeyError', 'TypeError', 'RuntimeError', 'AttributeError', 'OverflowError', 'ModuleNotFoundError', 'ImportError')
                    if type(D_preflight_safe_classes) is frozenset:
                        safe_classes = D_preflight_safe_classes
                    exception_class = type(error).__name__ if type(error).__name__ in safe_classes else 'OTHER'
                    diagnostic = {
                        'schema': 'bounded_claimed_preflight_first_failure_v4',
                        'stage': 'ENTRY', 'predicate': 'UNAVAILABLE',
                        'exception_class': exception_class,
                        'first_failure_preserved': False, 'raw_error_exported': False,
                        'admission_issued': False, 'engine_started': False,
                        'native_child': None,
                    }
                    if D_preflight_failure_projection is not None:
                        try:
                            projected = D_preflight_failure_projection(self, task, error)
                            def bounded_native_child(value):
                                if value is None:
                                    return True
                                if type(value) is not dict or set(value) != {'schema', 'operation', 'root_ordinal', 'source_sha256', 'returncode', 'timeout', 'tree_exit_confirmed', 'process_outcome', 'child', 'source_recheck', 'raw_error_exported'}:
                                    return False
                                if not (value['schema'] == 'bounded_native_page_process_failure_v4'
                                    and value['operation'] in ('head', 'changes', 'directory', 'verify_roots', 'UNAVAILABLE')
                                    and (value['root_ordinal'] is None or type(value['root_ordinal']) is int and 0 <= value['root_ordinal'] <= 10)
                                    and type(value['source_sha256']) is str and len(value['source_sha256']) == 64
                                    and all(char in '0123456789abcdef' for char in value['source_sha256'])
                                    and (value['returncode'] is None or type(value['returncode']) is int and -2**31 <= value['returncode'] < 2**32)
                                    and (value['timeout'] is None or type(value['timeout']) is bool)
                                    and (value['tree_exit_confirmed'] is None or type(value['tree_exit_confirmed']) is bool)
                                    and value['process_outcome'] in ('UNAVAILABLE', 'RUNNER_EXCEPTION', 'TERMINAL_UNPROVEN', 'RESULT_SHAPE_UNKNOWN')
                                    and value['source_recheck'] in ('UNOBSERVED', 'MATCH', 'CHANGED')
                                    and value['raw_error_exported'] is False):
                                    return False
                                child = value['child']
                                if child is None:
                                    return True
                                from qf_d_project_native_pages_diagnostic_v5 import NATIVE_FAILURE_CODES
                                return (type(child) is dict and set(child) == {'schema', 'stage', 'operation', 'source_sha256', 'predicate', 'exception_class', 'raw_error_exported'}
                                    and child['schema'] == 'bounded_native_page_child_failure_v4'
                                    and child['stage'] in ('CHILD_ENTRY', 'CHILD_CONTRACT', 'CHILD_NATIVE', 'CHILD_TERMINAL')
                                    and child['operation'] == value['operation']
                                    and child['source_sha256'] == value['source_sha256']
                                    and child['predicate'] in NATIVE_FAILURE_CODES | {'D_DIAGNOSTIC_UNCLASSIFIED_EXCEPTION'}
                                    and child['exception_class'] in ('ValueError', 'ZoneInfoNotFoundError', 'FileNotFoundError', 'PermissionError', 'OSError', 'TimeoutError', 'KeyError', 'TypeError', 'ImportError', 'ModuleNotFoundError', 'JSONDecodeError', 'OTHER')
                                    and child['raw_error_exported'] is False)
                            # The runtime authenticates its own receipt/error identity and
                            # selects static predicate tokens. This checks its finite wire
                            # contract without reading a caller-supplied worker dictionary.
                            if (type(projected) is dict and set(projected) == set(diagnostic)
                                and projected['schema'] == diagnostic['schema']
                                and projected['stage'] in ('ENTRY', 'ENTRY_CONTRACT', 'CUSTODY', 'PACKAGE', 'SOURCE_PINS', 'STATE_LOCK', 'NATIVE_PAGES', 'CHECKPOINT', 'RESOURCE_OBSERVATION', 'COMPUTE_OBSERVATION', 'RESOURCE_PROJECTION', 'TERMINAL', 'UNAVAILABLE')
                                and type(D_preflight_projected_predicates) is frozenset
                                and projected['predicate'] in D_preflight_projected_predicates | {'UNAVAILABLE', 'UNMAPPED'}
                                and projected['exception_class'] == exception_class
                                and type(projected['first_failure_preserved']) is bool
                                and projected['raw_error_exported'] is False
                                and projected['admission_issued'] is False
                                and projected['engine_started'] is False):
                                if bounded_native_child(projected['native_child']):
                                    diagnostic = projected
                        except Exception:
                            # Projection failure cannot replace the original task failure.
                            pass
                    return {'status': 'failed', 'summary': 'D_claimed_source_preflight_held',
                        'details': {'exception_class': exception_class, 'error_text_exported': False,
                            'engine_started': False, 'admission_issued': False, 'automatic_retry': False,
                            'D_preflight_failure': diagnostic}, 'evidence_count': 0}
            """Method insertion before actual181's v3 branch; this is not a Worker overlay.

            The pinned runtime produces the nonsecret predicate from its sealed first-error
            receipt. No exception string, traceback, task body or path is projected here.
            """
            if normalized_type in {'worker_system_observability', 'system_observability'} and params.get('D_source_preflight') == 'original_ft2026_8_claimed_source_preflight_v4_shared180':
                run_D_source_preflight = None
                D_preflight_failure_projection = None
                D_preflight_projected_predicates = None
                D_preflight_safe_classes = None
                try:
                    from qf_d_ft2026_8_unadopted_preflight_v4 import run as run_D_source_preflight, failure_projection as D_preflight_failure_projection, PROJECTED_PREDICATES as D_preflight_projected_predicates, SAFE_EXCEPTION_CLASSES as D_preflight_safe_classes
                    return run_D_source_preflight(self, task)
                except Exception as error:
                    safe_classes = ('ValueError', 'OSError', 'FileNotFoundError', 'PermissionError', 'TimeoutError', 'KeyError', 'TypeError', 'RuntimeError', 'AttributeError', 'OverflowError', 'ModuleNotFoundError', 'ImportError')
                    if type(D_preflight_safe_classes) is frozenset:
                        safe_classes = D_preflight_safe_classes
                    exception_class = type(error).__name__ if type(error).__name__ in safe_classes else 'OTHER'
                    diagnostic = {
                        'schema': 'bounded_claimed_preflight_first_failure_v4',
                        'stage': 'ENTRY', 'predicate': 'UNAVAILABLE',
                        'exception_class': exception_class,
                        'first_failure_preserved': False, 'raw_error_exported': False,
                        'admission_issued': False, 'engine_started': False,
                        'native_child': None,
                    }
                    if D_preflight_failure_projection is not None:
                        try:
                            projected = D_preflight_failure_projection(self, task, error)
                            def bounded_native_child(value):
                                if value is None:
                                    return True
                                if type(value) is not dict or set(value) != {'schema', 'operation', 'root_ordinal', 'source_sha256', 'returncode', 'timeout', 'tree_exit_confirmed', 'process_outcome', 'child', 'source_recheck', 'raw_error_exported'}:
                                    return False
                                if not (value['schema'] == 'bounded_native_page_process_failure_v4'
                                    and value['operation'] in ('head', 'changes', 'directory', 'verify_roots', 'UNAVAILABLE')
                                    and (value['root_ordinal'] is None or type(value['root_ordinal']) is int and 0 <= value['root_ordinal'] <= 10)
                                    and type(value['source_sha256']) is str and len(value['source_sha256']) == 64
                                    and all(char in '0123456789abcdef' for char in value['source_sha256'])
                                    and (value['returncode'] is None or type(value['returncode']) is int and -2**31 <= value['returncode'] < 2**32)
                                    and (value['timeout'] is None or type(value['timeout']) is bool)
                                    and (value['tree_exit_confirmed'] is None or type(value['tree_exit_confirmed']) is bool)
                                    and value['process_outcome'] in ('UNAVAILABLE', 'RUNNER_EXCEPTION', 'TERMINAL_UNPROVEN', 'RESULT_SHAPE_UNKNOWN')
                                    and value['source_recheck'] in ('UNOBSERVED', 'MATCH', 'CHANGED')
                                    and value['raw_error_exported'] is False):
                                    return False
                                child = value['child']
                                if child is None:
                                    return True
                                from qf_d_project_native_pages_diagnostic_v4 import NATIVE_FAILURE_CODES
                                return (type(child) is dict and set(child) == {'schema', 'stage', 'operation', 'source_sha256', 'predicate', 'exception_class', 'raw_error_exported'}
                                    and child['schema'] == 'bounded_native_page_child_failure_v4'
                                    and child['stage'] in ('CHILD_ENTRY', 'CHILD_CONTRACT', 'CHILD_NATIVE', 'CHILD_TERMINAL')
                                    and child['operation'] == value['operation']
                                    and child['source_sha256'] == value['source_sha256']
                                    and child['predicate'] in NATIVE_FAILURE_CODES | {'D_DIAGNOSTIC_UNCLASSIFIED_EXCEPTION'}
                                    and child['exception_class'] in ('ValueError', 'ZoneInfoNotFoundError', 'FileNotFoundError', 'PermissionError', 'OSError', 'TimeoutError', 'KeyError', 'TypeError', 'ImportError', 'ModuleNotFoundError', 'JSONDecodeError', 'OTHER')
                                    and child['raw_error_exported'] is False)
                            # The runtime authenticates its own receipt/error identity and
                            # selects static predicate tokens. This checks its finite wire
                            # contract without reading a caller-supplied worker dictionary.
                            if (type(projected) is dict and set(projected) == set(diagnostic)
                                and projected['schema'] == diagnostic['schema']
                                and projected['stage'] in ('ENTRY', 'ENTRY_CONTRACT', 'CUSTODY', 'PACKAGE', 'SOURCE_PINS', 'STATE_LOCK', 'NATIVE_PAGES', 'CHECKPOINT', 'RESOURCE_OBSERVATION', 'COMPUTE_OBSERVATION', 'RESOURCE_PROJECTION', 'TERMINAL', 'UNAVAILABLE')
                                and type(D_preflight_projected_predicates) is frozenset
                                and projected['predicate'] in D_preflight_projected_predicates | {'UNAVAILABLE', 'UNMAPPED'}
                                and projected['exception_class'] == exception_class
                                and type(projected['first_failure_preserved']) is bool
                                and projected['raw_error_exported'] is False
                                and projected['admission_issued'] is False
                                and projected['engine_started'] is False):
                                if bounded_native_child(projected['native_child']):
                                    diagnostic = projected
                        except Exception:
                            # Projection failure cannot replace the original task failure.
                            pass
                    return {'status': 'failed', 'summary': 'D_claimed_source_preflight_held',
                        'details': {'exception_class': exception_class, 'error_text_exported': False,
                            'engine_started': False, 'admission_issued': False, 'automatic_retry': False,
                            'D_preflight_failure': diagnostic}, 'evidence_count': 0}
            if normalized_type in {'worker_system_observability', 'system_observability'} and 'D_source_preflight' in params:
                from qf_d_ft2026_8_unadopted_preflight_v3 import run as run_D_source_preflight
                try:
                    return run_D_source_preflight(self, task)
                except Exception as error:
                    return {'status': 'failed', 'summary': 'D_claimed_source_preflight_held', 'details': {'exception_class': type(error).__name__, 'error_text_exported': False, 'engine_started': False, 'admission_issued': False, 'automatic_retry': False}, 'evidence_count': 0}
            if (normalized_type in {"worker_system_observability", "system_observability"}
                    and "D_first_adopt" in params):
                from qf_d_first_adopt import run as run_D_first, held_result as D_first_held
                try:
                    return run_D_first(self, task)
                except Exception as error:
                    return D_first_held(error)
            if (normalized_type in {"worker_system_observability", "system_observability"}
                    and "D_forward_maintenance" in params):
                from qf_d_forward_maintenance import run as run_D_forward
                try:
                    return run_D_forward(self, task)
                except Exception as error:
                    return {"status": "failed", "summary": "D_forward_maintenance_held",
                        "details": {"exception_class": type(error).__name__,
                            "error_text_exported": False, "engine_started": False,
                            "admission_issued": False, "automatic_retry": False}, "evidence_count": 0}
            if (normalized_type in {"worker_system_observability", "system_observability"}
                    and params.get("D_storage_readonly") == "worker_D_local_facts_r2"):
                from qf_d_readonly_bootstrap import run as run_D_readonly
                try:
                    return run_D_readonly(self, task)
                except Exception as error:
                    return {"status": "failed", "summary": "D_readonly_bootstrap_held",
                            "details": {"engine_started": False, "admission_issued": False,
                                        "error_text_exported": False,
                                        "exception_class": type(error).__name__},
                            "evidence_count": 0}
            # Only the fixed claimed child control route; no D writer exemption.
            if (self.config.get("research_d_io_required")
                    and normalized_type in {"worker_supervisor_recovery_canary", "supervisor_recovery_canary"}):
                if (self.config.get("research_d_io_required") is True
                        and getattr(self, "_research_d_io", None) is None
                        and type(task) is dict
                        and task_type == normalized_type == "worker_supervisor_recovery_canary"
                        and task_id == "qf-r10r2-D-post-v6-child-recovery-20261015-001"
                        and task.get("target_node") == self.node_id == "local-01"
                        and self._startup_owner == "task_scheduler_worker_host"
                        and task.get("require_worker_version") == VERSION
                        and self.config.get("current_task") == task_id
                        and type(params) is dict
                        and set(params) == {"require_worker_version", "required_capabilities",
                            "live_forbidden", "deploy_forbidden", "research_only", "dry_run_forbidden",
                            "enforce_capabilities", "task_min_survival_seconds", "handler_schema"}
                        and params["require_worker_version"] == VERSION
                        and type(params["required_capabilities"]) is list
                        and params["required_capabilities"] == [
                            "worker_supervisor_recovery_canary_v1123_43",
                            "worker_transactional_supervisor_install_v1123_44",
                            "worker_preexit_host_handoff_v1123_44"]
                        and all(params[key] is True for key in ("live_forbidden", "deploy_forbidden",
                            "research_only", "dry_run_forbidden", "enforce_capabilities"))
                        and type(params["task_min_survival_seconds"]) is int
                        and params["task_min_survival_seconds"] == 900
                        and params["handler_schema"] == "worker_supervisor_recovery_canary_v1"
                        and type(getattr(self, "_current_claim_context", None)) is dict
                        and self._current_claim_context.get("task_id") == task_id
                        and type(self._runtime_instance_id) is str and bool(self._runtime_instance_id)
                        and self._current_claim_context.get("worker_generation") == self._runtime_instance_id
                        and task.get("worker_generation") == self._runtime_instance_id
                        and all(type(task.get(key)) is str and bool(task[key])
                            and type(self._current_claim_context.get(key)) is str
                            and task[key] == self._current_claim_context[key]
                            for key in ("claim_id", "lease_token"))):
                    with self._research_d_state_lock:
                        import qf_d_finite_positive_operational_bootstrap_v6 as _d_positive_control
                        _d_positive_control.require_active_state_clearable(self)
                    return self._execute_worker_supervisor_recovery_canary(task_id, params)
                return {"status": "failed", "summary": "post_v6_child_control_contract_rejected",
                        "details": {"automatic_retry": False, "engine_started": False,
                                    "admission_issued": False}, "evidence_count": 0}
            if self.config.get("research_d_io_required") and (
                    params.get("research_only") is True or normalized_type in {
                        "freqtrade_parameter_matrix", "parameter_matrix", "freqtrade_param_matrix",
                        "freqtrade_fee_sensitivity", "fee_sensitivity", "freqtrade_fee_matrix",
                        "freqtrade_bias_analysis", "freqtrade_walk_forward_validation",
                        "research_paired_calibration", "research_paired_result_recovery",
                        "deepseek_harness_real_research", "deepseek_harness_blind_hypothesis",
                    }) and normalized_type not in {
                        "freqtrade_min_backtest", "freqtrade_structured_backtest", "structured_backtest"}:
                return {"status": "failed", "summary": "research_D_writer_branch_not_covered",
                        "details": {"automatic_retry": False, "engine_started": False},
                        "evidence_count": 0}
            if normalized_type == "smoke_test":
                return self._execute_smoke_test(task_id, params)
            elif normalized_type in {"environment_check", "environmentcheck"}:
                return self._execute_environment_check(task_id, params)
            elif normalized_type in {"install_freqtrade_native_windows", "install_freqtrade", "freqtrade_install"}:
                return self._execute_install_freqtrade_native_windows(task_id, params)
            elif normalized_type in {"verify_freqtrade_install", "freqtrade_verify", "verify_freqtrade"}:
                return self._execute_verify_freqtrade_install(task_id, params)
            elif normalized_type == "freqtrade_basic_doctor":
                return self._execute_freqtrade_basic_doctor(task_id, params)
            elif normalized_type == "freqtrade_list_strategies":
                return self._execute_freqtrade_list_strategies(task_id, params)
            elif normalized_type == "freqtrade_create_sample_strategy":
                return self._execute_freqtrade_create_sample_strategy(task_id, params)
            elif normalized_type == "freqtrade_download_sample_data":
                return self._execute_freqtrade_download_sample_data(task_id, params)
            elif normalized_type in {"freqtrade_futures_data_continuity", "futures_data_continuity_check"}:
                return self._execute_freqtrade_futures_data_continuity(task_id, params)
            elif normalized_type in {"freqtrade_min_backtest", "freqtrade_structured_backtest", "structured_backtest"}:
                io = getattr(self, "_research_d_io", None)
                if io is None and self.config.get("research_d_io_required"):
                    raise RuntimeError("research_D_storage_consumer_not_bound")
                if io is not None:
                    with io.execution(task) as storage_decision:
                        result = self._execute_freqtrade_min_backtest(task_id, params)
                        result.setdefault("details", {})["D_storage_admission"] = storage_decision
                        return result
                return self._execute_freqtrade_min_backtest(task_id, params)
            elif normalized_type == "worker_paired_readiness":
                from qf_paired_readiness import execute
                return execute(self, task)
            elif normalized_type == "research_paired_calibration":
                from qf_paired_worker import execute
                return execute(self, task)
            elif normalized_type == "research_paired_result_recovery":
                from qf_paired_worker import recover
                return recover(self, task)
            elif normalized_type == "freqtrade_original_export_recovery":
                return self._execute_freqtrade_original_export_recovery(task_id, params, task=task)
            elif normalized_type in {"config_file_deploy", "deploy_config_file", "freqtrade_config_deploy"}:
                return self._execute_config_file_deploy(task_id, params)
            elif normalized_type in {"download_package", "deploy_package", "deploy_strategy_file", "strategy_file_deploy", "strategy_deploy"}:
                if self._looks_like_config_file_deploy(params):
                    return self._execute_config_file_deploy(task_id, params)
                return self._execute_download_package(task_id, params)
            elif normalized_type in {"freqtrade_dependency_check", "freqtrade_dependency_doctor", "freqtrade_install_dependency"}:
                return self._execute_freqtrade_dependency_check(task_id, params)
            elif normalized_type in {"worker_evidence_freshness_probe", "evidence_freshness_probe", "freshness_probe", "worker_health_evidence"}:
                return self._execute_worker_evidence_freshness_probe(task_id, params)
            elif normalized_type in {"freqtrade_parameter_matrix", "parameter_matrix", "freqtrade_param_matrix"}:
                return self._execute_freqtrade_parameter_matrix(task_id, params)
            elif normalized_type in {"freqtrade_fee_sensitivity", "fee_sensitivity", "freqtrade_fee_matrix"}:
                return self._execute_freqtrade_fee_sensitivity(task_id, params)
            elif normalized_type == "freqtrade_bias_analysis":
                return self._execute_freqtrade_bias_analysis(task_id, params)
            elif normalized_type == "freqtrade_walk_forward_validation":
                return self._execute_freqtrade_walk_forward_validation(task_id, params)
            elif normalized_type in {"freqai_capability_check", "freqai_capability", "freqai_check"}:
                return self._execute_freqai_capability_check(task_id, params)
            elif normalized_type == "freqtrade_dry_run_lifecycle":
                return self._execute_freqtrade_dry_run_lifecycle(task_id, params)
            elif normalized_type in {"worker_self_update", "self_update", "worker_update", "upgrade_worker"}:
                return self._execute_worker_self_update(task_id, params)
            elif normalized_type in {"worker_state_reset", "state_reset", "clear_stale_task"}:
                return self._execute_worker_state_reset(task_id, params)
            elif normalized_type in {"worker_startup_governance_check", "startup_governance_check", "startup_check"}:
                return self._execute_worker_startup_governance_check(task_id, params)
            elif normalized_type in {"worker_system_observability", "system_observability"}:
                if params.get("D_storage_readonly") == "worker_D_local_facts_r2":
                    io = getattr(self, "_research_d_io", None)
                    if io is None or not hasattr(io, "run_local_readonly_diagnostic"):
                        return {"status": "failed", "summary": "D_local_producer_binding_missing",
                                "details": {"engine_started": False}, "evidence_count": 0}
                    try:
                        return io.run_local_readonly_diagnostic(task)
                    except Exception as error:
                        return {"status": "failed", "summary": "D_local_readonly_observation_held",
                                "details": {"engine_started": False, "admission_issued": False,
                                            "error_text_exported": False,
                                            "exception_class": type(error).__name__},
                                "evidence_count": 0}
                return self._execute_worker_system_observability(task_id, params)
            elif normalized_type == "network_endpoint_p0_probe":
                return self._execute_network_endpoint_p0_probe(task_id, params)
            elif normalized_type == "deepseek_harness_attestation":
                return self._execute_deepseek_harness_attestation(task_id, params)
            elif normalized_type == "deepseek_harness_research_canary":
                return self._execute_deepseek_harness_research_canary(task_id, params)
            elif normalized_type == "deepseek_harness_real_research":
                return self._execute_deepseek_harness_real_research(task_id, params)
            elif normalized_type == "deepseek_harness_blind_hypothesis":
                return self._execute_deepseek_harness_blind_hypothesis(task_id, params)
            elif normalized_type == "deepseek_harness_profile_repair":
                return self._execute_deepseek_harness_profile_repair(task_id, params)
            elif normalized_type in {"worker_lease_continuity_canary", "lease_continuity_canary"}:
                return self._execute_worker_lease_continuity_canary(task_id, params)
            elif normalized_type in {"worker_supervisor_recovery_canary", "supervisor_recovery_canary"}:
                return self._execute_worker_supervisor_recovery_canary(task_id, params)
            elif normalized_type in {"worker_node_credential_activate", "node_credential_activate"}:
                return self._execute_worker_node_credential_activate(task_id, params)
            elif normalized_type == "backtest":
                return self._execute_placeholder(task_id, task_type, params)
            elif task_type == "hyperopt":
                return self._execute_placeholder(task_id, task_type, params)
            else:
                return {"status": "failed", "summary": f"Unknown type '{task_type}' — no handler available",
                        "details": {"task_type": task_type, "handler_missing": True}, "evidence_count": 0}
        except Exception as e:
            if (getattr(self, "_research_d_io", None) is not None
                    or self.config.get("research_d_io_required")) and str(task_type).lower().replace("-", "_") in {
                        "freqtrade_min_backtest", "freqtrade_structured_backtest", "structured_backtest"}:
                io = getattr(self, "_research_d_io", None)
                return {"status": "failed", "task_id": task_id,
                        "summary": "D_research_io_held_or_execution_failed", "evidence_count": 0,
                        "details": {"automatic_retry": False, "error_text_exported": False,
                                    "exception_class": type(e).__name__,
                                    "D_storage_admission": getattr(io, "last_decision", None),
                                    "storage_reservation_not_refunded": True}}
            if str(task_type).lower().replace("-", "_") in {
                "research_paired_calibration", "research_paired_result_recovery"
            }:
                return {"status": "failed", "task_id": task_id,
                        "summary": "paired_receiver_dispatch_rejected", "evidence_count": 0,
                        "details": {"schema": "qf_paired_preexecution_rejection_v1",
                                    "economic_authority_class": "NON_ECONOMIC_DIAGNOSTIC",
                                    "automatic_retry": False,
                                    "diagnostic": {"phase": "receiver_dispatch",
                                                   "check": "paired_receiver_unavailable",
                                                   "exception_class": type(e).__name__,
                                                   "exception_text_exported": False}}}
            error_info = {"task_id": task_id, "error": str(e), "traceback": traceback.format_exc(),
                          "timestamp": now_iso()}
            self.immunity.archive_error(task_id, error_info)
            return {"status": "failed", "summary": str(e),
                    "details": {"error_archived": True}, "evidence_count": 0}

    def _execute_smoke_test(self, task_id, params):
        ef = self.evidence_dir / f"smoke_{task_id}_{self.node_id}.json"
        data = {"task_id": task_id, "node_id": self.node_id, "display_name": self.display_name,
                "system_info": get_system_info(), "params": params, "timestamp": now_iso(),
                "version": VERSION, "load_mode": self.load_valve.current_mode.value,
                "message": f"Hello from {self.display_name}! Smoke test V1.1 passed."}
        ef.write_text(json.dumps(data, indent=2, ensure_ascii=False))
        self.upload_evidence(task_id, str(ef), "smoke_test")
        return {"status": "success", "summary": f"Smoke test passed — {ef.name}",
                "details": data, "evidence_count": 1}

    def _run_command(self, command, timeout=10):
        try:
            proc = subprocess.run(command, capture_output=True, text=True, timeout=timeout, shell=isinstance(command, str))
            output = (proc.stdout or proc.stderr or "").strip()
            return {"ok": proc.returncode == 0, "returncode": proc.returncode, "output": output[:1000]}
        except Exception as e:
            return {"ok": False, "returncode": None, "output": str(e)}

    def _powershell_version(self):
        for cmd in (["powershell", "-NoProfile", "-Command", "$PSVersionTable.PSVersion.ToString()"],
                    ["pwsh", "-NoProfile", "-Command", "$PSVersionTable.PSVersion.ToString()"]):
            result = self._run_command(cmd, timeout=8)
            if result["ok"] and result["output"]:
                return result["output"].splitlines()[0].strip()
        return "unknown"

    def _cpu_model(self):
        if platform.system() == "Windows":
            result = self._run_command(["powershell", "-NoProfile", "-Command", "(Get-CimInstance Win32_Processor | Select-Object -First 1 -ExpandProperty Name)"], timeout=10)
            if result["ok"] and result["output"]:
                return result["output"].splitlines()[0].strip()
        return platform.processor() or "unknown"

    def _windows_memory(self):
        return self._get_memory_full()[:2]

    def _is_command_available(self, command):
        return shutil.which(command) is not None

    def _check_docker(self):
        if not self._is_command_available("docker"):
            return {"available": False, "detail": "docker not on PATH"}
        result = self._run_command(["docker", "--version"], timeout=10)
        return {"available": bool(result["ok"]), "detail": result["output"] or "docker command failed"}

    def _check_wsl(self):
        if platform.system() != "Windows" or not self._is_command_available("wsl"):
            return {"available": False, "detail": "wsl not available"}
        result = self._run_command(["wsl", "--status"], timeout=12)
        return {"available": bool(result["ok"]), "detail": result["output"] or "wsl command failed"}

    def _recommend_freqtrade_method(self, docker_info, wsl_info):
        py = sys.version_info
        if docker_info.get("available"):
            return "docker"
        if wsl_info.get("available"):
            return "wsl"
        if py.major == 3 and py.minor >= 11:
            return "native_windows"
        return "unknown"

    def _download_small_probe(self, task_id):
        probe_path = self.evidence_dir / f"download_probe_{task_id}_{self.node_id}.json"
        try:
            req = Request(f"{self.api_url}/health", headers={"Accept": "application/json"}, method="GET")
            with urlopen(req, timeout=15) as resp:
                data = resp.read(4096)
            probe_path.write_bytes(data)
            return {"ok": True, "path": str(probe_path), "bytes": len(data)}
        except Exception as e:
            return {"ok": False, "path": str(probe_path), "error": str(e)}

    def _execute_environment_check(self, task_id, params):
        timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        ef = self.evidence_dir / f"environment_check_{self.node_id}_{timestamp}.json"
        total_mem, avail_mem = self._windows_memory()
        disk = shutil.disk_usage(self.work_dir)
        health = {"ok": False, "response": None}
        try:
            health = {"ok": True, "response": self.client.get("/health", timeout=15)}
        except Exception as e:
            health = {"ok": False, "error": str(e)}
        docker_info = self._check_docker()
        wsl_info = self._check_wsl()
        recommended = self._recommend_freqtrade_method(docker_info, wsl_info)
        can_install = recommended != "unknown"
        package_dir = Path(__file__).resolve().parent
        file_list = []
        try:
            file_list = sorted([p.name for p in package_dir.iterdir() if p.is_file()])
        except Exception:
            file_list = []
        data = {
            "task_id": task_id,
            "task_type": "environment_check",
            "node_id": self.node_id,
            "display_name": self.display_name,
            "timestamp": now_iso(),
            "params": params,
            "windows_version": platform.platform(),
            "cpu_model": self._cpu_model(),
            "cpu_core_count": os.cpu_count() or 0,
            "memory_total_gb": total_mem,
            "memory_available_gb": avail_mem,
            "disk_free_gb": round(disk.free / (1024 ** 3), 2),
            "disk_total_gb": round(disk.total / (1024 ** 3), 2),
            "python_version": platform.python_version(),
            "powershell_version": self._powershell_version(),
            "current_working_directory": str(Path.cwd()),
            "local_worker_client_file_list": file_list,
            "worker_config_path": str(self.config_path),
            "log_dir_path": str(self.log_dir),
            "evidence_dir_path": str(self.evidence_dir),
            "cloud_hub_api_health": health,
            "small_file_download_test": self._download_small_probe(task_id),
            "worker_runtime_status": self.load_valve.current_mode.value,
            "current_node_id": self.node_id,
            "current_mode": self.load_valve.current_mode.value,
            "docker": docker_info,
            "wsl": wsl_info,
            "can_install_freqtrade": can_install,
            "recommended_freqtrade_install_method": recommended,
            "version": VERSION,
        }
        ef.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        upload_result = self.upload_evidence(task_id, str(ef), "environment_check")
        upload_ok = upload_result.get("status") not in {"failed", "invalid_evidence"}
        status = "success" if health.get("ok") and upload_ok else "failed"
        summary = f"Environment check {'passed' if status == 'success' else 'completed with issues'} — {ef.name}; recommended_freqtrade_install_method={recommended}"
        return {
            "status": status,
            "task_id": task_id,
            "node_id": self.node_id,
            "evidence_file": str(ef),
            "summary": summary,
            "can_install_freqtrade": can_install,
            "recommended_freqtrade_install_method": recommended,
            "details": {
                "task_id": task_id,
                "node_id": self.node_id,
                "evidence_file": str(ef),
                "summary": summary,
                "can_install_freqtrade": can_install,
                "recommended_freqtrade_install_method": recommended,
                "upload_status": upload_result.get("status"),
                "health_ok": health.get("ok"),
                "docker_available": docker_info.get("available"),
                "wsl_available": wsl_info.get("available"),
                "python_version": platform.python_version(),
                "evidence": data,
            },
            "evidence_count": 1,
        }


    def _deepseek_harness_probe(self, mode, timeout=300, extra_args=None):
        helper = Path(__file__).resolve().with_name("deepseek_harness_canary.py")
        if not helper.exists():
            return {"returncode": 2, "stdout": "", "stderr": "deepseek_harness_canary.py_missing", "timeout": False}
        command = [sys.executable, str(helper), "--mode", mode]
        command.extend(str(value) for value in (extra_args or []))
        return self._run_process(command, cwd=helper.parent, timeout=timeout, capture_full=True)

    def _execute_deepseek_harness_attestation(self, task_id, params):
        if "maintenance_contract" in params:
            from qf_harness_maintenance import run_maintenance
            evidence = run_maintenance(task_id, params, worker=self)
            return self._finalize_light_evidence(
                task_id, "deepseek_harness_attestation", evidence, "deepseek_harness_attestation"
            )
        scope = params.get("attestation_scope", "legacy")
        if scope != "legacy":
            modes = {"effective_routing_v1": ("effective_routing", "qf_dsh_effective_routing_v1"),
                     "research_profile_v1": ("research_profile_attestation", "qf_research_profile_preflight_v1")}
            valid = (scope in modes
                     and params.get("expected_worker_version") == VERSION
                     and all(params.get(k) is True for k in
                             ("read_only", "no_model_call", "research_only", "trading_forbidden")))
            if not valid:
                return self._finalize_light_evidence(task_id, "deepseek_harness_attestation", {
                    "status_ok": False, "failure_reason": "bounded_routing_contract_required",
                    "no_model_call": True, "read_only": True,
                }, "deepseek_harness_attestation")
            mode, schema = modes[scope]
            probe = self._deepseek_harness_probe(mode, timeout=40)
            try:
                payload = json.loads(probe.get("_stdout_full") or probe.get("stdout") or "{}")
            except Exception:
                payload = {}
            ok = (probe.get("returncode") == 0 and isinstance(payload, dict)
                  and payload.get("schema_version") == schema
                  and payload.get("status_ok") is True and payload.get("no_model_call") is True
                  and payload.get("read_only") is True)
            return self._finalize_light_evidence(task_id, "deepseek_harness_attestation", {
                "status_ok": ok, "attestation_scope": scope, "worker_version": VERSION,
                "attestation": payload if isinstance(payload, dict) else {},
                "failure_reason": "" if ok else "bounded_runtime_observation_failed",
                "no_model_call": True, "read_only": True, "research_only": True,
                "trading_forbidden": True, "side_effects_forbidden": True,
                # Do not persist unsanitized stdout/stderr or parser diagnostics.
                "probe": {"returncode": probe.get("returncode"), "timeout": probe.get("timeout")},
            }, "deepseek_harness_attestation")
        probe = self._deepseek_harness_probe("attestation", timeout=45)
        try:
            payload = json.loads((probe.get("_stdout_full") or probe.get("stdout") or "").strip().splitlines()[-1])
        except Exception:
            payload = {}
        ok = probe.get("returncode") == 0 and bool(payload)
        evidence = {
            "task_type": "deepseek_harness_attestation",
            "official_repository": "deepseek-ai/deepseek-harness",
            "declared_release_tag": str(params.get("expected_release_tag") or "dsh-v0.1.1-rc.2"),
            "research_only": True,
            "live_forbidden": True,
            "trading_forbidden": True,
            "side_effects_forbidden": True,
            "probe": {k: v for k, v in probe.items() if k not in {"_stdout_full", "_stderr_full"}},
            "attestation": payload,
            "status_ok": ok,
            "failure_reason": "" if ok else "deepseek_harness_attestation_probe_failed",
        }
        return self._finalize_light_evidence(task_id, "deepseek_harness_attestation", evidence, "deepseek_harness_attestation")

    def _execute_deepseek_harness_profile_repair(self, task_id, params):
        """Restore only the dependency lock declared by the headless profile."""
        explicit = (
            params.get("repair_mode") == "declared_profile_frozen_reinstall"
            and params.get("research_only") is True
            and params.get("trading_forbidden") is True
            and params.get("network_install_authorized") is True
        )
        if not explicit:
            return self._finalize_light_evidence(task_id, "deepseek_harness_profile_repair", {
                "status_ok": False,
                "result_status": "failed",
                "failure_reason": "explicit_bounded_repair_contract_required",
                "research_only": True,
                "live_forbidden": True,
                "trading_forbidden": True,
                "no_trade_guard": True,
            }, "deepseek_harness_profile_repair")
        probe = self._deepseek_harness_probe("repair_profile", timeout=600)
        try:
            payload = json.loads(
                (probe.get("_stdout_full") or probe.get("stdout") or "")
                .strip().splitlines()[-1]
            )
        except Exception:
            payload = {}
        ok = probe.get("returncode") == 0 and payload.get("capability_proven") is True
        evidence = {
            "task_type": "deepseek_harness_profile_repair",
            "repair_contract": "declared_headless_profile_frozen_lockfile_reinstall_v1",
            "research_only": True,
            "live_forbidden": True,
            "trading_forbidden": True,
            "no_trade_guard": True,
            "probe": {k: v for k, v in probe.items() if k not in {"_stdout_full", "_stderr_full"}},
            "repair": payload,
            "status_ok": ok,
            "result_status": "success" if ok else "failed",
            "failure_reason": "" if ok else "deepseek_harness_profile_repair_failed",
        }
        return self._finalize_light_evidence(
            task_id,
            "deepseek_harness_profile_repair",
            evidence,
            "deepseek_harness_profile_repair",
        )

    def _execute_deepseek_harness_research_canary(self, task_id, params):
        if params.get("research_only") is not True or params.get("trading_forbidden") is not True:
            return self._finalize_light_evidence(task_id, "deepseek_harness_research_canary", {
                "status_ok": False,
                "result_status": "failed",
                "failure_reason": "research_only_and_trading_forbidden_must_be_explicit",
                "research_only": True,
                "live_forbidden": True,
                "trading_forbidden": True,
            }, "deepseek_harness_research_canary")
        probe = self._deepseek_harness_probe("headless_canary", timeout=300)
        try:
            payload = json.loads((probe.get("_stdout_full") or probe.get("stdout") or "").strip().splitlines()[-1])
        except Exception:
            payload = {}
        ok = probe.get("returncode") == 0 and bool(payload.get("capability_proven"))
        evidence = {
            "task_type": "deepseek_harness_research_canary",
            "official_repository": "deepseek-ai/deepseek-harness",
            "declared_release_tag": str(params.get("expected_release_tag") or "dsh-v0.1.1-rc.2"),
            "fixture_id": "qf-dsh-fixed-microstructure-fixture-v1",
            "research_only": True,
            "live_forbidden": True,
            "trading_forbidden": True,
            "no_exchange_data": True,
            "no_trade_guard": True,
            "probe": {k: v for k, v in probe.items() if k not in {"_stdout_full", "_stderr_full"}},
            "canary": payload,
            "status_ok": ok,
            "failure_reason": "" if ok else str(payload.get("failure_reason") or "deepseek_harness_headless_canary_failed"),
        }
        return self._finalize_light_evidence(task_id, "deepseek_harness_research_canary", evidence, "deepseek_harness_research_canary")

    def _execute_deepseek_harness_real_research(self, task_id, params):
        """Run one non-fixture, research-only model call with bound input lineage."""
        from deepseek_harness_canary import (
            real_research_input_errors, real_research_response_errors, received_artifact_hash, profile_proof_valid,
        )
        research_only = params.get("research_only") is True
        trading_forbidden = params.get("trading_forbidden") is True
        artifact = params.get("input_artifact")
        missing = []
        if not research_only:
            missing.append("research_only")
        if not trading_forbidden:
            missing.append("trading_forbidden")
        if not isinstance(artifact, dict):
            missing.append("input_artifact")
        else:
            for key in ("source_artifact_sha256", "observed_at_utc", "market_type", "asset", "observations"):
                if not artifact.get(key):
                    missing.append(f"input_artifact.{key}")
            if artifact.get("fixture_id") or artifact.get("is_fixture") is True:
                missing.append("non_fixture_guard")
        if missing:
            return self._finalize_light_evidence(task_id, "deepseek_harness_real_research", {
                "status_ok": False, "result_status": "failed",
                "failure_reason": "research_contract_invalid",
                "missing": missing, "research_only": True,
                "live_forbidden": True, "trading_forbidden": True,
            }, "deepseek_harness_real_research")

        request = {
            "task_id": task_id,
            "research_request": str(params.get("research_request") or "Classify the supplied market mechanism and state falsifiers; abstain when evidence is insufficient."),
            "input_artifact": artifact,
            "freqtrade_reference": params.get("freqtrade_reference") or {},
            "challenge_nonce": str(params.get("challenge_nonce") or uuid.uuid4().hex),
        }
        input_errors = real_research_input_errors(request)
        if input_errors:
            return self._finalize_light_evidence(task_id, "deepseek_harness_real_research", {
                "status_ok": False, "result_status": "failed",
                "failure_reason": "research_contract_invalid", "input_errors": input_errors,
                "research_only": True, "live_forbidden": True, "trading_forbidden": True,
            }, "deepseek_harness_real_research")
        input_dir = self.work_dir / "deepseek_research_inputs"
        input_dir.mkdir(parents=True, exist_ok=True)
        input_path = input_dir / f"{task_id}.json"
        self._safe_write_json(input_path, request)
        input_bytes = input_path.read_bytes()
        input_sha = hashlib.sha256(input_bytes).hexdigest()
        probe = self._deepseek_harness_probe(
            "real_research", timeout=300,
            extra_args=["--input-json", str(input_path)],
        )
        try:
            raw_payload = json.loads((probe.get("_stdout_full") or probe.get("stdout") or "").strip().splitlines()[-1])
        except Exception:
            raw_payload = {}
        if not isinstance(raw_payload, dict):
            raw_payload = {}
        # This local helper envelope is hash-bound, not independently signed.
        model_payload = raw_payload.get("parsed_response")
        if not isinstance(model_payload, dict):
            model_payload = {}
        schema_errors = real_research_response_errors(model_payload)
        schema_ok = not schema_errors
        nonce_ok = model_payload.get("challenge_nonce") == request["challenge_nonce"]
        nonfixture_ok = (
            isinstance(raw_payload, dict)
            and raw_payload.get("non_fixture_guard") is True
            and model_payload.get("non_fixture_guard") is True
        )
        run_ok = probe.get("returncode") == 0 and not probe.get("timeout")
        usage = raw_payload.get("usage") if isinstance(raw_payload.get("usage"), dict) else {}
        usage_records = usage.get("usage_records")
        usage_ok = type(usage_records) is int and usage_records > 0
        helper_run = raw_payload.get("run") if isinstance(raw_payload.get("run"), dict) else {}
        helper_ok = (raw_payload.get("capability_proven") is True
                     and raw_payload.get("status_ok") is True
                     and raw_payload.get("response_schema_valid") is True
                     and helper_run.get("returncode") == 0 and not helper_run.get("timeout"))
        input_binding_ok = (
            raw_payload.get("input_request_sha256") == input_sha
            and raw_payload.get("received_artifact_sha256") == received_artifact_hash(artifact)
            and raw_payload.get("source_artifact_sha256") == artifact["source_artifact_sha256"]
            and model_payload.get("input_request_sha256") == input_sha
        )
        profile_ok = profile_proof_valid(helper_run.get("profile_proof"), input_sha,
                                        request["challenge_nonce"], raw_payload.get("prompt_sha256"),
                                        helper_run.get("stdout_sha256"))
        cost_status = "OBSERVABLE" if usage_ok else "UNOBSERVABLE"
        ok = run_ok and helper_ok and schema_ok and nonce_ok and nonfixture_ok and usage_ok and input_binding_ok and profile_ok
        output_sha = hashlib.sha256(json.dumps(model_payload, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()
        envelope_sha = hashlib.sha256(json.dumps(raw_payload, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()
        evidence = {
            "task_type": "deepseek_harness_real_research",
            "official_repository": "deepseek-ai/deepseek-harness",
            "declared_release_tag": str(params.get("expected_release_tag") or "dsh-v0.1.1-rc.2"),
            "research_only": True, "live_forbidden": True, "trading_forbidden": True,
            "no_exchange_data": True, "no_trade_guard": True,
            "non_fixture_guard": nonfixture_ok,
            "input_artifact": artifact,
            "input_request_sha256": input_sha,
            "input_binding_valid": input_binding_ok,
            "received_artifact_sha256": received_artifact_hash(artifact),
            "source_hash_semantics": "producer_claim_not_raw_source_verification",
            "helper_execution_valid": helper_ok,
            "research_profile_guard_valid": profile_ok,
            "model_output_sha256": output_sha,
            "output_envelope_sha256": envelope_sha,
            "challenge_nonce_match": nonce_ok,
            "response_schema_valid": schema_ok,
            "response_schema_errors": schema_errors,
            "model_output_capture_contract": raw_payload.get("model_output_capture_contract"),
            "probe_capture_contract": "full_private_stdout_bounded_public_tail_v1",
            "stderr_present": bool(probe.get("stderr") or probe.get("_stderr_full") or raw_payload.get("stderr_present")),
            "probe": {k: v for k, v in probe.items() if k not in {"_stdout_full", "_stderr_full"}},
            "research_artifact": raw_payload,
            "model_response": model_payload,
            "usage": usage,
            "model_usage_observable": usage_ok,
            "usage_observation_source": "deepseek_harness_session_persistence_jsonl",
            "cost_status": cost_status,
            "economic_value_status": "NOT_QUALIFIED_COST_UNOBSERVABLE" if cost_status != "OBSERVABLE" else "RESEARCH_ONLY_NOT_TRADING_EVIDENCE",
            "status_ok": ok,
            "failure_reason": "" if ok else "real_research_contract_failed",
        }
        return self._finalize_light_evidence(task_id, "deepseek_harness_real_research", evidence, "deepseek_harness_real_research")

    def _execute_deepseek_harness_blind_hypothesis(self, task_id, params):
        """Generate a bounded hypothesis without exposing any future outcome."""
        research_only = params.get("research_only") is True
        trading_forbidden = params.get("trading_forbidden") is True
        artifact = params.get("input_artifact")
        allowed_operators = params.get("allowed_operators")
        allowed_responses = params.get("allowed_responses")
        allowed_horizons = params.get("allowed_horizons_hours")
        escrow_sha = str(params.get("validation_escrow_sha256") or "")
        protocol = str(params.get("protocol") or "")
        missing = []
        if not research_only:
            missing.append("research_only")
        if not trading_forbidden:
            missing.append("trading_forbidden")
        if protocol != "v81_blind_hypothesis_v1":
            missing.append("protocol")
        if not isinstance(artifact, dict):
            missing.append("input_artifact")
        else:
            for key in ("source_artifact_sha256", "observed_at_utc", "market_type", "asset"):
                if not artifact.get(key):
                    missing.append(f"input_artifact.{key}")
            schema_version = str(artifact.get("schema_version") or "")
            if schema_version == "v81_outcome_blind_market_packet_v1":
                if not isinstance(artifact.get("observations"), list) or not artifact.get("observations"):
                    missing.append("input_artifact.observations")
            elif schema_version == "v81_outcome_blind_market_packet_v2":
                summary = artifact.get("visible_summary")
                if not isinstance(summary, dict):
                    missing.append("input_artifact.visible_summary")
                else:
                    if int(summary.get("window_event_count") or 0) <= 0:
                        missing.append("input_artifact.visible_summary.window_event_count")
                    if not isinstance(summary.get("operators"), dict) or not summary.get("operators"):
                        missing.append("input_artifact.visible_summary.operators")
            else:
                missing.append("input_artifact.schema_version")
            if artifact.get("fixture_id") or artifact.get("is_fixture") is True:
                missing.append("non_fixture_guard")
        if not isinstance(allowed_operators, list) or not allowed_operators:
            missing.append("allowed_operators")
        if not isinstance(allowed_responses, list) or not allowed_responses:
            missing.append("allowed_responses")
        if not isinstance(allowed_horizons, list) or not allowed_horizons:
            missing.append("allowed_horizons_hours")
        if len(escrow_sha) != 64:
            missing.append("validation_escrow_sha256")

        forbidden = ("subsequent_return", "forward_return", "future_return", "realized_return", "profit", "pnl", "outcome", "target_label", "trade_result")
        leakage_paths = []
        def find_leaks(value, path="$"):
            if isinstance(value, dict):
                for key, child in value.items():
                    normalized = str(key).strip().lower().replace("-", "_")
                    child_path = f"{path}.{key}"
                    if normalized.startswith("ret_") or any(part in normalized for part in forbidden):
                        leakage_paths.append(child_path)
                    else:
                        find_leaks(child, child_path)
            elif isinstance(value, list):
                for index, child in enumerate(value):
                    find_leaks(child, f"{path}[{index}]")
        if isinstance(artifact, dict):
            find_leaks(artifact)
        if leakage_paths:
            missing.append("outcome_blind_input_gate")
        if missing:
            return self._finalize_light_evidence(task_id, "deepseek_harness_blind_hypothesis", {
                "status_ok": False, "result_status": "failed",
                "failure_reason": "blind_hypothesis_contract_invalid",
                "missing": sorted(set(missing)),
                "outcome_leakage_paths": leakage_paths[:32],
                "research_only": True, "live_forbidden": True,
                "trading_forbidden": True, "no_trade_guard": True,
            }, "deepseek_harness_blind_hypothesis")

        request = {
            "protocol": protocol,
            "task_id": task_id,
            "research_request": str(params.get("research_request") or "Select one independently falsifiable economic mechanism or abstain."),
            "input_artifact": artifact,
            "allowed_operators": allowed_operators,
            "allowed_responses": allowed_responses,
            "allowed_horizons_hours": allowed_horizons,
            "validation_escrow_sha256": escrow_sha,
            "challenge_nonce": str(params.get("challenge_nonce") or uuid.uuid4().hex),
        }
        input_dir = self.work_dir / "deepseek_research_inputs"
        input_dir.mkdir(parents=True, exist_ok=True)
        input_path = input_dir / f"{task_id}.json"
        self._safe_write_json(input_path, request)
        input_sha = hashlib.sha256(input_path.read_bytes()).hexdigest()
        probe = self._deepseek_harness_probe(
            "blind_hypothesis", timeout=300,
            extra_args=["--input-json", str(input_path)],
        )
        try:
            raw_payload = json.loads((probe.get("_stdout_full") or probe.get("stdout") or "").strip().splitlines()[-1])
        except Exception:
            raw_payload = {}
        model_payload = raw_payload.get("parsed_response") if isinstance(raw_payload, dict) else {}
        if not isinstance(model_payload, dict):
            model_payload = {}
        usage = raw_payload.get("usage") if isinstance(raw_payload.get("usage"), dict) else {}
        required = {"mechanism_class", "economic_rationale", "operator_id", "response", "horizon_hours", "direction", "hypothesis", "falsifiers", "independent_test_requirements", "data_requirements", "minimum_events", "abstain", "evidence_used", "uncertainty", "challenge_nonce", "non_fixture_guard", "outcome_blind_guard"}
        schema_ok = required.issubset(model_payload)
        nonce_ok = model_payload.get("challenge_nonce") == request["challenge_nonce"]
        usage_ok = int(usage.get("usage_records") or 0) > 0
        helper_ok = raw_payload.get("capability_proven") is True and raw_payload.get("outcome_blind_guard") is True
        escrow_ok = raw_payload.get("validation_escrow_sha256") == escrow_sha
        run_ok = probe.get("returncode") == 0 and not probe.get("timeout") and not probe.get("stderr")
        ok = run_ok and helper_ok and schema_ok and nonce_ok and usage_ok and escrow_ok
        output_sha = hashlib.sha256(json.dumps(model_payload, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()
        envelope_sha = hashlib.sha256(json.dumps(raw_payload, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()
        evidence = {
            "task_type": "deepseek_harness_blind_hypothesis",
            "protocol": protocol,
            "official_repository": "deepseek-ai/deepseek-harness",
            "declared_release_tag": str(params.get("expected_release_tag") or "dsh-v0.1.1-rc.2"),
            "research_only": True, "live_forbidden": True,
            "trading_forbidden": True, "no_exchange_data": True,
            "no_trade_guard": True, "non_fixture_guard": True,
            "outcome_blind_guard": raw_payload.get("outcome_blind_guard") is True,
            "outcome_leakage_paths": raw_payload.get("outcome_leakage_paths") or [],
            "input_artifact": artifact,
            "input_request_sha256": input_sha,
            "validation_escrow_sha256": escrow_sha,
            "hypothesis_contract_sha256": raw_payload.get("hypothesis_contract_sha256"),
            "prompt_transport_contract": raw_payload.get("prompt_transport_contract"),
            "model_output_capture_contract": raw_payload.get("model_output_capture_contract"),
            "probe_capture_contract": "full_private_stdout_bounded_public_tail_v1",
            "model_output_sha256": output_sha,
            "output_envelope_sha256": envelope_sha,
            "challenge_nonce_match": nonce_ok,
            "response_schema_valid": schema_ok,
            "bounded_operator_valid": raw_payload.get("bounded_operator_valid") is True,
            "bounded_response_valid": raw_payload.get("bounded_response_valid") is True,
            "bounded_horizon_valid": raw_payload.get("bounded_horizon_valid") is True,
            "probe": {k: v for k, v in probe.items() if k not in {"_stdout_full", "_stderr_full"}},
            "research_artifact": raw_payload,
            "model_response": model_payload,
            "usage": usage,
            "model_usage_observable": usage_ok,
            "usage_observation_source": "deepseek_harness_session_persistence_jsonl",
            "economic_value_status": "PRECOMMITTED_HYPOTHESIS_PENDING_DETERMINISTIC_VALIDATION",
            "status_ok": ok,
            "failure_reason": "" if ok else "blind_hypothesis_execution_contract_failed",
        }
        return self._finalize_light_evidence(task_id, "deepseek_harness_blind_hypothesis", evidence, "deepseek_harness_blind_hypothesis")

    def _url_available(self, url, timeout=15):
        try:
            request = Request(url, headers={"User-Agent": "quant-fabric-worker/1.1"})
            with urlopen(request, timeout=timeout) as response:
                return 200 <= int(getattr(response, "status", 200)) < 500
        except Exception:
            return False

    def _find_python_launcher(self):
        candidates = [["py", "-3.11"], ["py", "-3"], ["python"], [sys.executable]]
        for candidate in candidates:
            try:
                result = subprocess.run(candidate + ["--version"], capture_output=True, text=True, timeout=15)
                if result.returncode == 0:
                    return candidate
            except Exception:
                continue
        return [sys.executable]

    def _run_process(self, command, cwd=None, timeout=120, env=None, capture_full=False):
        io = getattr(self, "_research_d_io", None)
        if io is not None and io.active:
            env = io.child_environment(env)
            cwd = io.active_path("task")
        started = now_iso()
        try:
            result = subprocess.run(command, cwd=str(cwd) if cwd else None, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
            payload = {
                "command": " ".join(str(x) for x in command),
                "cwd": str(cwd) if cwd else None,
                "started_at": started,
                "finished_at": now_iso(),
                "returncode": result.returncode,
                "stdout": (result.stdout or "")[-12000:],
                "stderr": (result.stderr or "")[-12000:],
                "timeout": False,
            }
            if capture_full:
                payload["_stdout_full"] = result.stdout or ""
                payload["_stderr_full"] = result.stderr or ""
            return payload
        except subprocess.TimeoutExpired as exc:
            payload = {
                "command": " ".join(str(x) for x in command),
                "cwd": str(cwd) if cwd else None,
                "started_at": started,
                "finished_at": now_iso(),
                "returncode": 124,
                "stdout": (exc.stdout or "")[-12000:] if isinstance(exc.stdout, str) else "",
                "stderr": (exc.stderr or "")[-12000:] if isinstance(exc.stderr, str) else "",
                "timeout": True,
            }
            if capture_full:
                payload["_stdout_full"] = (exc.stdout or "") if isinstance(exc.stdout, str) else ""
                payload["_stderr_full"] = (exc.stderr or "") if isinstance(exc.stderr, str) else ""
            return payload
        except Exception as exc:
            return {
                "command": " ".join(str(x) for x in command),
                "cwd": str(cwd) if cwd else None,
                "started_at": started,
                "finished_at": now_iso(),
                "returncode": 1,
                "stdout": "",
                "stderr": str(exc),
                "timeout": False,
            }

    def _safe_write_json(self, path, payload):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    def _download_freqtrade_zip(self, repo_dir, log_steps):
        zip_url = "https://github.com/freqtrade/freqtrade/archive/refs/heads/stable.zip"
        tmp_zip = repo_dir.parent / "freqtrade_stable.zip"
        tmp_extract = repo_dir.parent / "freqtrade_zip_extract"
        preserved_venv = repo_dir.parent / "freqtrade_venv_preserved"
        if tmp_extract.exists():
            shutil.rmtree(tmp_extract, ignore_errors=True)
        if preserved_venv.exists():
            shutil.rmtree(preserved_venv, ignore_errors=True)
        existing_venv = repo_dir / ".venv"
        if existing_venv.exists():
            shutil.move(str(existing_venv), str(preserved_venv))
            log_steps.append({"step": "preserve_existing_freqtrade_venv", "status": "success"})
        if repo_dir.exists():
            shutil.rmtree(repo_dir, ignore_errors=True)
        request = Request(zip_url, headers={"User-Agent": "quant-fabric-worker/1.1"})
        with urlopen(request, timeout=120) as response:
            tmp_zip.write_bytes(response.read())
        with zipfile.ZipFile(tmp_zip, "r") as archive:
            archive.extractall(tmp_extract)
        extracted = next(tmp_extract.glob("freqtrade-*"), None)
        if not extracted:
            raise RuntimeError("Downloaded Freqtrade zip did not contain expected folder")
        shutil.move(str(extracted), str(repo_dir))
        if preserved_venv.exists():
            shutil.move(str(preserved_venv), str(repo_dir / ".venv"))
            log_steps.append({"step": "restore_existing_freqtrade_venv", "status": "success"})
        shutil.rmtree(tmp_extract, ignore_errors=True)
        tmp_zip.unlink(missing_ok=True)
        log_steps.append({"step": "download_official_github_zip", "url": zip_url, "status": "success"})

    def _freqtrade_process_snapshot(self):
        ps_cmd = [
            "powershell",
            "-NoProfile",
            "-Command",
                "$selfPid = $PID; Get-CimInstance Win32_Process | Where-Object { $_.ProcessId -ne $selfPid -and (($_.Name -match 'freqtrade') -or ($_.CommandLine -match 'freqtrade(\\.exe)?')) } | Select-Object ProcessId,Name,CommandLine | ConvertTo-Json -Depth 3"
        ]
        result = self._run_process(ps_cmd, timeout=30)
        stdout = (result.get("stdout") or "").strip()
        running = bool(stdout) and stdout not in ["null", "[]"]
        return {"running": running, "raw": stdout[-4000:], "probe": result}

    def _is_example_or_template_config(self, path):
        lowered_parts = [str(part).lower() for part in path.parts]
        ignored_dirs = {"doc", "docs", "example", "examples", "template", "templates"}
        if any(part in ignored_dirs for part in lowered_parts):
            return True
        name = path.name.lower()
        if name in {"example_config.json"}:
            return True
        if name.endswith(".example.json") or ".example." in name:
            return True
        if "example" in name or "template" in name or "sample" in name:
            return True
        return False

    def _is_placeholder_secret_value(self, value):
        if value is None:
            return True
        if not isinstance(value, (str, int, float, bool)):
            return True
        text = str(value).strip().strip('"').strip("'").lower()
        if not text or text in {"null", "none", "false"}:
            return True
        placeholders = {
            "your_exchange_key",
            "your_binance_api_key_here",
            "your_exchange_secret",
            "your_api_key",
            "your_api_secret",
            "placeholder",
            "changeme",
            "change_me",
            "api_key_here",
            "api_secret_here",
        }
        if text in placeholders:
            return True
        placeholder_tokens = ["your_", "_here", "placeholder", "changeme", "change_me", "example", "sample", "<", ">"]
        return any(token in text for token in placeholder_tokens)

    def _real_runtime_config_candidates(self, install_base):
        candidates = []
        seen = set()
        user_data = install_base / "user_data"
        explicit = [
            user_data / "config.json",
            install_base / "config.json",
        ]
        for path in explicit:
            if path.exists() and path.is_file():
                candidates.append(path)
                seen.add(str(path).lower())
        for pattern_base, pattern in [
            (user_data, "*.json"),
            (user_data / "configs", "*.json"),
            (install_base, "user_data*.json"),
        ]:
            if not pattern_base.exists():
                continue
            for path in sorted(pattern_base.glob(pattern)):
                key = str(path).lower()
                if path.is_file() and key not in seen:
                    candidates.append(path)
                    seen.add(key)
        return [path for path in candidates if not self._is_example_or_template_config(path)]

    def _json_has_real_exchange_secret(self, obj):
        sensitive_names = {"key", "secret", "api_key", "api_secret", "exchange_key", "exchange_secret"}
        matches = []

        def inspect_exchange(value, prefix="exchange"):
            if isinstance(value, dict):
                for key, child in value.items():
                    key_text = str(key).lower()
                    child_prefix = f"{prefix}.{key}"
                    if key_text in sensitive_names and not self._is_placeholder_secret_value(child):
                        matches.append(child_prefix)
                    elif isinstance(child, (dict, list)):
                        inspect_exchange(child, child_prefix)
            elif isinstance(value, list):
                for idx, child in enumerate(value):
                    inspect_exchange(child, f"{prefix}[{idx}]")

        if isinstance(obj, dict):
            exchange = obj.get("exchange")
            if isinstance(exchange, dict):
                inspect_exchange(exchange)
            # Some minimal configs put key/secret at top level; check only these
            # exact sensitive names to avoid matching unrelated examples/docs.
            for key, value in obj.items():
                if str(key).lower() in sensitive_names and not self._is_placeholder_secret_value(value):
                    matches.append(str(key))
        return matches

    def _text_has_real_exchange_secret(self, text):
        matches = []
        pattern = re.compile(r'"(key|secret|api_key|api_secret|exchange_key|exchange_secret)"\s*:\s*(null|"[^"]*")', re.I)
        for match in pattern.finditer(text):
            raw_value = match.group(2)
            if raw_value.lower() == "null":
                value = None
            else:
                value = raw_value.strip('"')
            if not self._is_placeholder_secret_value(value):
                matches.append(match.group(1))
        return matches

    def _trading_key_scan(self, install_base):
        candidates = self._real_runtime_config_candidates(install_base)
        scan = {
            "configured": False,
            "scanned_files": [str(path) for path in candidates],
            "matched_files": [],
            "ignored_rules": [
                "config*.example.json",
                "*.example.json",
                "example_config.json",
                "docs/examples/templates directories",
                "your_exchange_key",
                "your_binance_api_key_here",
                "your_exchange_secret",
                "your_api_key",
                "placeholder",
                "empty string",
                "null",
            ],
        }
        for path in candidates:
            try:
                text = path.read_text(encoding="utf-8", errors="ignore")
            except Exception as exc:
                scan["matched_files"].append({"path": str(path), "error": str(exc), "real_secret": False})
                continue
            matches = []
            try:
                matches = self._json_has_real_exchange_secret(json.loads(text))
            except Exception:
                matches = self._text_has_real_exchange_secret(text)
            if matches:
                scan["configured"] = True
                scan["matched_files"].append({"path": str(path), "fields": matches, "real_secret": True})
        return scan

    def _trading_keys_configured(self, install_base):
        return bool(self._trading_key_scan(install_base).get("configured"))

    def _freqtrade_versions_match(self, checks, expected_version):
        expected = str(expected_version or "").strip().lower()
        if not expected:
            return True
        core = str(checks.get("freqtrade_version") or "").lower()
        client = str(checks.get("freqtrade_client_version") or "").lower()
        return expected in core and expected in client

    def _execute_install_freqtrade_native_windows(self, task_id, params):
        if "versioned_upgrade" in params:
            from qf_freqtrade_staged_upgrade import execute_staged_upgrade

            evidence = execute_staged_upgrade(
                task_id, params,
                self.config.get("freqtrade_staged_upgrade", {}),
                run_process=self._run_process,
                worker=self,
            )
            return self._finalize_light_evidence(
                task_id, "freqtrade_install", evidence, "freqtrade_install"
            )

        timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        node_id = self.node_id
        install_base = Path(params.get("install_path") or r"C:\quant-fabric\freqtrade")
        repo_dir = install_base / "freqtrade"
        venv_path = repo_dir / ".venv"
        user_data_path = install_base / "user_data"
        logs_path = install_base / "logs"
        reports_path = install_base / "reports"
        evidence_file = self.evidence_dir / f"freqtrade_install_{node_id}_{timestamp}.json"
        pip_freeze_path = reports_path / f"pip_freeze_{node_id}_{timestamp}.txt"
        install_log_path = logs_path / f"freqtrade_install_{node_id}_{timestamp}.log"
        github_repo = "https://github.com/freqtrade/freqtrade.git"
        github_web = "https://github.com/freqtrade/freqtrade"
        pypi_simple = "https://pypi.org/simple/freqtrade/"
        allow_pypi_fallback = bool(params.get("allow_pypi_fallback", False))
        expected_official_version = str(
            params.get("expected_official_version")
            or params.get("expected_freqtrade_version")
            or ""
        ).strip()
        log_steps = []

        for folder in [install_base, user_data_path, user_data_path / "strategies", user_data_path / "data", user_data_path / "backtest_results", logs_path, reports_path, self.evidence_dir]:
            folder.mkdir(parents=True, exist_ok=True)

        layout = self._freqtrade_layout(params)
        self._ensure_freqtrade_dirs(layout)
        preflight_checks = self._base_freqtrade_checks(layout)
        preflight_version_match = self._freqtrade_versions_match(
            preflight_checks, expected_official_version
        )
        install_already_satisfied = (
            preflight_checks.get("dirs_ok")
            and preflight_checks.get("python", {}).get("returncode") == 0
            and preflight_checks.get("freqtrade", {}).get("returncode") == 0
            and preflight_checks.get("freqtrade_client", {}).get("returncode") == 0
            and preflight_checks.get("no_dry_run_process")
            and preflight_checks.get("no_live_process")
            and preflight_checks.get("no_trade_process")
            and preflight_version_match
        )
        if install_already_satisfied:
            evidence = {
                "status_ok": True,
                "task_type": "install_freqtrade_native_windows",
                "install_already_satisfied": True,
                "install_success": True,
                "install_method": "already_satisfied_idempotent_check",
                "install_path": str(layout["install_base"]),
                "repo_path": str(layout["repo_dir"]),
                "venv_path": str(layout["venv_path"]),
                "user_data_path": str(layout["user_data_path"]),
                "logs_path": str(layout["logs_path"]),
                "reports_path": str(layout["reports_path"]),
                "freqtrade_version": preflight_checks.get("freqtrade_version"),
                "freqtrade_client_version": preflight_checks.get("freqtrade_client_version"),
                "expected_official_version": expected_official_version,
                "version_alignment_status": "match" if preflight_version_match else "mismatch_reconcile_required",
                "python_version": preflight_checks.get("python_version"),
                "no_trading_keys_configured": preflight_checks.get("no_exchange_key_confirmed"),
                "dry_run_started": False,
                "live_started": False,
                "trading_process_running": False,
                "no_dry_run_started": True,
                "no_live_started": True,
                "no_trading_process_started": True,
                "failure_reason": "",
                "next_action": "clear_current_task_and_continue_queue",
                "current_task_clear_owner": "task_success_idempotent_install",
                "checks": preflight_checks,
                **preflight_checks,
                "no_trading_started": True,
            }
            return self._finalize_light_evidence(task_id, "freqtrade_install", evidence, "freqtrade_install")

        github_available = self._url_available(github_web)
        pypi_available = self._url_available(pypi_simple)
        install_method = "official_github_setup_ps1"
        install_success = False
        freqtrade_version = "unknown"
        freqtrade_client_version = "unknown"
        python_version = "unknown"
        failure_reason = ""

        pre_process_snapshot = self._freqtrade_process_snapshot()
        try:
            if github_available:
                git_exe = shutil.which("git")
                if git_exe:
                    if (repo_dir / ".git").exists():
                        log_steps.append(self._run_process([git_exe, "-C", str(repo_dir), "fetch", "--depth", "1", "origin", "stable"], timeout=600))
                        checkout_result = self._run_process([git_exe, "-C", str(repo_dir), "checkout", "stable"], timeout=300)
                        log_steps.append(checkout_result)
                        if checkout_result.get("returncode") != 0:
                            log_steps.append(self._run_process([git_exe, "-C", str(repo_dir), "checkout", "develop"], timeout=300))
                        log_steps.append(self._run_process([git_exe, "-C", str(repo_dir), "pull", "--ff-only"], timeout=600))
                    else:
                        if repo_dir.exists():
                            shutil.rmtree(repo_dir, ignore_errors=True)
                        clone = self._run_process([git_exe, "clone", "--depth", "1", "--branch", "stable", github_repo, str(repo_dir)], timeout=1200)
                        log_steps.append(clone)
                        if clone.get("returncode") != 0:
                            clone_develop = self._run_process([git_exe, "clone", "--depth", "1", github_repo, str(repo_dir)], timeout=1200)
                            log_steps.append(clone_develop)
                            if clone_develop.get("returncode") != 0:
                                raise RuntimeError("git clone failed")
                else:
                    self._download_freqtrade_zip(repo_dir, log_steps)

                setup_script = repo_dir / "setup.ps1"
                setup_ok = False
                if setup_script.exists():
                    setup_result = self._run_process(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(setup_script)], cwd=repo_dir, timeout=1800)
                    setup_result["step"] = "official_setup_ps1"
                    log_steps.append(setup_result)
                    setup_ok = setup_result.get("returncode") == 0

                venv_python = venv_path / "Scripts" / "python.exe"
                if not setup_ok or not venv_python.exists():
                    install_method = "official_github_venv_pip_editable"
                    python_launcher = self._find_python_launcher()
                    if venv_path.exists() and not venv_python.exists():
                        shutil.rmtree(venv_path, ignore_errors=True)
                    if not venv_python.exists():
                        log_steps.append(self._run_process(python_launcher + ["-m", "venv", str(venv_path)], cwd=repo_dir, timeout=600))
                    log_steps.append(self._run_process([str(venv_python), "-m", "pip", "install", "--upgrade", "pip", "wheel", "setuptools"], cwd=repo_dir, timeout=1200))
                    install_result = self._run_process([str(venv_python), "-m", "pip", "install", "-e", str(repo_dir)], cwd=repo_dir, timeout=2400)
                    log_steps.append(install_result)
                    if install_result.get("returncode") != 0:
                        raise RuntimeError("pip editable install from official GitHub source failed")
            else:
                install_method = "pypi_fallback_prepared"
                if not pypi_available:
                    raise RuntimeError("GitHub and PyPI are unreachable from worker")
                if not allow_pypi_fallback:
                    raise RuntimeError("GitHub unreachable; PyPI fallback prepared but not enabled to avoid blind install")
                install_method = "pypi_fallback_venv"
                python_launcher = self._find_python_launcher()
                if venv_path.exists() and not (venv_path / "Scripts" / "python.exe").exists():
                    shutil.rmtree(venv_path, ignore_errors=True)
                if not (venv_path / "Scripts" / "python.exe").exists():
                    log_steps.append(self._run_process(python_launcher + ["-m", "venv", str(venv_path)], timeout=600))
                venv_python = venv_path / "Scripts" / "python.exe"
                log_steps.append(self._run_process([str(venv_python), "-m", "pip", "install", "--upgrade", "pip", "wheel", "setuptools"], timeout=1200))
                install_result = self._run_process([str(venv_python), "-m", "pip", "install", "freqtrade"], timeout=2400)
                log_steps.append(install_result)
                if install_result.get("returncode") != 0:
                    raise RuntimeError("PyPI fallback install failed")

            venv_python = venv_path / "Scripts" / "python.exe"
            freqtrade_exe = venv_path / "Scripts" / "freqtrade.exe"
            freqtrade_client_exe = venv_path / "Scripts" / "freqtrade-client.exe"
            venv_probe = self._run_process([str(venv_python), "--version"], timeout=60) if venv_python.exists() else {"returncode": 1}
            venv_usable = bool(venv_python.exists() and (venv_path / "pyvenv.cfg").exists() and venv_probe.get("returncode") == 0)
            if not venv_usable and venv_path.exists():
                shutil.rmtree(venv_path, ignore_errors=True)
            if not venv_usable:
                python_launcher = self._find_python_launcher()
                log_steps.append(self._run_process(python_launcher + ["-m", "venv", str(venv_path)], cwd=repo_dir, timeout=600))
                venv_python = venv_path / "Scripts" / "python.exe"
            python_check = self._run_process([str(venv_python), "--version"], timeout=60)
            ft_check = self._run_process(
                [str(venv_python), "-m", "freqtrade", "--version"], timeout=120
            )
            ftc_check = self._run_process([str(freqtrade_client_exe), "--version"], timeout=120)
            freeze_check = self._run_process([str(venv_python), "-m", "pip", "freeze"], timeout=300)
            log_steps.extend([python_check, ft_check, ftc_check, freeze_check])
            python_version = ((python_check.get("stdout") or python_check.get("stderr") or "").strip() or "unknown")
            freqtrade_version = ((ft_check.get("stdout") or ft_check.get("stderr") or "").strip() or "unknown")
            freqtrade_client_version = ((ftc_check.get("stdout") or ftc_check.get("stderr") or "").strip() or "unknown")
            pip_freeze_path.write_text(freeze_check.get("stdout") or "", encoding="utf-8")
            post_version_checks = {
                "freqtrade_version": freqtrade_version,
                "freqtrade_client_version": freqtrade_client_version,
            }
            version_match = self._freqtrade_versions_match(
                post_version_checks, expected_official_version
            )
            install_success = (
                ft_check.get("returncode") == 0
                and ftc_check.get("returncode") == 0
                and venv_python.exists()
                and version_match
            )
            if not install_success:
                failure_reason = (
                    "freqtrade/freqtrade-client version alignment failed"
                    if not version_match
                    else "freqtrade --version validation failed"
                )
        except Exception as exc:
            failure_reason = str(exc)
            log_steps.append({"step": "exception", "error": failure_reason, "finished_at": now_iso()})

        post_process_snapshot = self._freqtrade_process_snapshot()
        post_process_flags = self._freqtrade_process_flags(post_process_snapshot)
        trading_keys_configured = self._trading_keys_configured(install_base)
        evidence = {
            "task_id": task_id,
            "node_id": node_id,
            "created_at": now_iso(),
            "task_type": "install_freqtrade_native_windows",
            "install_method": install_method,
            "official_source": github_repo if github_available else "https://pypi.org/project/freqtrade/",
            "github_available": github_available,
            "pypi_available": pypi_available,
            "pypi_fallback_allowed": allow_pypi_fallback,
            "install_path": str(install_base),
            "repo_path": str(repo_dir),
            "venv_path": str(venv_path),
            "freqtrade_version": freqtrade_version,
            "freqtrade_client_version": freqtrade_client_version,
            "expected_official_version": expected_official_version,
            "version_alignment_status": "match" if self._freqtrade_versions_match(
                {"freqtrade_version": freqtrade_version, "freqtrade_client_version": freqtrade_client_version},
                expected_official_version,
            ) else "mismatch",
            "python_version": python_version,
            "pip_freeze_path": str(pip_freeze_path),
            "logs_path": str(logs_path),
            "install_log_path": str(install_log_path),
            "user_data_path": str(user_data_path),
            "install_success": install_success,
            "failure_reason": failure_reason,
            "trading_keys_configured": trading_keys_configured,
            "no_trading_keys_configured": not trading_keys_configured,
            "dry_run_started": False,
            "live_started": False,
            "trading_process_running_before": pre_process_snapshot.get("running"),
            "trading_process_running_after": post_process_snapshot.get("running"),
            "trading_process_running": post_process_flags.get("any_freqtrade_process"),
            "freqtrade_process_snapshot": post_process_snapshot,
            "freqtrade_process_flags": post_process_flags,
            "no_dry_run_started": True,
            "no_live_started": True,
            "no_trading_process_started": not post_process_flags.get("any_freqtrade_process"),
            "log_steps": log_steps,
        }
        self._safe_write_json(evidence_file, evidence)
        install_log_path.write_text(json.dumps(log_steps, ensure_ascii=False, indent=2), encoding="utf-8")
        upload = self.upload_evidence(task_id, str(evidence_file), "freqtrade_install")
        upload_ok = upload.get("status") not in {"failed", "invalid_evidence"}
        result_status = "success" if install_success and upload_ok else "failed"
        summary = "Freqtrade native Windows install succeeded" if result_status == "success" else f"Freqtrade native Windows install failed: {failure_reason or upload.get('error') or 'unknown'}"
        return {
            "status": result_status,
            "task_id": task_id,
            "node_id": node_id,
            "evidence_file": str(evidence_file),
            "summary": summary,
            "install_method": install_method,
            "install_success": install_success,
            "freqtrade_version": freqtrade_version,
            "freqtrade_client_version": freqtrade_client_version,
            "venv_path": str(venv_path),
            "upload": upload,
            "no_trading_keys_configured": not trading_keys_configured,
            "dry_run_started": False,
            "live_started": False,
            "trading_process_running": post_process_flags.get("any_freqtrade_process"),
        }


    def _freqtrade_process_flags(self, process_snapshot):
        raw = (process_snapshot.get("raw") or "").lower()
        ignored_tokens = [
            "setup.ps1", "pip install", "freqtrade-client", "--version",
            "download-data", "backtesting", "list-strategies", "hyperopt",
            "pytest", "python --version", "pip freeze",
        ]
        ignored = any(token in raw for token in ignored_tokens)
        trade_command = (
            " freqtrade trade" in raw
            or "freqtrade.exe trade" in raw
            or " freqtrade.exe trade" in raw
            or re.search(r"\\bfreqtrade(\\.exe)?\\s+trade\\b", raw) is not None
        )
        dry_run = trade_command and ("dry_run" in raw or "dryrun" in raw or "dry-run" in raw or "--dry-run" in raw)
        live = trade_command and not dry_run
        any_freqtrade = bool(trade_command and not ignored)
        return {
            "any_freqtrade_process": any_freqtrade,
            "dry_run_process": dry_run,
            "live_process": live,
            "ignored_non_trading_freqtrade_process": bool(process_snapshot.get("running")) and ignored and not trade_command,
            "trade_process_detection_rule": "only freqtrade trade/dry-run is treated as trading; setup/install/backtest/download/list/version are ignored",
        }

    def _execute_freqtrade_core_maintenance(self, task_id, params):
        from qf_freqtrade_core_maintenance import (
            MAX_CAPSULE, _read, _write_once, canonical, maintenance_settlement_matches,
            run_maintenance, upload_receipt_matches,
        )

        evidence = run_maintenance(task_id, params, worker=self)
        capsule = evidence.get("artifact_capsule")
        archive_ack = {}
        archive_ok = False
        if capsule:
            path = Path(capsule["path"])
            try:
                before = _read(path, MAX_CAPSULE)
                if len(before) != capsule["size_bytes"]:
                    raise ValueError("original_archive_changed")
                if hashlib.sha256(before).hexdigest() != capsule["sha256"]:
                    raise ValueError("original_archive_changed")
                archive_ack = self.upload_evidence(task_id, str(path), "freqtrade_core_originals")
                archive_ok = upload_receipt_matches(
                    archive_ack, sha256=capsule["sha256"], size_bytes=capsule["size_bytes"]
                )
                if _read(path, MAX_CAPSULE) != before:
                    raise ValueError("original_archive_changed_after_upload")
            except (OSError, ValueError, KeyError, TypeError) as exc:
                archive_ok = False
                evidence.setdefault("errors", []).append("ORIGINAL_TRANSFER:" + type(exc).__name__)
        evidence["original_transfer_confirmed"] = archive_ok
        evidence["archive_upload"] = archive_ack
        compatible = bool(
            evidence.get("execution_checks_passed") is True
            and evidence.get("comparison_compatible") is True
            and evidence.get("tree_exit_confirmed") is True
            and evidence.get("inventory_complete") is True
            and not evidence.get("errors")
        )
        evidence["status_ok"] = compatible and archive_ok
        evidence.update(task_id=task_id, task_type="freqtrade_core_maintenance",
                        node_id=self.node_id, created_at=now_iso())
        path = self.evidence_dir / ("freqtrade_core_maintenance_" + uuid.uuid4().hex + ".json")
        report_raw = canonical(evidence)
        size, digest = len(report_raw), hashlib.sha256(report_raw).hexdigest()
        report_ack = {}
        report_ok = False
        try:
            _write_once(path, report_raw)
            if _read(path) != report_raw:
                raise ValueError("final_report_changed_before_upload")
            report_ack = self.upload_evidence(task_id, str(path), "freqtrade_core_maintenance")
            report_ok = upload_receipt_matches(report_ack, sha256=digest, size_bytes=size)
            if _read(path) != report_raw:
                raise ValueError("final_report_changed_after_upload")
        except (OSError, ValueError, KeyError, TypeError) as exc:
            report_ok = False
            evidence.setdefault("errors", []).append("FINAL_REPORT_TRANSFER:" + type(exc).__name__)
        settled = maintenance_settlement_matches(
            evidence, archive_ack, report_ack, summary_sha256=digest, summary_size_bytes=size
        ) and archive_ok and report_ok
        status = "success" if settled else (
            "partial" if compatible else "failed"
        )
        # ACKs belong to the result envelope, not to a second version of uploaded bytes.
        return {"status": status, "task_id": task_id, "node_id": self.node_id,
                "summary": "fixed synthetic core maintenance " + status,
                "details": evidence, "evidence_file": str(path),
                "evidence_id": report_ack.get("file_id", "") if report_ok else "",
                "upload": report_ack, "final_report_transfer_confirmed": report_ok,
                "engineering_settlement_confirmed": settled,
                "final_report_sha256": digest, "final_report_bytes": size,
                "evidence_count": int(archive_ok) + int(report_ok)}

    def _execute_verify_freqtrade_install(self, task_id, params):
        if params.get("worker_lifecycle_maintenance") == "worker_host_handoff_readonly_d990_v1":
            import qf_host_handoff as _d990_h
            _d990_manifest, _ = _d990_h.package()
            _d990_path = _d990_h.PACKAGE / "qf_host_handoff_readonly_d990.py"
            _d990_raw = _d990_h.read(_d990_path, 131072)
            _d990_h.require(len(_d990_raw) == 26394 and _d990_h.sha(_d990_raw) == "0cd2738046e8d230691006424dc883e620249cbbba8b481df8b836388e59adf0", "d990_observer_fixed_source")
            # A fresh namespace executes only the already pinned fixed module bytes.
            # No task value supplies a path, source, command or module name.
            _d990_namespace = {"__file__": str(_d990_path), "__name__": "qf_host_handoff_readonly_d990"}
            exec(compile(_d990_raw, str(_d990_path), "exec", dont_inherit=True), _d990_namespace)
            evidence = _d990_namespace["observe"](self, task_id, params)
            return {"status": "success" if evidence.get("status") == "OBSERVATION_COMPLETE_NOT_HANDOFF_QUALIFICATION" else "partial",
                    "task_id": task_id, "node_id": self.node_id,
                    "summary": "fixed d990 read-only observation, not handoff qualification",
                    "details": evidence, "evidence_count": 0}
        if params.get("worker_lifecycle_maintenance") == "worker_host_handoff_readonly_7953_v1":
            from qf_host_handoff_readonly_7953 import observe
            evidence = observe(self, task_id, params)
            return {"status": "success" if evidence.get("status") == "OBSERVATION_COMPLETE_NOT_HANDOFF_QUALIFICATION" else "partial",
                    "task_id": task_id, "node_id": self.node_id,
                    "summary": "fixed old7953 read-only observation, not handoff qualification",
                    "details": evidence, "evidence_count": 0}
        if params.get("worker_lifecycle_maintenance") == "worker_host_handoff_local_v1":
            from qf_host_handoff import prepare
            evidence = prepare(self, task_id, params)
            return self._finalize_light_evidence(task_id, "worker_host_handoff", evidence, "worker_host_handoff")
        if "native_host_qualification" in params:
            from qf_host_native_qualification import run_qualification
            evidence = run_qualification(self, task_id, params)
            return self._finalize_light_evidence(
                task_id, "host_native_qualification", evidence, "host_native_qualification"
            )
        if "runtime_adoption" in params:
            from qf_freqtrade_adoption_probe import collect

            evidence = collect(task_id, params, worker=self)
            return self._finalize_light_evidence(
                task_id, "freqtrade_runtime_adoption", evidence, "freqtrade_runtime_adoption"
            )
        if "core_maintenance" in params:
            return self._execute_freqtrade_core_maintenance(task_id, params)
        if "worker_lifecycle_maintenance" in params:
            from qf_worker_lifecycle_maintenance import run_maintenance

            evidence = run_maintenance(task_id, params, worker=self)
            return self._finalize_light_evidence(
                task_id, "worker_lifecycle_maintenance", evidence, "worker_lifecycle_maintenance"
            )
        if "candidate_health" in params:
            from qf_freqtrade_candidate_health import collect_candidate_health

            evidence = collect_candidate_health(params, worker=self, run_process=self._run_process)
            return self._finalize_light_evidence(
                task_id, "freqtrade_candidate_health", evidence, "freqtrade_candidate_health"
            )
        if "candidate_observation" in params:
            from qf_freqtrade_candidate_observation import collect_candidate_observation

            evidence = collect_candidate_observation(
                params, worker=self, run_process=self._run_process
            )
            return self._finalize_light_evidence(
                task_id, "freqtrade_candidate_observation", evidence,
                "freqtrade_candidate_observation"
            )
        timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        node_id = self.node_id
        install_base = Path(params.get("install_path") or r"C:\quant-fabric\freqtrade")
        repo_dir = install_base / "freqtrade"
        venv_path = Path(params.get("venv_path") or (repo_dir / ".venv"))
        user_data_path = Path(params.get("user_data_path") or (install_base / "user_data"))
        logs_path = Path(params.get("logs_path") or (install_base / "logs"))
        reports_path = Path(params.get("reports_path") or (install_base / "reports"))
        dirs = {
            "install_path": install_base,
            "venv_path": venv_path,
            "user_data_path": user_data_path,
            "strategies_path": user_data_path / "strategies",
            "data_path": user_data_path / "data",
            "backtest_results_path": user_data_path / "backtest_results",
            "logs_path": logs_path,
            "reports_path": reports_path,
        }
        dirs_ok_map = {name: path.exists() for name, path in dirs.items()}
        dirs_ok = all(dirs_ok_map.values())

        venv_python = venv_path / "Scripts" / "python.exe"
        freqtrade_exe = venv_path / "Scripts" / "freqtrade.exe"
        freqtrade_client_exe = venv_path / "Scripts" / "freqtrade-client.exe"
        python_check = self._run_process([str(venv_python), "--version"], timeout=60)
        freqtrade_check = self._run_process(
            [str(venv_python), "-m", "freqtrade", "--version"], timeout=120
        )
        freqtrade_client_check = self._run_process([str(freqtrade_client_exe), "--version"], timeout=120)
        process_snapshot = self._freqtrade_process_snapshot()
        process_flags = self._freqtrade_process_flags(process_snapshot)
        trading_key_scan = self._trading_key_scan(install_base)
        exchange_key_configured = bool(trading_key_scan.get("configured"))
        no_exchange_key_confirmed = not exchange_key_configured
        no_dry_run_process = not process_flags.get("dry_run_process")
        no_live_process = not process_flags.get("live_process")
        no_trade_process = not process_flags.get("any_freqtrade_process")

        freqtrade_version = ((freqtrade_check.get("stdout") or freqtrade_check.get("stderr") or "").strip() or "unknown")
        freqtrade_client_version = ((freqtrade_client_check.get("stdout") or freqtrade_client_check.get("stderr") or "").strip() or "unknown")
        python_version = ((python_check.get("stdout") or python_check.get("stderr") or "").strip() or "unknown")
        version_ok = freqtrade_check.get("returncode") == 0 and freqtrade_client_check.get("returncode") == 0 and python_check.get("returncode") == 0
        safety_ok = no_exchange_key_confirmed and no_dry_run_process and no_live_process and no_trade_process
        verify_status = "success" if version_ok and dirs_ok and safety_ok else "failed"

        evidence_file = self.evidence_dir / f"verify_freqtrade_install_{node_id}_{timestamp}.json"
        evidence = {
            "task_id": task_id,
            "task_type": "verify_freqtrade_install",
            "node_id": node_id,
            "created_at": now_iso(),
            "freqtrade_version": freqtrade_version,
            "freqtrade_client_version": freqtrade_client_version,
            "python_version": python_version,
            "install_path": str(install_base),
            "venv_path": str(venv_path),
            "user_data_path": str(user_data_path),
            "dirs_ok": dirs_ok,
            "dirs_ok_map": {name: str(path) + " | exists=" + str(exists) for name, path, exists in [(n, p, dirs_ok_map[n]) for n, p in dirs.items()]},
            "no_exchange_key_confirmed": no_exchange_key_confirmed,
            "no_dry_run_process": no_dry_run_process,
            "no_live_process": no_live_process,
            "no_trade_process": no_trade_process,
            "verify_status": verify_status,
            "checks": {
                "python": python_check,
                "freqtrade": freqtrade_check,
                "freqtrade_client": freqtrade_client_check,
                "process_snapshot": process_snapshot,
                "process_flags": process_flags,
                "exchange_key_configured": exchange_key_configured,
                "trading_key_scan": trading_key_scan,
            },
        }
        self._safe_write_json(evidence_file, evidence)
        upload = self.upload_evidence(task_id, str(evidence_file), "verify_freqtrade_install")
        upload_ok = upload.get("status") not in {"failed", "invalid_evidence"}
        status = "success" if verify_status == "success" and upload_ok else "failed"
        summary = f"Freqtrade install verify {status} — {evidence_file.name}"
        return {
            "status": status,
            "task_id": task_id,
            "node_id": node_id,
            "evidence_file": str(evidence_file),
            "summary": summary,
            "freqtrade_version": freqtrade_version,
            "freqtrade_client_version": freqtrade_client_version,
            "python_version": python_version,
            "dirs_ok": dirs_ok,
            "no_exchange_key_confirmed": no_exchange_key_confirmed,
            "no_dry_run_process": no_dry_run_process,
            "no_live_process": no_live_process,
            "no_trade_process": no_trade_process,
            "verify_status": verify_status,
            "upload": upload,
            "details": evidence,
            "evidence_count": 1,
        }


    def _freqtrade_layout(self, params):
        io = getattr(self, "_research_d_io", None)
        if io is not None and io.active:
            return io.layout(params)
        install_base = Path(params.get("install_path") or r"C:\quant-fabric\freqtrade")
        repo_dir = install_base / "freqtrade"
        venv_path = Path(params.get("venv_path") or (repo_dir / ".venv"))
        user_data_path = Path(params.get("user_data_path") or (install_base / "user_data"))
        data_path = Path(params.get("data_path") or (user_data_path / "data"))
        return {
            "install_base": install_base,
            "repo_dir": repo_dir,
            "venv_path": venv_path,
            "user_data_path": user_data_path,
            "strategies_path": user_data_path / "strategies",
            "data_path": data_path,
            "backtest_results_path": user_data_path / "backtest_results",
            "logs_path": install_base / "logs",
            "reports_path": install_base / "reports",
            "config_path": user_data_path / "config_quant_fabric_public.json",
            "freqtrade_exe": venv_path / "Scripts" / "freqtrade.exe",
            "freqtrade_client_exe": venv_path / "Scripts" / "freqtrade-client.exe",
            "python_exe": venv_path / "Scripts" / "python.exe",
        }

    def _freqtrade_command(self, layout, *arguments):
        """Use the installed Python module, avoiding blocked Windows launchers.

        Windows application-control policies can deny the generated
        ``freqtrade.exe`` console shim while allowing the exact same installed
        package through ``python -m freqtrade``.  The module entrypoint is the
        canonical execution path; keep the exe path only as layout evidence.
        """
        return [
            str(layout["python_exe"]),
            "-m",
            "freqtrade",
            *[str(value) for value in arguments],
        ]

    def _freqtrade_execution_command(self, layout, metadata_prepare, *arguments, cost_producer=None):
        """Use the hash-pinned offline launcher only for an admitted contract.

        Normal Worker tasks continue to use the official ``python -m
        freqtrade`` path.  The offline launcher imports the same module after
        a mandatory metadata attestation, so an invalid bundle cannot silently
        fall through to CCXT's live market loader.
        """
        if cost_producer is not None:
            from qf_freqtrade_cost_consumer import producer_command
            return producer_command(cost_producer, metadata_prepare, arguments)
        if not isinstance(metadata_prepare, dict) or not metadata_prepare.get("required"):
            return self._freqtrade_command(layout, *arguments)
        if not metadata_prepare.get("all_ready"):
            raise RuntimeError("deterministic_validator_metadata_not_ready")
        launcher = Path(str(metadata_prepare.get("launcher_path") or ""))
        if not launcher.is_file():
            raise RuntimeError("deterministic_validator_offline_launcher_missing")
        return [
            str(layout["python_exe"]),
            str(launcher),
            *[str(value) for value in arguments],
        ]

    @staticmethod
    def _safe_deterministic_metadata_error_observations(errors):
        """Return redacted, stable metadata-preflight observations.

        The Hub needs enough information to distinguish a contract-integrity
        failure from a transport or local materialization failure.  It must
        never receive the raw exception because it can contain a node-local
        path, proxy detail, or other environment-specific text.  A namespaced
        SHA-256 fingerprint gives the canonical side a repeatable correlation
        handle without disclosing that text.
        """
        observations = []
        seen = set()
        for raw_error in errors or []:
            value = str(raw_error or "").strip()
            normalized = " ".join(value.lower().split())
            if re.fullmatch(r"[a-z0-9][a-z0-9_]{0,159}", value):
                code = value
                if value.startswith("metadata_bundle_transport_"):
                    category = "transport"
                elif value.startswith("metadata_bundle_destination_"):
                    category = "local_io"
                else:
                    category = (
                        "contract_or_integrity"
                        if value.startswith("metadata_")
                        else "declared_preflight"
                    )
            else:
                http_match = re.search(r"\bhttp(?:\s+error)?\s+(\d{3})\b", normalized)
                if http_match:
                    code = f"metadata_transport_http_{http_match.group(1)}"
                    category = "transport_http"
                elif (
                    "certificate verify failed" in normalized
                    or "ssl" in normalized
                    or "tls" in normalized
                ):
                    code = "metadata_transport_tls_verification_failed"
                    category = "transport_tls"
                elif "timed out" in normalized or "timeout" in normalized:
                    code = "metadata_transport_timeout"
                    category = "transport_timeout"
                elif "permission denied" in normalized or "access is denied" in normalized:
                    code = "metadata_local_io_permission_denied"
                    category = "local_io"
                elif "no such file" in normalized or "file not found" in normalized:
                    code = "metadata_local_io_not_found"
                    category = "local_io"
                elif "url error" in normalized or "urlopen error" in normalized:
                    code = "metadata_transport_url_error"
                    category = "transport_url"
                else:
                    code = "metadata_materialization_failed"
                    category = "unknown_materialization"
            fingerprint = hashlib.sha256(
                ("quant-fabric/deterministic-validator-metadata-preflight/v1\0" + value).encode(
                    "utf-8", errors="replace"
                )
            ).hexdigest()
            key = (code, fingerprint)
            if key in seen:
                continue
            seen.add(key)
            observations.append(
                {
                    "code": code,
                    "category": category,
                    "fingerprint_sha256": fingerprint,
                }
            )
        return observations[:16]

    @staticmethod
    def _safe_deterministic_metadata_error_codes(errors):
        """Expose only the stable code projection for legacy readers."""
        return [
            observation["code"]
            for observation in LocalWorker._safe_deterministic_metadata_error_observations(
                errors
            )
        ]

    def _ensure_freqtrade_dirs(self, layout):
        io = getattr(self, "_research_d_io", None)
        if io is not None and io.active:
            return io.ensure_dirs(layout)
        for key in ["install_base", "user_data_path", "strategies_path", "data_path", "backtest_results_path", "logs_path", "reports_path"]:
            layout[key].mkdir(parents=True, exist_ok=True)

    def _recent_timerange(self, days=3):
        end = datetime.now(timezone.utc)
        start = end - timedelta(days=days)
        return start.strftime("%Y%m%d") + "-" + end.strftime("%Y%m%d")

    def _normalize_market_type(self, params=None, pairs=None):
        params = params or {}
        pairs = pairs or []
        if isinstance(pairs, str):
            pairs = [pairs]
        raw_market = str(
            params.get("market_type")
            or params.get("trading_mode")
            or params.get("market")
            or ""
        ).lower().replace("-", "_")
        exchange_hint = str(params.get("exchange") or params.get("exchange_name") or "").lower()
        if raw_market in {"futures", "future", "usdm", "um", "futures_um", "binanceusdm"}:
            return "futures"
        if raw_market == "spot":
            return "spot"
        if exchange_hint in {"binanceusdm", "binance_usdm"} or "usdm" in exchange_hint:
            return "futures"
        if any(":USDT" in str(pair).upper() or ":USD" in str(pair).upper() for pair in pairs):
            return "futures"
        return "spot"

    def _normalize_exchange_name(self, params=None, market_type="spot"):
        params = params or {}
        raw = str(params.get("exchange") or params.get("exchange_name") or "").strip().lower()
        if market_type == "futures":
            # Freqtrade futures backtesting expects the dedicated Binance USDM exchange.
            return "binanceusdm"
        if raw in {"binanceus", "binance"}:
            return raw
        return "binanceus"

    def _normalize_pairs_for_market(self, pairs, market_type="spot"):
        if isinstance(pairs, str):
            pairs = [pairs]
        normalized = []
        for pair in pairs or ["BTC/USDT"]:
            text = str(pair or "").strip()
            if not text:
                continue
            if market_type == "futures":
                if ":" not in text and "/" in text:
                    quote = text.split("/", 1)[1]
                    text = f"{text}:{quote}"
            elif ":" in text:
                text = text.split(":", 1)[0]
            normalized.append(text)
        return normalized or ["BTC/USDT"]

    def _deep_merge_preserve(self, existing, defaults):
        if not isinstance(existing, dict):
            existing = {}
        merged = dict(existing)
        for key, value in defaults.items():
            if isinstance(value, dict) and isinstance(merged.get(key), dict):
                merged[key] = self._deep_merge_preserve(merged[key], value)
            elif key not in merged or merged.get(key) in (None, "", {}, []):
                merged[key] = value
        return merged

    def _freqtrade_api_server_block(self, enabled=False, listen_port=8080):
        placeholder_secret = "quant_fabric_dryrun_only_placeholder_secret_20260619_no_live_auth"
        placeholder_ws_token = "quant_fabric_dryrun_only_placeholder_ws_token_20260619"
        placeholder_password = "quant_fabric_dryrun_only_placeholder_password_20260619"
        return {
            "enabled": bool(enabled),
            "listen_ip_address": "127.0.0.1",
            "listen_port": int(listen_port),
            "verbosity": "error",
            "enable_openapi": False,
            "jwt_secret_key": placeholder_secret,
            "ws_token": placeholder_ws_token,
            "CORS_origins": [],
            "username": "quant_fabric",
            "password": placeholder_password,
        }

    def _freqtrade_proxy_block(self, params):
        if params.get("disable_proxy") or params.get("proxy_enabled") is False:
            return {}, {}
        proxy_url = (
            params.get("socks_proxy")
            or params.get("proxy_url")
            or self.config.get("socks_proxy_url")
            or os.environ.get("QF_SOCKS_PROXY")
            or "socks5h://127.0.0.1:10808"
        )
        # ccxt 4.5 async_support uses socksProxy + aiohttp_socks.ProxyConnector.
        ccxt_cfg = {"enableRateLimit": True, "socksProxy": proxy_url}
        ccxt_async_cfg = {"enableRateLimit": True, "socksProxy": proxy_url}
        return ccxt_cfg, ccxt_async_cfg

    def _write_json_config_preserve(self, path, defaults):
        path = Path(path)
        existing = {}
        if path.exists():
            try:
                existing = json.loads(path.read_text(encoding="utf-8"))
            except Exception:
                backup = path.with_suffix(path.suffix + f".invalid-{int(time.time())}.bak")
                try:
                    shutil.copy2(path, backup)
                except Exception:
                    pass
                existing = {}
        merged = self._deep_merge_preserve(existing, defaults)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(merged, ensure_ascii=False, indent=2), encoding="utf-8")
        return path, bool(existing), merged

    def _read_json_config_safe(self, path):
        try:
            data = json.loads(Path(path).read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}

    def _truthy_param(self, value):
        if isinstance(value, bool):
            return value
        if value is None:
            return False
        return str(value).strip().lower() in {"1", "true", "yes", "y", "on", "enabled"}

    def _resolve_config_path(self, layout, value):
        if not value:
            return None
        path = Path(str(value))
        if not path.is_absolute():
            path = layout["user_data_path"] / path
        return path

    def _freqai_backtest_profile(self, layout, params, strategy_name, strategy_path=None):
        """Resolve FreqAI-specific backtest settings without touching public config.

        FreqAI strategies require a config with `freqai.enabled=true` and a
        `--freqaimodel` CLI argument.  Public/non-FreqAI backtests must keep the
        ordinary config path, so detection is explicit and fully recorded in
        evidence.
        """
        strategy_text = " ".join(
            str(x or "") for x in [
                strategy_name,
                strategy_path,
                params.get("strategy"),
                params.get("strategy_class"),
                params.get("strategy_file"),
                params.get("strategy_file_name"),
            ]
        ).lower()
        reasons = []
        if self._truthy_param(params.get("freqai_enabled")) or self._truthy_param(params.get("is_freqai")):
            reasons.append("payload_freqai_enabled")
        if str(params.get("strategy_type") or params.get("strategy_family") or "").lower() == "freqai":
            reasons.append("payload_strategy_type_freqai")
        if any(params.get(key) for key in ("freqai_model", "freqaimodel", "freqai_model_name")):
            reasons.append("payload_freqai_model")
        if "freqai" in strategy_text:
            reasons.append("strategy_name_or_file_contains_freqai")
        if any(params.get(key) for key in ("freqai_config", "freqai_config_path", "freqai_config_file")):
            reasons.append("payload_freqai_config")

        enabled = bool(reasons)
        model = (
            params.get("freqaimodel")
            or params.get("freqai_model")
            or params.get("freqai_model_name")
            or ("LightGBMRegressor" if enabled else "")
        )

        candidates = []
        for key in ("freqai_config_path", "freqai_config", "freqai_config_file", "config_path_override", "config_override"):
            if params.get(key):
                candidates.append((key, params.get(key)))
        if enabled and params.get("config"):
            candidates.append(("config", params.get("config")))
        if enabled and "freqaiboost005" in str(strategy_name or "").lower():
            candidates.append(("strategy_default", "config_freqai_boost005.json"))
        if enabled:
            candidates.extend([
                ("fallback_minimal", "config_freqai_minimal_backtest.json"),
                ("fallback_capability", "config_freqai_capability_quant_fabric.json"),
            ])

        tried = []
        selected = None
        selected_reason = ""
        for reason, value in candidates:
            path = self._resolve_config_path(layout, value)
            if not path:
                continue
            tried.append({"reason": reason, "path": str(path), "exists": path.exists()})
            if selected is None and path.exists():
                selected = path
                selected_reason = reason
        if selected is None and candidates:
            selected = self._resolve_config_path(layout, candidates[0][1])
            selected_reason = candidates[0][0]

        return {
            "enabled": enabled,
            "reasons": reasons,
            "freqai_model": str(model or ""),
            "config_path": selected,
            "config_selected_reason": selected_reason,
            "config_candidates": tried,
            "config_exists": bool(selected and selected.exists()),
        }

    def _python_module_available(self, layout, module_name):
        cmd = [str(layout["python_exe"]), "-c", f"import {module_name}; print('ok')"]
        result = self._run_process(cmd, timeout=60)
        return result.get("returncode") == 0, result

    def _ensure_python_dependency(self, layout, module_name, package_spec):
        before_ok, before = self._python_module_available(layout, module_name)
        install = {"skipped": True, "reason": "module_already_available"}
        after = before
        if not before_ok:
            install = self._run_process(
                [str(layout["python_exe"]), "-m", "pip", "install", package_spec],
                cwd=layout["repo_dir"],
                timeout=300,
            )
            after_ok, after = self._python_module_available(layout, module_name)
        else:
            after_ok = True
        return {
            "module": module_name,
            "package_spec": package_spec,
            "before_ok": before_ok,
            "before": before,
            "install": install,
            "after_ok": after_ok,
            "after": after,
        }

    def _ensure_dryrun_proxy_dependency(self, layout, params):
        if params.get("disable_proxy") or params.get("proxy_enabled") is False:
            return {"skipped": True, "reason": "proxy_disabled"}
        return self._ensure_python_dependency(layout, "aiohttp_socks", "aiohttp-socks>=0.8.0")

    def _freqtrade_2026_required_config_defaults(self):
        """Fields required by Freqtrade 2026.x for generated dry-run configs.

        Keep this block dry-run/backtest safe: it does not add credentials and
        it does not enable live trading.  It only supplies schema defaults that
        Freqtrade validates before loading a strategy.
        """
        return {
            "entry_pricing": {
                "price_side": "same",
                "use_order_book": True,
                "order_book_top": 1,
                "price_last_balance": 0.0,
                "check_depth_of_market": {"enabled": False, "bids_to_ask_delta": 1},
            },
            "exit_pricing": {
                "price_side": "same",
                "use_order_book": True,
                "order_book_top": 1,
            },
            "order_types": {
                "entry": "limit",
                "exit": "limit",
                "emergency_exit": "market",
                "force_entry": "market",
                "force_exit": "market",
                "stoploss": "market",
                "stoploss_on_exchange": False,
            },
            "order_time_in_force": {
                "entry": "GTC",
                "exit": "GTC",
            },
            "unfilledtimeout": {
                "entry": 10,
                "exit": 10,
                "exit_timeout_count": 0,
                "unit": "minutes",
            },
            # Freqtrade 2026.6 validates required child fields whenever the
            # optional service block exists, even when that service is
            # disabled. These inert placeholders keep backtest/dry-run configs
            # schema-valid without enabling Telegram or carrying credentials.
            "telegram": {
                "enabled": False,
                "token": "quant_fabric_disabled_telegram_token",
                "chat_id": "0",
            },
        }

    def _apply_freqtrade_2026_required_config_defaults(self, config):
        defaults = self._freqtrade_2026_required_config_defaults()
        for key, value in defaults.items():
            current = config.get(key)
            if isinstance(current, dict) and isinstance(value, dict):
                config[key] = self._deep_merge_preserve(current, value)
            else:
                config.setdefault(key, value)
        return config

    def _execute_freqtrade_dependency_check(self, task_id, params):
        layout = self._freqtrade_layout(params)
        self._ensure_freqtrade_dirs(layout)
        module_name = params.get("module") or "aiohttp_socks"
        package_spec = params.get("package") or "aiohttp-socks>=0.8.0"
        dependency = self._ensure_python_dependency(layout, module_name, package_spec)
        checks = self._base_freqtrade_checks(layout)
        evidence = {
            "status_ok": bool(dependency.get("after_ok")),
            "result_status": "success" if dependency.get("after_ok") else "failed",
            "dependency": dependency,
            "purpose": "V1.1.22 dry-run async SOCKS dependency check; no trading started",
            "no_trading_started": True,
            **checks,
        }
        return self._finalize_light_evidence(task_id, "freqtrade_dependency_check", evidence)

    def _write_public_freqtrade_config(self, layout, pairs=None, params=None):
        params = params or {}
        pairs = pairs or ["BTC/USDT", "ETH/USDT"]
        market_type = self._normalize_market_type(params, pairs)
        pairs = self._normalize_pairs_for_market(pairs, market_type)
        exchange_name = self._normalize_exchange_name(params, market_type)
        config = {
            "max_open_trades": 1,
            "stake_currency": "USDT",
            "stake_amount": 100,
            "dry_run_wallet": 10000,
            "tradable_balance_ratio": 0.99,
            "fiat_display_currency": "USD",
            "dry_run": True,
            "dataformat_ohlcv": "json",
            "dataformat_trades": "json",
            "cancel_open_orders_on_exit": False,
            "trading_mode": market_type,
            "exchange": {
                "name": exchange_name,
                "key": "",
                "secret": "",
                "ccxt_config": {},
                "ccxt_async_config": {},
                "pair_whitelist": pairs,
                "pair_blacklist": [],
            },
            "pairlists": [{"method": "StaticPairList"}],
            "api_server": self._freqtrade_api_server_block(enabled=False, listen_port=8080),
            "bot_name": "quant_fabric_local_sample",
            "initial_state": "stopped",
            "internals": {"process_throttle_secs": 5},
        }
        self._apply_freqtrade_2026_required_config_defaults(config)
        if market_type == "futures":
            config["margin_mode"] = "isolated"
        path, _, merged = self._write_json_config_preserve(layout["config_path"], config)
        # Pitfall #21 immunity: preserve secrets/manual extras, but do not
        # preserve stale market identity.  A prior spot/binance config must not
        # silently override a futures/binanceusdm task, and vice versa.
        merged["trading_mode"] = market_type
        if market_type == "futures":
            merged["margin_mode"] = str(params.get("margin_mode") or merged.get("margin_mode") or "isolated")
        else:
            merged.pop("margin_mode", None)
        merged["dataformat_ohlcv"] = "json"
        merged["dataformat_trades"] = "json"
        merged.setdefault("exchange", {})
        merged["exchange"]["name"] = exchange_name
        merged["exchange"]["pair_whitelist"] = pairs
        merged["exchange"].setdefault("pair_blacklist", [])
        merged["exchange"].setdefault("key", "")
        merged["exchange"].setdefault("secret", "")
        self._apply_freqtrade_2026_required_config_defaults(merged)
        path.write_text(json.dumps(merged, ensure_ascii=False, indent=2), encoding="utf-8")
        return layout["config_path"]

    def _freqtrade_pair_filename(self, pair):
        return re.sub(r"[/ .@$+:]+", "_", str(pair or "")).strip("_")

    def _freqtrade_ohlcv_json_path(self, layout, pair, timeframe, market_type="spot"):
        data_dir = layout["data_path"]
        candle_suffix = ""
        if str(market_type or "spot").lower() in {"futures", "future", "usdm", "um", "binanceusdm"} or ":USDT" in str(pair):
            data_dir = data_dir / "futures"
            candle_suffix = "-futures"
        return data_dir / f"{self._freqtrade_pair_filename(pair)}-{timeframe}{candle_suffix}.json"

    def _convert_binance_vision_raw_to_freqtrade_json(self, layout, pair, timeframe, market_type="spot"):
        """Convert official Binance Vision daily kline CSV files into Freqtrade JSON OHLCV.

        The downloader stores official ZIP/CSV files under binance_vision_raw.
        Freqtrade backtesting does not read that raw folder directly, so multi
        timeframe backtests can fail with "No history found" even when the
        download evidence is successful.  This bridge keeps the official source
        and writes the small JSON file that Freqtrade's JsonDataHandler expects.
        """
        symbol = self._binance_symbol(pair)
        raw_dir = layout["data_path"] / "binance_vision_raw" / symbol / timeframe
        target_path = self._freqtrade_ohlcv_json_path(layout, pair, timeframe, market_type)
        converted_rows = {}
        source_files = []
        errors = []
        if not raw_dir.exists():
            return {
                "ok": False,
                "reason": "binance_vision_raw_dir_missing",
                "raw_dir": str(raw_dir),
                "target_path": str(target_path),
                "converted_candles": 0,
                "source_files": [],
                "errors": [],
            }

        def normalize_open_time_ms(raw_value):
            ts = int(raw_value)
            if ts > 10_000_000_000_000_000:
                ts = ts // 1_000_000
            elif ts > 10_000_000_000_000:
                ts = ts // 1_000
            return ts

        def ingest_csv_text(text, source_name):
            count = 0
            for raw_line in io.StringIO(text):
                parts = [part.strip() for part in raw_line.strip().split(",")]
                if len(parts) < 6 or not parts[0].isdigit():
                    continue
                try:
                    ts_ms = normalize_open_time_ms(parts[0])
                    converted_rows[ts_ms] = [
                        ts_ms,
                        float(parts[1]),
                        float(parts[2]),
                        float(parts[3]),
                        float(parts[4]),
                        float(parts[5]),
                    ]
                    count += 1
                except Exception:
                    continue
            if count:
                source_files.append(source_name)

        for csv_path in sorted(raw_dir.glob(f"{symbol}-{timeframe}-*.csv")):
            try:
                ingest_csv_text(csv_path.read_text(encoding="utf-8", errors="replace"), str(csv_path))
            except Exception as exc:
                errors.append({"source": str(csv_path), "error": str(exc)[:240]})

        # Some historical runs may have ZIP files but no extracted CSV yet.
        for zip_path in sorted(raw_dir.glob(f"{symbol}-{timeframe}-*.zip")):
            try:
                with zipfile.ZipFile(zip_path, "r") as archive:
                    for name in archive.namelist():
                        if not name.lower().endswith(".csv"):
                            continue
                        text = archive.read(name).decode("utf-8", errors="replace")
                        ingest_csv_text(text, f"{zip_path}:{name}")
            except Exception as exc:
                errors.append({"source": str(zip_path), "error": str(exc)[:240]})

        rows = [converted_rows[key] for key in sorted(converted_rows)]
        target_path.parent.mkdir(parents=True, exist_ok=True)
        if rows:
            target_path.write_text(json.dumps(rows, separators=(",", ":")), encoding="utf-8")
        return {
            "ok": bool(rows),
            "raw_dir": str(raw_dir),
            "target_path": str(target_path),
            "target_exists": target_path.exists(),
            "target_sha256": (
                file_hash(str(target_path)) if target_path.is_file() else ""
            ),
            "converted_candles": len(rows),
            "first_candle_ms": rows[0][0] if rows else None,
            "last_candle_ms": rows[-1][0] if rows else None,
            "source_files_count": len(source_files),
            "source_files_sample": source_files[:20],
            "errors": errors[:20],
            "dataformat_ohlcv": "json",
            "source_trust": "official_public_binance_vision_converted_for_freqtrade",
        }

    def _timeframe_milliseconds(self, timeframe):
        match = re.fullmatch(r"(\d+)([mhdw])", str(timeframe or "").lower())
        if not match:
            return 0
        value = int(match.group(1))
        unit = {"m": 60, "h": 3600, "d": 86400, "w": 604800}[match.group(2)]
        return value * unit * 1000

    def _timerange_bounds_ms(self, timerange):
        match = re.fullmatch(r"(\d{8})-(\d{8})", str(timerange or ""))
        if not match:
            return None
        start = datetime.strptime(match.group(1), "%Y%m%d").replace(tzinfo=timezone.utc)
        end = datetime.strptime(match.group(2), "%Y%m%d").replace(tzinfo=timezone.utc)
        if end <= start:
            return None
        return int(start.timestamp() * 1000), int(end.timestamp() * 1000)

    def _normalize_exchange_timestamp_ms(self, raw_value):
        ts = int(raw_value)
        if ts > 10_000_000_000_000_000:
            ts //= 1_000_000
        elif ts > 10_000_000_000_000:
            ts //= 1_000
        return ts

    def _archive_period_specs(self, start_ms, end_ms):
        """Use monthly archives for full months and daily archives at edges."""
        cursor = datetime.fromtimestamp(start_ms / 1000, timezone.utc).replace(
            hour=0, minute=0, second=0, microsecond=0
        )
        end = datetime.fromtimestamp(end_ms / 1000, timezone.utc)
        specs = []
        while cursor < end:
            if cursor.month == 12:
                next_month = cursor.replace(
                    year=cursor.year + 1, month=1, day=1
                )
            else:
                next_month = cursor.replace(month=cursor.month + 1, day=1)
            if cursor.day == 1 and next_month <= end:
                specs.append({
                    "period": "monthly",
                    "token": cursor.strftime("%Y-%m"),
                    "start_ms": int(cursor.timestamp() * 1000),
                    "end_ms": int(next_month.timestamp() * 1000),
                })
                cursor = next_month
            else:
                next_day = cursor + timedelta(days=1)
                specs.append({
                    "period": "daily",
                    "token": cursor.strftime("%Y-%m-%d"),
                    "start_ms": int(cursor.timestamp() * 1000),
                    "end_ms": int(min(next_day, end).timestamp() * 1000),
                })
                cursor = next_day
        return specs

    def _download_checked_archive(self, url, target_path):
        """Download one official archive and verify the published SHA256."""
        record = {
            "source_url": url,
            "checksum_url": url + ".CHECKSUM",
            "local_path": str(target_path),
            "ok": False,
            "reused_existing": False,
        }
        try:
            checksum_req = Request(
                record["checksum_url"],
                headers={"User-Agent": f"quant-fabric-worker/{VERSION}"},
            )
            with urlopen(checksum_req, timeout=60) as response:
                checksum_text = response.read().decode("utf-8", errors="replace")
            match = re.search(r"\b([0-9a-fA-F]{64})\b", checksum_text)
            if not match:
                raise ValueError("official_checksum_missing")
            expected_sha = match.group(1).lower()
            record["official_sha256"] = expected_sha
            target_path.parent.mkdir(parents=True, exist_ok=True)
            if target_path.is_file():
                current_sha = hashlib.sha256(target_path.read_bytes()).hexdigest()
                if current_sha == expected_sha:
                    with zipfile.ZipFile(target_path, "r") as archive:
                        archive.testzip()
                    record.update({
                        "ok": True,
                        "reused_existing": True,
                        "actual_sha256": current_sha,
                        "size_bytes": target_path.stat().st_size,
                        "http_status": 200,
                    })
                    return record
            req = Request(url, headers={"User-Agent": f"quant-fabric-worker/{VERSION}"})
            with urlopen(req, timeout=120) as response:
                payload = response.read()
                record["http_status"] = int(getattr(response, "status", 200))
            actual_sha = hashlib.sha256(payload).hexdigest()
            if actual_sha != expected_sha:
                raise ValueError("official_archive_sha256_mismatch")
            part_path = target_path.with_name(target_path.name + ".part")
            part_path.write_bytes(payload)
            with zipfile.ZipFile(part_path, "r") as archive:
                bad_member = archive.testzip()
                if bad_member:
                    raise ValueError(f"zip_member_crc_failed:{bad_member}")
            os.replace(part_path, target_path)
            record.update({
                "ok": True,
                "actual_sha256": actual_sha,
                "size_bytes": len(payload),
            })
        except HTTPError as exc:
            record.update({"http_status": exc.code, "error": str(exc)[:300]})
        except Exception as exc:
            record["error"] = f"{type(exc).__name__}:{exc}"[:300]
            try:
                target_path.with_name(target_path.name + ".part").unlink(missing_ok=True)
            except Exception:
                pass
        return record

    def _prepare_binance_metrics_sidecar(self, layout, spec, run_dir):
        """Build one checksum-pinned 1h sidecar from official 5m USD-M metrics.

        A source-grid defect is not automatically a reason to manufacture a
        value for a downstream hour.  The contract either fails closed, or
        explicitly excludes only an output bucket whose consumed 5m source
        observation is absent or conflicting.  No fill/interpolation path is
        present in this materializer.
        """
        allowed_fields = {
            "sum_open_interest",
            "sum_open_interest_value",
            "sum_taker_long_short_vol_ratio",
        }
        fields = [str(value) for value in spec.get("fields") or []]
        gap_policy = str(spec.get("gap_policy") or "strict_fail_closed")
        data_quality_schema = str(
            spec.get("data_quality_schema_version") or ""
        )
        errors = []
        if str(spec.get("source") or "") != "binance_vision_usdm_daily_metrics":
            errors.append("unsupported_sidecar_source")
        if str(spec.get("source_period") or "") != "5m":
            errors.append("source_period_must_be_5m")
        if str(spec.get("output_period") or "") != "1h":
            errors.append("output_period_must_be_1h")
        if str(spec.get("aggregation") or "") != "last_complete_bucket":
            errors.append("aggregation_must_be_last_complete_bucket")
        if int(spec.get("availability_lag_buckets") or 0) != 1:
            errors.append("availability_lag_buckets_must_equal_1")
        if not fields or not set(fields).issubset(allowed_fields):
            errors.append("sidecar_fields_invalid")
        if gap_policy not in {"strict_fail_closed", "exclude_incomplete_bucket"}:
            errors.append("gap_policy_invalid")
        if (
            gap_policy != "strict_fail_closed"
            and data_quality_schema != "feature_sidecar_data_quality_v2"
        ):
            errors.append("gap_policy_data_quality_schema_invalid")
        try:
            start = datetime.strptime(
                str(spec.get("start_date") or ""), "%Y-%m-%d"
            ).replace(tzinfo=timezone.utc)
            end = datetime.strptime(
                str(spec.get("end_date") or ""), "%Y-%m-%d"
            ).replace(tzinfo=timezone.utc)
            if end <= start:
                errors.append("sidecar_date_window_invalid")
        except ValueError:
            start = end = datetime.now(timezone.utc)
            errors.append("sidecar_date_format_invalid")
        symbol = str(spec.get("symbol") or "").upper()
        if not re.fullmatch(r"[A-Z0-9]{6,20}", symbol):
            errors.append("sidecar_symbol_invalid")
        contract_sha = hashlib.sha256(
            json.dumps(
                spec, sort_keys=True, separators=(",", ":")
            ).encode("utf-8")
        ).hexdigest()
        if errors:
            return {
                "ok": False,
                "feature_id": spec.get("feature_id"),
                "contract_sha256": contract_sha,
                "errors": errors,
            }

        raw_dir = (
            layout["data_path"] / "binance_vision_raw" / symbol / "metrics"
        )
        archives = []
        rows_by_timestamp = {}
        duplicate_rows = 0
        duplicate_identical_rows = 0
        duplicate_conflicting_rows = 0
        duplicate_conflicting_timestamps = set()
        duplicate_conflicting_sample = []
        invalid_rows = 0
        off_grid_rows = 0
        cursor = start
        while cursor < end:
            token = cursor.strftime("%Y-%m-%d")
            filename = f"{symbol}-metrics-{token}.zip"
            url = (
                "https://data.binance.vision/data/futures/um/daily/metrics/"
                f"{symbol}/{filename}"
            )
            record = self._download_checked_archive(url, raw_dir / filename)
            record["date"] = token
            record["csv_members"] = []
            if record.get("ok"):
                try:
                    with zipfile.ZipFile(record["local_path"], "r") as archive:
                        for name in archive.namelist():
                            if not name.lower().endswith(".csv"):
                                continue
                            payload = archive.read(name)
                            member_rows = 0
                            reader = csv.DictReader(
                                io.StringIO(
                                    payload.decode("utf-8", errors="replace")
                                )
                            )
                            for source_row in reader:
                                try:
                                    timestamp = datetime.strptime(
                                        str(source_row.get("create_time") or ""),
                                        "%Y-%m-%d %H:%M:%S",
                                    ).replace(tzinfo=timezone.utc)
                                    timestamp_ms = int(
                                        timestamp.timestamp() * 1000
                                    )
                                    if timestamp.minute % 5 or timestamp.second:
                                        off_grid_rows += 1
                                        continue
                                    normalized = {
                                        key: float(source_row[key])
                                        for key in fields
                                    }
                                    if timestamp_ms in rows_by_timestamp:
                                        duplicate_rows += 1
                                        if rows_by_timestamp[timestamp_ms] == normalized:
                                            duplicate_identical_rows += 1
                                        else:
                                            duplicate_conflicting_rows += 1
                                            duplicate_conflicting_timestamps.add(
                                                timestamp_ms
                                            )
                                            if len(duplicate_conflicting_sample) < 200:
                                                duplicate_conflicting_sample.append(
                                                    timestamp_ms
                                                )
                                        continue
                                    rows_by_timestamp[timestamp_ms] = normalized
                                    member_rows += 1
                                except (KeyError, TypeError, ValueError):
                                    invalid_rows += 1
                            record["csv_members"].append({
                                "name": name,
                                "sha256": hashlib.sha256(payload).hexdigest(),
                                "row_count": member_rows,
                            })
                except Exception as exc:
                    record["ok"] = False
                    record["parse_error"] = f"{type(exc).__name__}:{exc}"[:300]
            archives.append(record)
            cursor += timedelta(days=1)

        output_rows = []
        missing_five_minute_count = 0
        missing_five_minute_sample = []
        missing_output_bucket_count = 0
        missing_output_bucket_sample = []
        consumed_conflicting_timestamp_count = 0
        consumed_conflicting_timestamp_sample = []
        excluded_output_buckets = []
        expected_output_bucket_count = 0
        cursor = start
        five_minutes_ms = 5 * 60 * 1000
        while cursor < end:
            expected_output_bucket_count += 1
            hour_ms = int(cursor.timestamp() * 1000)
            expected = [
                hour_ms + offset * five_minutes_ms for offset in range(12)
            ]
            missing = [
                timestamp for timestamp in expected
                if timestamp not in rows_by_timestamp
            ]
            if missing:
                missing_five_minute_count += len(missing)
                remaining = max(0, 200 - len(missing_five_minute_sample))
                missing_five_minute_sample.extend(missing[:remaining])
            consumed_timestamp = expected[-1]
            if consumed_timestamp not in rows_by_timestamp:
                missing_output_bucket_count += 1
                if len(missing_output_bucket_sample) < 200:
                    missing_output_bucket_sample.append(hour_ms)
                excluded_output_buckets.append({
                    "timestamp_ms": hour_ms,
                    "consumed_source_timestamp_ms": consumed_timestamp,
                    "reason": "missing_consumed_source_observation",
                    "missing_source_timestamps_ms": missing,
                })
            elif consumed_timestamp in duplicate_conflicting_timestamps:
                consumed_conflicting_timestamp_count += 1
                if len(consumed_conflicting_timestamp_sample) < 200:
                    consumed_conflicting_timestamp_sample.append(
                        consumed_timestamp
                    )
                excluded_output_buckets.append({
                    "timestamp_ms": hour_ms,
                    "consumed_source_timestamp_ms": consumed_timestamp,
                    "reason": "conflicting_consumed_source_observation",
                    "missing_source_timestamps_ms": missing,
                })
            else:
                output_rows.append({
                    "timestamp_ms": hour_ms,
                    **rows_by_timestamp[consumed_timestamp],
                })
            cursor += timedelta(hours=1)

        canonical_rows_sha = hashlib.sha256(
            json.dumps(
                output_rows, sort_keys=True, separators=(",", ":")
            ).encode("utf-8")
        ).hexdigest()
        all_archives_ok = bool(archives) and all(
            row.get("ok") for row in archives
        )
        source_grid_continuity_passed = bool(
            missing_five_minute_count == 0
            and duplicate_conflicting_rows == 0
        )
        strict_feature_continuity_passed = bool(
            all_archives_ok
            and output_rows
            and invalid_rows == 0
            and off_grid_rows == 0
            and missing_output_bucket_count == 0
            and consumed_conflicting_timestamp_count == 0
            and len(output_rows) == expected_output_bucket_count
        )
        expected_bucket_ids = {
            int(start.timestamp() * 1000) + offset * 60 * 60 * 1000
            for offset in range(expected_output_bucket_count)
        }
        emitted_bucket_ids = {int(row["timestamp_ms"]) for row in output_rows}
        excluded_bucket_ids = {
            int(row["timestamp_ms"]) for row in excluded_output_buckets
        }
        unresolved_bucket_ids = sorted(
            expected_bucket_ids - emitted_bucket_ids - excluded_bucket_ids
        )
        all_expected_buckets_accounted = bool(
            not unresolved_bucket_ids
            and emitted_bucket_ids.isdisjoint(excluded_bucket_ids)
        )
        exclusion_manifest = {
            "schema_version": "feature_sidecar_exclusion_manifest_v1",
            "feature_id": spec.get("feature_id"),
            "contract_sha256": contract_sha,
            "gap_policy": gap_policy,
            "excluded_output_buckets": excluded_output_buckets,
        }
        exclusion_manifest_sha = hashlib.sha256(
            json.dumps(
                exclusion_manifest, sort_keys=True, separators=(",", ":")
            ).encode("utf-8")
        ).hexdigest()
        exclusion_policy_ready = bool(
            gap_policy == "exclude_incomplete_bucket"
            and all_archives_ok
            and output_rows
            and invalid_rows == 0
            and off_grid_rows == 0
            and all_expected_buckets_accounted
        )
        feature_continuity_passed = bool(
            strict_feature_continuity_passed
            if gap_policy == "strict_fail_closed"
            else exclusion_policy_ready
        )
        ok = feature_continuity_passed
        source_quality_warnings = []
        if missing_five_minute_count and not missing_output_bucket_count:
            source_quality_warnings.append(
                "source_grid_gap_not_consumed_by_last_complete_bucket"
            )
        if (
            duplicate_conflicting_rows
            and not consumed_conflicting_timestamp_count
        ):
            source_quality_warnings.append(
                "source_duplicate_conflict_not_consumed_by_last_complete_bucket"
            )
        archive_identities = [
            {
                "date": row.get("date"),
                "url": row.get("url"),
                "official_sha256": row.get("official_sha256"),
                "actual_sha256": row.get("actual_sha256"),
                "ok": bool(row.get("ok")),
            }
            for row in archives
        ]
        data_quality = {
            "schema_version": "feature_sidecar_data_quality_v2",
            "gap_policy": gap_policy,
            "missing_value_policy": "not_materialized_no_fill",
            "duplicate_policy": (
                "identical_deduplicate; conflicting_consumed_observation_"
                "excluded_or_fail_closed"
            ),
            "time_alignment": {
                "timezone": "UTC",
                "source_cadence_minutes": 5,
                "output_cadence_minutes": 60,
                "consumed_source_offset_minutes": 55,
                "availability_lag_buckets": 1,
                "future_merge": "forbidden",
                "same_bar_use": "forbidden",
            },
            "aggregation": "last_complete_bucket",
            "strict_source_grid_continuity_passed": source_grid_continuity_passed,
            "strict_feature_continuity_passed": strict_feature_continuity_passed,
            "all_expected_buckets_accounted": all_expected_buckets_accounted,
            "excluded_output_bucket_count": len(excluded_output_buckets),
            "excluded_output_buckets": excluded_output_buckets,
            "exclusion_manifest_sha256": exclusion_manifest_sha,
            "unresolved_output_bucket_count": len(unresolved_bucket_ids),
            "unresolved_output_bucket_sample": unresolved_bucket_ids[:200],
            "archive_identities": archive_identities,
        }
        payload = {
            "schema_version": "quant_fabric_feature_sidecar_v2",
            "feature_id": spec.get("feature_id"),
            "source": spec.get("source"),
            "symbol": symbol,
            "source_period": "5m",
            "output_period": "1h",
            "aggregation": "last_complete_bucket",
            "consumed_source_offset_minutes": 55,
            "availability_lag_buckets": 1,
            "contract_sha256": contract_sha,
            "canonical_rows_sha256": canonical_rows_sha,
            "start_date": start.strftime("%Y-%m-%d"),
            "end_date_exclusive": end.strftime("%Y-%m-%d"),
            "records": output_rows,
            "data_quality": data_quality,
        }
        sidecar_path = run_dir / (
            f"feature-sidecar-{str(spec.get('feature_id') or 'metrics')}.json"
        )
        sidecar_path.parent.mkdir(parents=True, exist_ok=True)
        temporary = sidecar_path.with_name(sidecar_path.name + ".part")
        temporary.write_text(
            json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
            encoding="utf-8",
        )
        os.replace(temporary, sidecar_path)
        return {
            "ok": ok,
            "feature_id": spec.get("feature_id"),
            "source": spec.get("source"),
            "symbol": symbol,
            "fields": fields,
            "contract_sha256": contract_sha,
            "canonical_rows_sha256": canonical_rows_sha,
            "sidecar_path": str(sidecar_path),
            "sidecar_file_sha256": file_hash(str(sidecar_path)),
            "archive_count": len(archives),
            "verified_archive_count": sum(
                bool(row.get("ok")) for row in archives
            ),
            "archives": archives,
            "record_count": len(output_rows),
            "first_timestamp_ms": (
                output_rows[0]["timestamp_ms"] if output_rows else None
            ),
            "last_timestamp_ms": (
                output_rows[-1]["timestamp_ms"] if output_rows else None
            ),
            "duplicate_input_rows": duplicate_rows,
            "duplicate_identical_input_rows": duplicate_identical_rows,
            "duplicate_conflicting_input_rows": duplicate_conflicting_rows,
            "duplicate_conflicting_input_sample": (
                duplicate_conflicting_sample
            ),
            "invalid_input_rows": invalid_rows,
            "off_grid_rows": off_grid_rows,
            "missing_five_minute_count": missing_five_minute_count,
            "missing_five_minute_sample": missing_five_minute_sample,
            "missing_source_five_minute_count": missing_five_minute_count,
            "missing_source_five_minute_sample": missing_five_minute_sample,
            "expected_output_bucket_count": expected_output_bucket_count,
            "missing_output_bucket_count": missing_output_bucket_count,
            "missing_output_bucket_sample": missing_output_bucket_sample,
            "excluded_output_bucket_count": len(excluded_output_buckets),
            "excluded_output_bucket_sample": excluded_output_buckets[:200],
            "excluded_output_buckets": excluded_output_buckets,
            "exclusion_manifest_sha256": exclusion_manifest_sha,
            "unresolved_output_bucket_count": len(unresolved_bucket_ids),
            "unresolved_output_bucket_sample": unresolved_bucket_ids[:200],
            "all_expected_buckets_accounted": all_expected_buckets_accounted,
            "consumed_conflicting_timestamp_count": (
                consumed_conflicting_timestamp_count
            ),
            "consumed_conflicting_timestamp_sample": (
                consumed_conflicting_timestamp_sample
            ),
            "source_grid_continuity_passed": source_grid_continuity_passed,
            "strict_feature_continuity_passed": strict_feature_continuity_passed,
            "feature_continuity_passed": feature_continuity_passed,
            "continuity_passed": feature_continuity_passed,
            "data_quality_schema_version": "feature_sidecar_data_quality_v2",
            "gap_policy": gap_policy,
            "source_quality_warnings": source_quality_warnings,
            "anti_lookahead": {
                "only_complete_source_buckets": True,
                "consumed_source_offset_minutes": 55,
                "strategy_availability_lag_buckets": 1,
                "interpolation": "forbidden",
            },
            "errors": errors,
        }

    def _prepare_feature_sidecars(self, layout, params, run_dir):
        specs = params.get("feature_sidecars") or []
        if not specs:
            return {
                "required": False,
                "all_ready": True,
                "sidecars": [],
                "environment": {},
            }
        if not isinstance(specs, list) or len(specs) != 1:
            return {
                "required": True,
                "all_ready": False,
                "sidecars": [],
                "environment": {},
                "errors": ["exactly_one_feature_sidecar_required"],
            }
        sidecar = self._prepare_binance_metrics_sidecar(
            layout, specs[0], run_dir
        )
        environment = {}
        if sidecar.get("ok"):
            environment["QF_RESEARCH_FEATURE_SIDECAR"] = str(
                sidecar["sidecar_path"]
            )
        return {
            "required": True,
            "all_ready": bool(sidecar.get("ok")),
            "sidecars": [sidecar],
            "environment": environment,
            "contract_sha256": sidecar.get("contract_sha256"),
            "canonical_rows_sha256": sidecar.get("canonical_rows_sha256"),
        }

    def _prepare_deterministic_validator_metadata(
        self, params, run_dir, pairs, market_type, layout=None
    ):
        """Fetch and verify one immutable offline metadata bundle from Hub.

        A task without this explicit contract remains on the normal Freqtrade
        path.  A task with the contract is fail-closed: it can only consume an
        exact Hub-served artifact over the Worker pinned-TLS transport and its
        child process receives an exchange-network kill switch.
        """
        contract = params.get("deterministic_validator_metadata")
        if contract is None:
            return {
                "required": False,
                "all_ready": True,
                "environment": {},
                "semantic_class": "NOT_REQUESTED",
            }
        result = {
            "required": True,
            "all_ready": False,
            "environment": {},
            "errors": [],
            "network_mode": "offline_replay_fail_closed",
            "materialization_stage": "contract_validation",
            "materialization_substage": "contract_validation",
            "materialization_durability_mode": "not_completed",
            "failure_observation_schema_version": (
                "deterministic_validator_metadata_failure_observation_v2"
                if isinstance(params.get("metadata_preflight_observability"), dict)
                and params["metadata_preflight_observability"].get("capability")
                == "freqtrade_offline_market_metadata_failure_stage_observability_v1123_90"
                else "deterministic_validator_metadata_failure_observation_v1"
            ),
        }
        if not isinstance(contract, dict):
            result["errors"].append("metadata_contract_not_object")
            return result
        contract_hash_algorithm = (
            "sha256_canonical_json_utf8_sort_keys_compact_v1"
        )
        expected_schema = "deterministic_validator_execution_contract_v1"
        if contract.get("schema_version") != expected_schema:
            result["errors"].append("metadata_contract_schema_invalid")
        if contract.get("metadata_bundle_schema_version") != (
            "deterministic_validator_metadata_bundle_v1"
        ):
            result["errors"].append("metadata_bundle_schema_invalid")
        if contract.get("metadata_semantic_class") != (
            "AS_OF_AUTHORITATIVE_SNAPSHOT"
        ):
            result["errors"].append("metadata_semantic_class_invalid")
        if contract.get("historical_truth") is not False:
            result["errors"].append("metadata_must_not_claim_historical_truth")
        if contract.get("network_mode") != "offline_replay_fail_closed":
            result["errors"].append("metadata_network_mode_invalid")
        if contract.get("execution_assumption_semantic_class") != (
            "PRE_REGISTERED_EXECUTION_ASSUMPTION"
        ):
            result["errors"].append("metadata_execution_assumption_semantics_invalid")
        if contract.get("fee_source") != "task_explicit_only":
            result["errors"].append("metadata_fee_source_invalid")
        if str(market_type).lower() != "futures":
            result["errors"].append("metadata_requires_futures_market_type")
        if str(params.get("exchange") or "binanceusdm").lower() != "binanceusdm":
            result["errors"].append("metadata_requires_binanceusdm")
        filename = str(contract.get("bundle_filename") or "")
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{1,120}\.json", filename):
            result["errors"].append("metadata_bundle_filename_invalid")
        expected_bundle_sha = str(contract.get("bundle_sha256") or "").lower()
        expected_contract_sha = str(contract.get("execution_contract_sha256") or "").lower()
        expected_raw_source_sha = str(
            contract.get("raw_exchange_info_sha256") or ""
        ).lower()
        contract_identity = {
            key: value
            for key, value in contract.items()
            if key != "execution_contract_sha256"
        }
        actual_contract_sha = hashlib.sha256(
            json.dumps(
                contract_identity,
                ensure_ascii=True,
                sort_keys=True,
                separators=(",", ":"),
            ).encode("utf-8")
        ).hexdigest()
        if contract.get("contract_hash_algorithm") != contract_hash_algorithm:
            result["errors"].append("metadata_contract_hash_algorithm_invalid")
        if not re.fullmatch(r"[0-9a-f]{64}", expected_bundle_sha):
            result["errors"].append("metadata_bundle_sha256_invalid")
        if not re.fullmatch(r"[0-9a-f]{64}", expected_contract_sha):
            result["errors"].append("metadata_execution_contract_sha256_invalid")
        elif actual_contract_sha != expected_contract_sha:
            result["errors"].append("metadata_execution_contract_hash_mismatch")
        if not re.fullmatch(r"[0-9a-f]{64}", expected_raw_source_sha):
            result["errors"].append("metadata_raw_exchange_info_sha256_invalid")
        required_symbols = contract.get("required_symbols")
        if not isinstance(required_symbols, list) or not required_symbols:
            result["errors"].append("metadata_required_symbols_invalid")
            required_symbols = []
        required_symbols = sorted(set(str(item) for item in required_symbols if str(item)))
        expected_pairs = sorted(set(str(item) for item in pairs))
        if required_symbols != expected_pairs:
            result["errors"].append("metadata_required_symbols_pair_mismatch")
        if result["errors"]:
            return result
        bundle_url = f"{self.api_url}/api/package/{filename}"
        try:
            metadata_root, bundle_path, audit_path = self._metadata_compact_workspace(
                layout=(
                    layout
                    if isinstance(layout, dict)
                    else {"backtest_results_path": Path(run_dir).parent}
                ),
                run_dir=run_dir,
                bundle_sha256=expected_bundle_sha,
                contract_sha256=expected_contract_sha,
            )
        except RuntimeError as exc:
            result["materialization_stage"] = "bundle_download"
            result["materialization_substage"] = "bundle_destination_prepare"
            result["errors"].append(str(exc))
            return result
        try:
            result["materialization_stage"] = "bundle_download"
            result["materialization_substage"] = "bundle_transport_fetch"
            self._download_metadata_bundle_atomically(
                bundle_url, bundle_path, timeout=90
            )
            result["materialization_durability_mode"] = (
                "write_flush_fsync_atomic_replace_v1"
            )
            result["materialization_stage"] = "bundle_hash"
            result["materialization_substage"] = "bundle_hash"
            actual_bundle_sha = file_hash(str(bundle_path))
            if actual_bundle_sha != expected_bundle_sha:
                raise RuntimeError("metadata_bundle_hash_mismatch")
            result["materialization_stage"] = "bundle_parse"
            result["materialization_substage"] = "bundle_parse"
            bundle = json.loads(bundle_path.read_text(encoding="utf-8"))
            if not isinstance(bundle, dict):
                raise RuntimeError("metadata_bundle_not_object")
            result["materialization_stage"] = "bundle_semantic_validation"
            result["materialization_substage"] = "bundle_semantic_validation"
            if bundle.get("schema_version") != contract.get("metadata_bundle_schema_version"):
                raise RuntimeError("metadata_bundle_schema_mismatch")
            if bundle.get("semantic_class") != contract.get("metadata_semantic_class"):
                raise RuntimeError("metadata_bundle_semantic_class_mismatch")
            if bundle.get("historical_truth") is not False:
                raise RuntimeError("metadata_bundle_historical_truth_claim")
            if bundle.get("network_mode") != contract.get("network_mode"):
                raise RuntimeError("metadata_bundle_network_mode_mismatch")
            exchange = bundle.get("exchange") if isinstance(bundle.get("exchange"), dict) else {}
            if str(exchange.get("ccxt_id") or "").lower() != "binanceusdm":
                raise RuntimeError("metadata_bundle_exchange_invalid")
            bundle_symbols = exchange.get("symbols")
            if not isinstance(bundle_symbols, list):
                raise RuntimeError("metadata_bundle_symbols_missing")
            raw_symbol_ids = {
                str(item.get("symbol") or "")
                for item in bundle_symbols
                if isinstance(item, dict)
            }
            expected_raw_ids = {
                symbol.split(":", 1)[0].replace("/", "")
                for symbol in required_symbols
            }
            if not expected_raw_ids.issubset(raw_symbol_ids):
                raise RuntimeError("metadata_bundle_required_symbol_missing")
            source = bundle.get("source") if isinstance(bundle.get("source"), dict) else {}
            raw_source_sha = str(source.get("raw_exchange_info_sha256") or "").lower()
            if not re.fullmatch(r"[0-9a-f]{64}", raw_source_sha):
                raise RuntimeError("metadata_bundle_raw_source_sha_missing")
            if raw_source_sha != expected_raw_source_sha:
                raise RuntimeError("metadata_bundle_raw_source_sha_mismatch")
            if str(exchange.get("freqtrade_version_expected") or "") != str(
                contract.get("freqtrade_version_expected") or ""
            ):
                raise RuntimeError("metadata_bundle_freqtrade_version_contract_mismatch")
            if str(exchange.get("ccxt_version_expected") or "") != str(
                contract.get("ccxt_version_expected") or ""
            ):
                raise RuntimeError("metadata_bundle_ccxt_version_contract_mismatch")
            assumptions = bundle.get("execution_assumptions") if isinstance(bundle.get("execution_assumptions"), dict) else {}
            if assumptions.get("semantic_class") != contract.get("execution_assumption_semantic_class"):
                raise RuntimeError("metadata_bundle_execution_assumption_mismatch")
            if assumptions.get("fee_source") != contract.get("fee_source"):
                raise RuntimeError("metadata_bundle_fee_source_mismatch")
        except Exception as exc:
            code = str(exc).strip()
            if code.startswith("metadata_bundle_destination_prepare_"):
                result["materialization_substage"] = "bundle_destination_prepare"
            elif code.startswith("metadata_bundle_destination_write_"):
                result["materialization_substage"] = "bundle_destination_write"
            elif code.startswith("metadata_bundle_destination_flush_"):
                result["materialization_substage"] = "bundle_destination_flush"
            elif code.startswith("metadata_bundle_destination_sync_"):
                result["materialization_substage"] = "bundle_destination_sync"
            elif code.startswith("metadata_bundle_destination_activate_"):
                result["materialization_substage"] = "bundle_destination_activate"
            result["errors"].append(str(exc)[:300])
            return result
        result["materialization_stage"] = "offline_support_files"
        result["materialization_substage"] = "offline_support_files"
        launcher = Path(__file__).resolve().parent / "qf_freqtrade_offline_launcher.py"
        support = Path(__file__).resolve().parent / "qf_freqtrade_offline_metadata.py"
        if not launcher.is_file() or not support.is_file():
            result["errors"].append("metadata_offline_launcher_or_support_missing")
            return result
        environment = {
            "QF_FREQTRADE_OFFLINE_METADATA_BUNDLE": str(bundle_path),
            "QF_FREQTRADE_OFFLINE_METADATA_BUNDLE_SHA256": expected_bundle_sha,
            "QF_FREQTRADE_OFFLINE_METADATA_CONTRACT_SHA256": expected_contract_sha,
            "QF_FREQTRADE_OFFLINE_METADATA_CONTRACT_HASH_ALGORITHM": contract_hash_algorithm,
            "QF_FREQTRADE_OFFLINE_METADATA_REQUIRED_SYMBOLS": json.dumps(
                required_symbols, ensure_ascii=True, separators=(",", ":")
            ),
            "QF_FREQTRADE_OFFLINE_METADATA_AUDIT_PATH": str(audit_path),
        }
        result.update({
            "all_ready": True,
            "materialization_stage": "prepared",
            "materialization_substage": "prepared",
            "materialization_workspace_mode": "compact_content_task_scoped_v1",
            "environment": environment,
            "bundle_url": bundle_url,
            "bundle_path": str(bundle_path),
            "bundle_sha256": expected_bundle_sha,
            "execution_contract_sha256": expected_contract_sha,
            "raw_exchange_info_sha256": raw_source_sha,
            "contract_hash_algorithm": contract_hash_algorithm,
            "freqtrade_version_expected": str(
                contract.get("freqtrade_version_expected") or ""
            ),
            "ccxt_version_expected": str(contract.get("ccxt_version_expected") or ""),
            "required_symbols": required_symbols,
            "metadata_semantic_class": contract.get("metadata_semantic_class"),
            "execution_assumption_semantic_class": contract.get(
                "execution_assumption_semantic_class"
            ),
            "historical_truth": False,
            "launcher_path": str(launcher),
            "support_path": str(support),
            "launcher_sha256": file_hash(str(launcher)),
            "support_sha256": file_hash(str(support)),
            "runtime_audit_path": str(audit_path),
        })
        return result

    def _backtest_input_dataset_manifest(
        self, layout, pairs, timeframe, data_prepare, sidecar_prepare,
        metadata_prepare=None,
    ):
        components = []
        for row in data_prepare.get("conversions") or []:
            if not isinstance(row, dict) or not row.get("target_sha256"):
                continue
            components.append({
                "kind": "ohlcv",
                "pair": row.get("pair"),
                "timeframe": row.get("timeframe"),
                "sha256": row.get("target_sha256"),
                "row_count": row.get("converted_candles"),
                "first_timestamp_ms": row.get("first_candle_ms"),
                "last_timestamp_ms": row.get("last_candle_ms"),
            })
        for pair in pairs:
            for data_type in ("mark", "funding_rate"):
                path = self._freqtrade_aux_json_path(
                    layout, pair, timeframe, data_type
                )
                if not path.is_file():
                    continue
                try:
                    rows = json.loads(path.read_text(encoding="utf-8"))
                except Exception:
                    rows = []
                components.append({
                    "kind": data_type,
                    "pair": pair,
                    "timeframe": timeframe,
                    "sha256": file_hash(str(path)),
                    "row_count": len(rows) if isinstance(rows, list) else 0,
                    "first_timestamp_ms": (
                        rows[0][0] if isinstance(rows, list) and rows else None
                    ),
                    "last_timestamp_ms": (
                        rows[-1][0] if isinstance(rows, list) and rows else None
                    ),
                })
        for row in sidecar_prepare.get("sidecars") or []:
            if not isinstance(row, dict) or not row.get(
                "canonical_rows_sha256"
            ):
                continue
            components.append({
                "kind": "feature_sidecar",
                "feature_id": row.get("feature_id"),
                "source": row.get("source"),
                "symbol": row.get("symbol"),
                "sha256": row.get("canonical_rows_sha256"),
                "file_sha256": row.get("sidecar_file_sha256"),
                "contract_sha256": row.get("contract_sha256"),
                "data_quality_schema_version": row.get(
                    "data_quality_schema_version"
                ),
                "gap_policy": row.get("gap_policy"),
                "exclusion_manifest_sha256": row.get(
                    "exclusion_manifest_sha256"
                ),
                "excluded_output_bucket_count": row.get(
                    "excluded_output_bucket_count"
                ),
                "all_expected_buckets_accounted": row.get(
                    "all_expected_buckets_accounted"
                ),
                "row_count": row.get("record_count"),
                "first_timestamp_ms": row.get("first_timestamp_ms"),
                "last_timestamp_ms": row.get("last_timestamp_ms"),
            })
        if isinstance(metadata_prepare, dict) and metadata_prepare.get("required"):
            components.append({
                "kind": "deterministic_validator_metadata",
                "sha256": metadata_prepare.get("bundle_sha256"),
                "execution_contract_sha256": metadata_prepare.get(
                    "execution_contract_sha256"
                ),
                "raw_exchange_info_sha256": metadata_prepare.get(
                    "raw_exchange_info_sha256"
                ),
                "semantic_class": metadata_prepare.get(
                    "metadata_semantic_class"
                ),
                "execution_assumption_semantic_class": metadata_prepare.get(
                    "execution_assumption_semantic_class"
                ),
                "network_mode": metadata_prepare.get("network_mode"),
                "required_symbols": metadata_prepare.get("required_symbols") or [],
                "historical_truth": False,
            })
        components.sort(
            key=lambda row: json.dumps(
                row, sort_keys=True, separators=(",", ":")
            )
        )
        identity = {
            "schema_version": "backtest_input_dataset_manifest_v1",
            "components": components,
        }
        identity["input_dataset_sha256"] = hashlib.sha256(
            json.dumps(
                identity, sort_keys=True, separators=(",", ":")
            ).encode("utf-8")
        ).hexdigest()
        return identity

    def _download_futures_component_archives(
        self, layout, pair, timeframe, component, start_ms, end_ms
    ):
        symbol = self._binance_symbol(pair)
        raw_dir = (
            layout["data_path"] / "binance_vision_raw" / symbol / timeframe
            if component == "klines"
            else layout["data_path"] / "binance_vision_raw" / symbol / timeframe / component
        )
        records = []
        for spec in self._archive_period_specs(start_ms, end_ms):
            filename = f"{symbol}-{timeframe}-{spec['token']}.zip"
            url = (
                "https://data.binance.vision/data/futures/um/"
                f"{spec['period']}/{component}/{symbol}/{timeframe}/{filename}"
            )
            record = self._download_checked_archive(url, raw_dir / filename)
            record.update(spec)
            records.append(record)
        return {
            "component": component,
            "pair": pair,
            "timeframe": timeframe,
            "source_trust": "official_binance_public_data_sha256_verified",
            "official_repository": "https://github.com/binance/binance-public-data",
            "records": records,
            "expected_archive_count": len(records),
            "verified_archive_count": sum(bool(row.get("ok")) for row in records),
            "manifest_complete": bool(records) and all(row.get("ok") for row in records),
        }

    def _parse_kline_archive_rows(self, records):
        rows = {}
        duplicate_rows = 0
        invalid_rows = 0
        for record in records:
            if not record.get("ok"):
                continue
            try:
                with zipfile.ZipFile(record["local_path"], "r") as archive:
                    for name in archive.namelist():
                        if not name.lower().endswith(".csv"):
                            continue
                        text = archive.read(name).decode("utf-8", errors="replace")
                        for parts in csv.reader(io.StringIO(text)):
                            if len(parts) < 6 or not str(parts[0]).strip().isdigit():
                                continue
                            try:
                                ts_ms = self._normalize_exchange_timestamp_ms(parts[0])
                                row = [
                                    ts_ms,
                                    float(parts[1]),
                                    float(parts[2]),
                                    float(parts[3]),
                                    float(parts[4]),
                                    float(parts[5]),
                                ]
                                if ts_ms in rows:
                                    duplicate_rows += 1
                                rows[ts_ms] = row
                            except Exception:
                                invalid_rows += 1
            except Exception:
                invalid_rows += 1
        return {
            "rows": [rows[key] for key in sorted(rows)],
            "duplicate_input_rows": duplicate_rows,
            "invalid_input_rows": invalid_rows,
        }

    def _freqtrade_aux_json_path(self, layout, pair, timeframe, data_type):
        data_dir = layout["data_path"] / "futures"
        return data_dir / (
            f"{self._freqtrade_pair_filename(pair)}-{timeframe}-{data_type}.json"
        )

    def _merge_write_freqtrade_rows(self, target_path, incoming_rows):
        merged = {}
        if target_path.is_file():
            try:
                existing = json.loads(target_path.read_text(encoding="utf-8"))
                for row in existing if isinstance(existing, list) else []:
                    if isinstance(row, list) and len(row) >= 6:
                        merged[int(row[0])] = row[:6]
            except Exception:
                merged = {}
        for row in incoming_rows:
            if isinstance(row, list) and len(row) >= 6:
                merged[int(row[0])] = row[:6]
        rows = [merged[key] for key in sorted(merged)]
        target_path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = target_path.with_name(target_path.name + ".part")
        tmp_path.write_text(json.dumps(rows, separators=(",", ":")), encoding="utf-8")
        os.replace(tmp_path, target_path)
        return rows

    def _regular_series_continuity(self, rows, start_ms, end_ms, step_ms):
        timestamps = sorted({
            int(row[0]) for row in rows
            if isinstance(row, list) and row and start_ms <= int(row[0]) < end_ms
        })
        timestamp_set = set(timestamps)
        expected_count = max(0, (end_ms - start_ms) // step_ms)
        missing_sample = []
        missing_count = 0
        expected = start_ms
        while expected < end_ms:
            if expected not in timestamp_set:
                missing_count += 1
                if len(missing_sample) < 200:
                    missing_sample.append(expected)
            expected += step_ms
        off_grid = [
            ts for ts in timestamps if (ts - start_ms) % step_ms != 0
        ]
        passed = bool(
            expected_count > 0
            and len(timestamps) == expected_count
            and missing_count == 0
            and not off_grid
        )
        return {
            "passed": passed,
            "required_start_ms": start_ms,
            "required_end_exclusive_ms": end_ms,
            "step_ms": step_ms,
            "expected_rows": expected_count,
            "actual_rows": len(timestamps),
            "missing_count": missing_count,
            "missing_timestamps_sample": missing_sample,
            "off_grid_count": len(off_grid),
            "first_timestamp_ms": timestamps[0] if timestamps else None,
            "last_timestamp_ms": timestamps[-1] if timestamps else None,
        }

    def _missing_regular_timestamps(self, rows, start_ms, end_ms, step_ms):
        present = {
            int(row[0]) for row in rows
            if isinstance(row, list) and row and start_ms <= int(row[0]) < end_ms
        }
        return [
            ts for ts in range(start_ms, end_ms, step_ms) if ts not in present
        ]

    def _download_mark_price_gap_rows(
        self, pair, timeframe, missing_timestamps, step_ms
    ):
        """Repair bounded public-data gaps from Binance's official USD-M API."""
        requested = sorted({int(value) for value in missing_timestamps})
        if not requested:
            return {
                "rows": [],
                "records": [],
                "requested_count": 0,
                "recovered_count": 0,
                "source_complete": True,
            }
        ranges = []
        range_start = previous = requested[0]
        for timestamp in requested[1:]:
            if timestamp != previous + step_ms:
                ranges.append((range_start, previous))
                range_start = timestamp
            previous = timestamp
        ranges.append((range_start, previous))
        if len(ranges) > 16 or len(requested) > 1500 * 16:
            return {
                "rows": [],
                "records": [],
                "requested_count": len(requested),
                "recovered_count": 0,
                "source_complete": False,
                "error": "mark_price_gap_repair_budget_exceeded",
            }
        symbol = self._binance_symbol(pair)
        recovered = {}
        records = []
        for start_ms, last_ms in ranges:
            cursor = start_ms
            while cursor <= last_ms:
                chunk_last = min(last_ms, cursor + (1500 - 1) * step_ms)
                limit = int((chunk_last - cursor) // step_ms) + 1
                url = (
                    "https://fapi.binance.com/fapi/v1/markPriceKlines"
                    f"?symbol={symbol}&interval={timeframe}&startTime={cursor}"
                    f"&endTime={chunk_last + step_ms - 1}&limit={limit}"
                )
                record = {
                    "source_kind": "binance_usdm_mark_price_klines_api",
                    "source_url": url,
                    "requested_start_ms": cursor,
                    "requested_end_ms": chunk_last,
                    "requested_count": limit,
                    "ok": False,
                }
                try:
                    request = Request(
                        url, headers={"User-Agent": f"quant-fabric-worker/{VERSION}"}
                    )
                    with urlopen(request, timeout=60) as response:
                        payload = response.read()
                        record["http_status"] = int(getattr(response, "status", 200))
                    values = json.loads(payload.decode("utf-8"))
                    for item in values if isinstance(values, list) else []:
                        if not isinstance(item, list) or len(item) < 6:
                            continue
                        timestamp = self._normalize_exchange_timestamp_ms(item[0])
                        if timestamp not in requested:
                            continue
                        recovered[timestamp] = [
                            timestamp,
                            float(item[1]),
                            float(item[2]),
                            float(item[3]),
                            float(item[4]),
                            float(item[5]),
                        ]
                    record.update({
                        "ok": bool(values),
                        "row_count": len(values) if isinstance(values, list) else 0,
                        "response_sha256": hashlib.sha256(payload).hexdigest(),
                    })
                except Exception as exc:
                    record["error"] = f"{type(exc).__name__}:{exc}"[:300]
                records.append(record)
                cursor = chunk_last + step_ms
        recovered_requested = sorted(set(recovered).intersection(requested))
        return {
            "rows": [recovered[key] for key in recovered_requested],
            "records": records,
            "requested_count": len(requested),
            "recovered_count": len(recovered_requested),
            "source_complete": bool(
                recovered_requested == requested and all(row.get("ok") for row in records)
            ),
        }

    def _funding_month_specs(self, start_ms, end_ms):
        cursor = datetime.fromtimestamp(start_ms / 1000, timezone.utc).replace(
            day=1, hour=0, minute=0, second=0, microsecond=0
        )
        end = datetime.fromtimestamp(end_ms / 1000, timezone.utc)
        specs = []
        while cursor < end:
            if cursor.month == 12:
                next_month = cursor.replace(year=cursor.year + 1, month=1)
            else:
                next_month = cursor.replace(month=cursor.month + 1)
            specs.append({
                "token": cursor.strftime("%Y-%m"),
                "start_ms": max(start_ms, int(cursor.timestamp() * 1000)),
                "end_ms": min(end_ms, int(next_month.timestamp() * 1000)),
            })
            cursor = next_month
        return specs

    def _download_funding_history(self, layout, pair, timeframe, start_ms, end_ms):
        symbol = self._binance_symbol(pair)
        raw_dir = layout["data_path"] / "binance_vision_raw" / symbol / timeframe / "fundingRate"
        rows = {}
        sources = []
        invalid_rows = 0
        for spec in self._funding_month_specs(start_ms, end_ms):
            filename = f"{symbol}-fundingRate-{spec['token']}.zip"
            url = (
                "https://data.binance.vision/data/futures/um/monthly/"
                f"fundingRate/{symbol}/{filename}"
            )
            archive_record = self._download_checked_archive(url, raw_dir / filename)
            archive_record.update(spec)
            archive_record["source_kind"] = "binance_public_data_monthly"
            if archive_record.get("ok"):
                try:
                    with zipfile.ZipFile(archive_record["local_path"], "r") as archive:
                        for name in archive.namelist():
                            if not name.lower().endswith(".csv"):
                                continue
                            text = archive.read(name).decode("utf-8", errors="replace")
                            for parts in csv.reader(io.StringIO(text)):
                                if len(parts) < 3 or not str(parts[0]).strip().isdigit():
                                    continue
                                try:
                                    ts_ms = self._normalize_exchange_timestamp_ms(parts[0])
                                    rows[ts_ms] = [ts_ms, float(parts[2]), 0.0, 0.0, 0.0, 0.0]
                                except Exception:
                                    invalid_rows += 1
                except Exception as exc:
                    archive_record["ok"] = False
                    archive_record["parse_error"] = str(exc)[:300]
            if not archive_record.get("ok"):
                api_url = (
                    "https://fapi.binance.com/fapi/v1/fundingRate"
                    f"?symbol={symbol}&startTime={spec['start_ms']}"
                    f"&endTime={spec['end_ms'] - 1}&limit=1000"
                )
                api_record = {
                    **spec,
                    "source_kind": "binance_usdm_funding_rate_api",
                    "source_url": api_url,
                    "ok": False,
                }
                try:
                    req = Request(api_url, headers={"User-Agent": f"quant-fabric-worker/{VERSION}"})
                    with urlopen(req, timeout=60) as response:
                        payload = response.read()
                        api_record["http_status"] = int(getattr(response, "status", 200))
                    values = json.loads(payload.decode("utf-8"))
                    for item in values if isinstance(values, list) else []:
                        ts_ms = int(item["fundingTime"])
                        rows[ts_ms] = [ts_ms, float(item["fundingRate"]), 0.0, 0.0, 0.0, 0.0]
                    api_record.update({
                        "ok": bool(values),
                        "row_count": len(values) if isinstance(values, list) else 0,
                        "response_sha256": hashlib.sha256(payload).hexdigest(),
                    })
                except Exception as exc:
                    api_record["error"] = f"{type(exc).__name__}:{exc}"[:300]
                sources.append({"archive": archive_record, "fallback": api_record})
            else:
                sources.append({"archive": archive_record})
        target_path = self._freqtrade_aux_json_path(
            layout, pair, timeframe, "funding_rate"
        )
        merged_rows = self._merge_write_freqtrade_rows(
            target_path, [rows[key] for key in sorted(rows)]
        )
        return {
            "rows": merged_rows,
            "sources": sources,
            "source_complete": bool(sources) and all(
                item.get("archive", {}).get("ok")
                or item.get("fallback", {}).get("ok")
                for item in sources
            ),
            "invalid_input_rows": invalid_rows,
            "target_path": str(target_path),
            "target_sha256": hashlib.sha256(target_path.read_bytes()).hexdigest(),
        }

    def _funding_series_continuity(self, rows, start_ms, end_ms):
        timestamps = sorted({
            int(row[0]) for row in rows
            if isinstance(row, list)
            and row
            and start_ms - 8 * 3600 * 1000 <= int(row[0]) < end_ms + 8 * 3600 * 1000
        })
        gaps = [right - left for left, right in zip(timestamps, timestamps[1:])]
        max_gap = max(gaps, default=0)
        max_expected_gap = 8 * 3600 * 1000 + 5 * 60 * 1000
        first_ok = bool(timestamps and timestamps[0] <= start_ms + 8 * 3600 * 1000)
        last_ok = bool(timestamps and timestamps[-1] >= end_ms - 8 * 3600 * 1000)
        return {
            "passed": bool(first_ok and last_ok and max_gap <= max_expected_gap),
            "required_start_ms": start_ms,
            "required_end_exclusive_ms": end_ms,
            "actual_rows": len(timestamps),
            "first_timestamp_ms": timestamps[0] if timestamps else None,
            "last_timestamp_ms": timestamps[-1] if timestamps else None,
            "first_boundary_ok": first_ok,
            "last_boundary_ok": last_ok,
            "maximum_gap_ms": max_gap,
            "maximum_allowed_gap_ms": max_expected_gap,
        }

    def _conversion_window_check(self, conversion, timeframe, params):
        bounds = self._timerange_bounds_ms(params.get("timerange"))
        if not bounds:
            return {
                "requested_window_ready": bool(conversion.get("ok")),
                "requested_timerange": str(params.get("timerange") or ""),
                "coverage_reason": "no_fixed_timerange_window_check",
            }
        start_ms, end_ms = bounds
        startup_by_tf = params.get("startup_candle_count_by_timeframe")
        if not isinstance(startup_by_tf, dict):
            startup_by_tf = {}
        startup = int(startup_by_tf.get(str(timeframe)) or 0)
        tf_ms = self._timeframe_milliseconds(timeframe)
        required_first_ms = start_ms - (startup * tf_ms)
        required_last_ms = end_ms - tf_ms
        actual_first_ms = conversion.get("first_candle_ms")
        actual_last_ms = conversion.get("last_candle_ms")
        ready = bool(
            conversion.get("ok")
            and actual_first_ms is not None
            and actual_last_ms is not None
            and int(actual_first_ms) <= required_first_ms
            and int(actual_last_ms) >= required_last_ms
        )
        return {
            "requested_window_ready": ready,
            "requested_timerange": str(params.get("timerange") or ""),
            "startup_candle_count_required": startup,
            "required_first_candle_ms": required_first_ms,
            "required_last_candle_ms": required_last_ms,
            "actual_first_candle_ms": actual_first_ms,
            "actual_last_candle_ms": actual_last_ms,
            "coverage_reason": "window_covered" if ready else "requested_timerange_not_covered",
        }

    def _prepare_backtest_data(self, layout, pairs, timeframe, market_type, params):
        conversions = []
        raw_data_pairs = params.get("data_pairs") or pairs
        if isinstance(raw_data_pairs, str):
            raw_data_pairs = [raw_data_pairs]
        data_pairs = self._normalize_pairs_for_market(raw_data_pairs, market_type)
        requested_timeframes = [str(timeframe)]
        for value in params.get("informative_timeframes") or []:
            value = str(value)
            if value and value not in requested_timeframes:
                requested_timeframes.append(value)
        prepared_artifact = params.get("_prepared_research_input_artifact")
        if params.get("research_input_artifact") is not None:
            if not isinstance(prepared_artifact, dict) or not prepared_artifact.get("ok"):
                return {
                    "timeframe": timeframe,
                    "execution_pairs": pairs,
                    "data_pairs": data_pairs,
                    "requested_timeframes": requested_timeframes,
                    "market_type": market_type,
                    "all_ready": False,
                    "window_coverage_checked": bool(self._timerange_bounds_ms(params.get("timerange"))),
                    "conversions": [],
                    "source_mode": "hub_prepared_offline_invalid",
                    "artifact_errors": (prepared_artifact or {}).get("errors") or ["artifact_not_prepared"],
                }
            artifact_components = prepared_artifact.get("components") or {}
            for pair in data_pairs:
                for requested_timeframe in requested_timeframes:
                    component = "ohlcv"
                    item = artifact_components.get(component) or {}
                    declared = item.get("manifest") if isinstance(item.get("manifest"), dict) else {}
                    component_pair = str(declared.get("pair") or pair)
                    component_timeframe = str(declared.get("timeframe") or requested_timeframe)
                    path = Path(str(item.get("path") or ""))
                    conversion = {
                        "ok": bool(path.is_file() and component_pair == pair and component_timeframe == requested_timeframe),
                        "target_path": str(path),
                        "converted_candles": 0,
                        "first_candle_ms": None,
                        "last_candle_ms": None,
                        "source_trust": "hub_prepared_offline_research_artifact",
                        "artifact_id": prepared_artifact.get("artifact_id"),
                        "artifact_version": prepared_artifact.get("artifact_version"),
                    }
                    if conversion["ok"]:
                        try:
                            rows = json.loads(path.read_text(encoding="utf-8"))
                            if not isinstance(rows, list):
                                raise ValueError("artifact_ohlcv_rows_not_list")
                            timestamps = [int(row[0]) for row in rows if isinstance(row, list) and row]
                            conversion.update({
                                "converted_candles": len(rows),
                                "first_candle_ms": min(timestamps) if timestamps else None,
                                "last_candle_ms": max(timestamps) if timestamps else None,
                            })
                        except Exception as exc:
                            conversion.update({"ok": False, "artifact_rows_error": str(exc)[:240]})
                    conversions.append({
                        "pair": pair,
                        "timeframe": requested_timeframe,
                        **conversion,
                        **self._conversion_window_check(conversion, requested_timeframe, params),
                    })
            return {
                "timeframe": timeframe,
                "execution_pairs": pairs,
                "data_pairs": data_pairs,
                "requested_timeframes": requested_timeframes,
                "market_type": market_type,
                "all_ready": all(
                    item.get("ok") and item.get("requested_window_ready")
                    for item in conversions
                ),
                "window_coverage_checked": bool(self._timerange_bounds_ms(params.get("timerange"))),
                "conversions": conversions,
                "source_mode": "hub_prepared_offline",
                "artifact_id": prepared_artifact.get("artifact_id"),
                "artifact_version": prepared_artifact.get("artifact_version"),
                "artifact_bundle_sha256": prepared_artifact.get("bundle_sha256"),
                "artifact_manifest_sha256": prepared_artifact.get("manifest_sha256"),
            }
        for pair in data_pairs:
            for requested_timeframe in requested_timeframes:
                conversion = self._convert_binance_vision_raw_to_freqtrade_json(
                    layout, pair, requested_timeframe, market_type
                )
                if not conversion.get("ok") and params.get("auto_download_missing_data", True):
                    try:
                        days = int(params.get("days") or 60)
                        download = self._download_binance_vision_klines(
                            layout,
                            pair,
                            requested_timeframe,
                            days,
                            params.get("endpoint_preference", "binance_vision"),
                            bool(params.get("split_mode", True)),
                            bool(params.get("incremental", True)),
                            market_type,
                        )
                        conversion["auto_download"] = download
                        conversion = self._convert_binance_vision_raw_to_freqtrade_json(
                            layout, pair, requested_timeframe, market_type
                        )
                        conversion["auto_download_performed"] = True
                    except Exception as exc:
                        conversion["auto_download_error"] = str(exc)[:500]
                window_check = self._conversion_window_check(
                    conversion, requested_timeframe, params
                )
                conversions.append({
                    "pair": pair,
                    "timeframe": requested_timeframe,
                    **conversion,
                    **window_check,
                })
        return {
            "timeframe": timeframe,
            "execution_pairs": pairs,
            "data_pairs": data_pairs,
            "requested_timeframes": requested_timeframes,
            "market_type": market_type,
            "all_ready": all(
                item.get("ok") and item.get("requested_window_ready")
                for item in conversions
            ),
            "window_coverage_checked": bool(
                self._timerange_bounds_ms(params.get("timerange"))
            ),
            "conversions": conversions,
        }

    def _write_sample_strategy(self, layout):
        strategy_path = layout["strategies_path"] / "QuantFabricSampleStrategy.py"
        strategy_code = """from freqtrade.strategy import IStrategy
from pandas import DataFrame


class QuantFabricSampleStrategy(IStrategy):
    INTERFACE_VERSION = 3
    timeframe = \"5m\"
    can_short = False
    minimal_roi = {\"0\": 0.01}
    stoploss = -0.05
    startup_candle_count = 30

    def populate_indicators(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe[\"ema_fast\"] = dataframe[\"close\"].ewm(span=5, adjust=False).mean()
        dataframe[\"ema_slow\"] = dataframe[\"close\"].ewm(span=20, adjust=False).mean()
        return dataframe

    def populate_entry_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe.loc[
            (dataframe[\"ema_fast\"] > dataframe[\"ema_slow\"]) & (dataframe[\"volume\"] > 0),
            \"enter_long\",
        ] = 1
        return dataframe

    def populate_exit_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe.loc[
            (dataframe[\"ema_fast\"] < dataframe[\"ema_slow\"]) & (dataframe[\"volume\"] > 0),
            \"exit_long\",
        ] = 1
        return dataframe
"""
        existed = strategy_path.exists()
        strategy_path.write_text(strategy_code, encoding="utf-8")
        return strategy_path, existed

    def _base_freqtrade_checks(self, layout):
        dirs = {
            "install_path": layout["install_base"],
            "venv_path": layout["venv_path"],
            "user_data_path": layout["user_data_path"],
            "strategies_path": layout["strategies_path"],
            "data_path": layout["data_path"],
            "backtest_results_path": layout["backtest_results_path"],
            "logs_path": layout["logs_path"],
            "reports_path": layout["reports_path"],
        }
        dirs_ok_map = {name: path.exists() for name, path in dirs.items()}
        python_check = self._run_process([str(layout["python_exe"]), "--version"], timeout=60)
        freqtrade_check = self._run_process(
            self._freqtrade_command(layout, "--version"), timeout=120
        )
        freqtrade_client_check = self._run_process([str(layout["freqtrade_client_exe"]), "--version"], timeout=120)
        process_snapshot = self._freqtrade_process_snapshot()
        process_flags = self._freqtrade_process_flags(process_snapshot)
        trading_key_scan = self._trading_key_scan(layout["install_base"])
        return {
            "dirs_ok": all(dirs_ok_map.values()),
            "dirs_ok_map": {name: str(path) + " | exists=" + str(dirs_ok_map[name]) for name, path in dirs.items()},
            "python": python_check,
            "freqtrade": freqtrade_check,
            "freqtrade_client": freqtrade_client_check,
            "process_snapshot": process_snapshot,
            "process_flags": process_flags,
            "trading_key_scan": trading_key_scan,
            "no_exchange_key_confirmed": not bool(trading_key_scan.get("configured")),
            "no_dry_run_process": not process_flags.get("dry_run_process"),
            "no_live_process": not process_flags.get("live_process"),
            "no_trade_process": not process_flags.get("any_freqtrade_process"),
            "freqtrade_version": ((freqtrade_check.get("stdout") or freqtrade_check.get("stderr") or "").strip() or "unknown"),
            "freqtrade_launcher": "python_module_entrypoint",
            "freqtrade_client_version": ((freqtrade_client_check.get("stdout") or freqtrade_client_check.get("stderr") or "").strip() or "unknown"),
            "python_version": ((python_check.get("stdout") or python_check.get("stderr") or "").strip() or "unknown"),
        }

    def _list_strategies_command(self, layout, *args):
        """Return Freqtrade's stable, machine-readable strategy listing command."""
        return self._freqtrade_command(layout, "list-strategies", "--one-column", *args)

    @staticmethod
    def _listed_strategy_names(result):
        """Parse exact class names without depending on Rich table rendering."""
        names = set()
        for raw_line in str(result.get("stdout") or "").splitlines():
            name = raw_line.strip()
            if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name):
                names.add(name)
        return names

    def _strategy_is_listed(self, result, strategy_class):
        return bool(
            result.get("returncode") == 0
            and str(strategy_class) in self._listed_strategy_names(result)
        )

    def _light_task_allows_coexisting_dry_run(self, params):
        """Allow L01's normal dry-run process during read-only light checks.

        Doctor/list-strategies tasks only inspect the local Freqtrade layout and
        CLI state.  On local-01, a long-lived dry-run is the expected operating
        mode, so its presence must not be treated as a failed safety gate.  Keep
        the default narrow: callers can opt in explicitly, and local-01 receives
        the default because it is the dry-run evidence node.
        """
        value = params.get("coexisting_dry_run_allowed")
        if value is None:
            return str(self.node_id).lower() == "local-01"
        if isinstance(value, bool):
            return value
        return str(value).strip().lower() in {"1", "true", "yes", "y", "allow", "allowed"}

    def _light_task_process_gate(self, checks, params):
        dry_run_process_detected = not checks.get("no_dry_run_process", True)
        coexisting_dry_run_allowed = self._light_task_allows_coexisting_dry_run(params)
        coexisting_dry_run = (
            bool(dry_run_process_detected)
            and bool(coexisting_dry_run_allowed)
            and bool(checks.get("no_live_process"))
        )
        process_gate_ok = bool(
            checks.get("no_live_process")
            and (checks.get("no_trade_process") or coexisting_dry_run)
        )
        return {
            "dry_run_process_detected": bool(dry_run_process_detected),
            "coexisting_dry_run_allowed": bool(coexisting_dry_run_allowed),
            "coexisting_dry_run": bool(coexisting_dry_run),
            "process_gate_ok": bool(process_gate_ok),
            "process_gate_rule": "read-only light checks may coexist with local-01 dry-run when no live process is detected",
        }

    def _finalize_light_evidence(self, task_id, task_type, evidence, evidence_type=None):
        timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        io = getattr(self, "_research_d_io", None)
        evidence_root = io.active_path("evidence") if io is not None and io.active else self.evidence_dir
        evidence_file = evidence_root / f"{task_type}_{self.node_id}_{timestamp}.json"
        if io is not None and io.active:
            evidence["D_task_io_paths"] = {key: str(value) for key, value in io.active["paths"].items()}
        evidence["task_id"] = task_id
        evidence["task_type"] = task_type
        evidence["node_id"] = self.node_id
        evidence["created_at"] = now_iso()
        evidence["evidence_file"] = str(evidence_file)
        provisional_status = evidence.get("result_status") or ("success" if evidence.get("status_ok") else "failed")
        for key, value in self._autonomy_fields(
            task_id,
            task_type,
            provisional_status,
            evidence.get("failure_reason", ""),
            evidence.get("next_action", ""),
        ).items():
            evidence.setdefault(key, value)
        self._safe_write_json(evidence_file, evidence)
        upload = self.upload_evidence(task_id, str(evidence_file), evidence_type or task_type)
        evidence_id = upload.get("file_id") or upload.get("evidence_id")
        upload_status = upload.get("status")
        upload_ok = bool(evidence_id) or upload_status == "stored"
        evidence["evidence_upload"] = upload
        evidence["evidence_id"] = evidence_id or ""
        self._safe_write_json(evidence_file, evidence)
        if evidence.get("result_status") in {"success", "partial", "failed"}:
            status = evidence.get("result_status")
            if status == "success" and not upload_ok:
                status = "partial"
        elif evidence.get("status_ok") and upload_ok:
            status = "success"
        elif evidence.get("status_ok") and not upload_ok:
            status = "partial"
        else:
            status = "failed"
        summary = f"{task_type} {status} — {evidence_file.name}"
        return {
            "status": status,
            "task_id": task_id,
            "node_id": self.node_id,
            "evidence_file": str(evidence_file),
            "evidence_id": evidence_id or "",
            "summary": summary,
            "details": evidence,
            "upload": upload,
            "evidence_count": 1,
        }

    def _execute_freqtrade_basic_doctor(self, task_id, params):
        from qf_worker_host_observability import collect_host_observability
        layout = self._freqtrade_layout(params)
        self._ensure_freqtrade_dirs(layout)
        checks = self._base_freqtrade_checks(layout)
        process_gate = self._light_task_process_gate(checks, params)
        core_ok = checks["dirs_ok"] and checks["python"].get("returncode") == 0 and checks["freqtrade"].get("returncode") == 0 and checks["freqtrade_client"].get("returncode") == 0
        status_ok = core_ok and checks["no_exchange_key_confirmed"] and process_gate["process_gate_ok"]
        health_status = "success_with_running_dryrun" if status_ok and process_gate["coexisting_dry_run"] else ("success" if status_ok else "failed")
        evidence = {
            "status_ok": status_ok,
            "result_status": "success" if status_ok else "failed",
            "health_status": health_status,
            "install_path": str(layout["install_base"]),
            "venv_path": str(layout["venv_path"]),
            "user_data_path": str(layout["user_data_path"]),
            "host_observability": collect_host_observability(layout),
            **checks,
            **process_gate,
            "no_trading_started": True,
            "no_trading_started_by_task": True,
        }
        return self._finalize_light_evidence(task_id, "freqtrade_basic_doctor", evidence)

    def _execute_freqtrade_list_strategies(self, task_id, params):
        layout = self._freqtrade_layout(params)
        self._ensure_freqtrade_dirs(layout)
        strategies = [{"name": path.name, "path": str(path), "size_bytes": path.stat().st_size} for path in sorted(layout["strategies_path"].glob("*.py"))]
        cli = self._run_process(
            self._list_strategies_command(
                layout, "--userdir", layout["user_data_path"]
            ),
            timeout=120,
        )
        checks = self._base_freqtrade_checks(layout)
        process_gate = self._light_task_process_gate(checks, params)
        cli_ok = cli.get("returncode") == 0
        status_ok = cli_ok and checks["no_exchange_key_confirmed"] and process_gate["process_gate_ok"]
        health_status = "success_with_running_dryrun" if status_ok and process_gate["coexisting_dry_run"] else ("success" if status_ok else "failed")
        evidence = {
            "status_ok": status_ok,
            "result_status": "success" if status_ok else "failed",
            "health_status": health_status,
            "strategies_path": str(layout["strategies_path"]),
            "strategies": strategies,
            "strategy_count": len(strategies),
            "listed_strategy_classes": sorted(self._listed_strategy_names(cli)),
            "list_strategies_output_mode": "one_column_exact_class_names",
            "cli_list_strategies": cli,
            **checks,
            **process_gate,
            "no_trading_started": True,
            "no_trading_started_by_task": True,
        }
        return self._finalize_light_evidence(task_id, "freqtrade_list_strategies", evidence)

    def _execute_worker_evidence_freshness_probe(self, task_id, params):
        """Produce a cheap local evidence heartbeat when Hub freshness is DEGRADED.

        This task is intentionally lighter than a doctor/backtest.  It restores
        the evidence line without changing Freqtrade config, dry-run, or live
        state, and gives the Hub enough proof to clear freshness degradation.
        """
        process_snapshot = {}
        process_flags = {}
        no_trade_process = True
        try:
            process_snapshot = self._freqtrade_process_snapshot()
            process_flags = self._freqtrade_process_flags(process_snapshot)
            no_trade_process = not process_flags.get("any_freqtrade_process")
        except Exception as exc:
            process_snapshot = {"error": str(exc)}
            process_flags = {"probe_error": True}
        mem_total, mem_avail = self._get_memory_full()
        evidence = {
            "status_ok": True,
            "check_type": params.get("check_type") or "freshness_degraded_recovery",
            "freshness_recovery": True,
            "freshness_age_hours": params.get("freshness_age_hours"),
            "freshness_status_before": params.get("freshness_status_before") or "unknown",
            "worker_version": VERSION,
            "hostname": get_hostname(),
            "system_info": get_system_info(),
            "current_mode": self.load_valve.current_mode.value,
            "current_task": task_id,
            "poll_interval_sec": self.config.get("task_poll_interval_sec", 30),
            "heartbeat_interval_sec": self.config.get("heartbeat_interval_sec", 60),
            "cpu_percent": self._get_cpu(),
            "memory_total_gb": mem_total,
            "memory_available_gb": mem_avail,
            "disk_free_gb": self._get_disk_free(),
            "network_status": self._get_network_status(),
            "evidence_dir_path": str(self.evidence_dir),
            "log_dir_path": str(self.log_dir),
            "outbox_dir_path": str(self.outbox_dir),
            "process_snapshot": process_snapshot,
            "process_flags": process_flags,
            "no_trade_process": no_trade_process,
            "no_live_process": not process_flags.get("live_process"),
            "no_dry_run_process": not process_flags.get("dry_run_process"),
            "no_trading_started": True,
            "result_status": "success",
            "lesson_learned": "Freshness DEGRADED should be closed by cheap worker evidence before it becomes an incident.",
            "self_improvement": "Use dedicated freshness probe to avoid task_min_survival/poll-window loss and preserve evidence-first flow.",
            "next_action": "Hub should mark worker evidence freshness recovered and resume normal task generation.",
            "resource_request": "",
            "can_continue_without_human": True,
            "needs_codex": False,
            "needs_master_resource": False,
        }
        return self._finalize_light_evidence(task_id, "worker_evidence_freshness_probe", evidence, "worker_evidence_freshness_probe")

    def _execute_freqtrade_create_sample_strategy(self, task_id, params):
        layout = self._freqtrade_layout(params)
        self._ensure_freqtrade_dirs(layout)
        strategy_path, existed = self._write_sample_strategy(layout)
        checks = self._base_freqtrade_checks(layout)
        status_ok = strategy_path.exists() and checks["no_exchange_key_confirmed"] and checks["no_dry_run_process"] and checks["no_live_process"] and checks["no_trade_process"]
        evidence = {"status_ok": status_ok, "strategy_path": str(strategy_path), "strategy_existed_before": existed, "strategy_class": "QuantFabricSampleStrategy", "purpose": "local backtest chain validation only; not for live trading", **checks, "no_trading_started": True}
        return self._finalize_light_evidence(task_id, "freqtrade_create_sample_strategy", evidence)


    def _probe_http_endpoint(self, url, timeout=15):
        started = now_iso()
        try:
            req = Request(url, headers={"User-Agent": "quant-fabric-worker/1.1"})
            with urlopen(req, timeout=timeout) as response:
                body = response.read(512)
                return {"ok": True, "url": url, "status_code": int(getattr(response, "status", 200)), "bytes": len(body), "started_at": started, "finished_at": now_iso()}
        except HTTPError as exc:
            return {"ok": False, "url": url, "status_code": exc.code, "error": str(exc), "started_at": started, "finished_at": now_iso()}
        except Exception as exc:
            return {"ok": False, "url": url, "status_code": None, "error": str(exc), "started_at": started, "finished_at": now_iso()}

    def _network_p0_proxy_state(self):
        names = ["HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY"]
        values = {}
        for name in names:
            value = os.environ.get(name)
            values[name] = {
                "configured": bool(value),
                "sha256": hashlib.sha256(value.encode("utf-8")).hexdigest() if value else "",
            }
        winhttp = self._run_process(["netsh", "winhttp", "show", "proxy"], timeout=20)
        stdout = str(winhttp.get("stdout") or "")
        return {
            "environment": values,
            "winhttp": {
                "returncode": winhttp.get("returncode"),
                "direct_access_detected": "Direct access" in stdout,
                "output_sha256": hashlib.sha256(stdout.encode("utf-8", errors="replace")).hexdigest(),
            },
            "redaction": "proxy values and credentials are never returned",
        }

    def _network_p0_dns(self, host):
        rows = []
        try:
            for family, _, _, _, sockaddr in socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM):
                address = sockaddr[0]
                row = {"family": "IPv6" if family == socket.AF_INET6 else "IPv4", "address": address}
                if row not in rows:
                    rows.append(row)
            return {"host": host, "status": "resolved", "addresses": rows}
        except Exception as exc:
            return {"host": host, "status": "error", "addresses": [], "error": f"{type(exc).__name__}: {str(exc)[:300]}"}

    def _network_p0_https_get(self, url, timeout=20):
        started = now_iso()
        parsed = urlparse(url)
        if parsed.scheme != "https" or not parsed.hostname:
            return {"url": url, "status": "invalid_url", "started_at": started}
        path = parsed.path or "/"
        if parsed.query:
            path += "?" + parsed.query
        port = parsed.port or 443
        connection = None
        try:
            context = ssl.create_default_context()
            connection = http.client.HTTPSConnection(parsed.hostname, port, timeout=timeout, context=context)
            connection.connect()
            peer = connection.sock.getpeername() if connection.sock else None
            cert = connection.sock.getpeercert(binary_form=True) if connection.sock else b""
            cipher = connection.sock.cipher() if connection.sock else None
            connection.request("GET", path, headers={
                "User-Agent": f"quant-fabric-worker/{VERSION}",
                "Accept": "application/json",
                "Accept-Encoding": "identity",
            })
            response = connection.getresponse()
            body = response.read(1_000_000)
            headers = {str(key): str(value) for key, value in response.getheaders()}
            return {
                "url": url,
                "status": "completed",
                "http_status": int(response.status),
                "reason": str(response.reason or ""),
                "headers": headers,
                "body_bytes": len(body),
                "body_sha256": hashlib.sha256(body).hexdigest(),
                "body_preview": body[:1024].decode("utf-8", errors="replace"),
                "target_host": parsed.hostname,
                "target_port": port,
                "peer": {"ip": peer[0] if peer else "", "port": peer[1] if peer else None},
                "tls": {
                    "sni": parsed.hostname,
                    "version": connection.sock.version() if connection.sock else "",
                    "cipher": cipher[0] if cipher else "",
                    "certificate_sha256": hashlib.sha256(cert).hexdigest() if cert else "",
                    "certificate_subject": (connection.sock.getpeercert() or {}).get("subject", ()) if connection.sock else (),
                    "certificate_issuer": (connection.sock.getpeercert() or {}).get("issuer", ()) if connection.sock else (),
                },
                "redirect_followed": False,
                "started_at": started,
                "finished_at": now_iso(),
            }
        except Exception as exc:
            return {
                "url": url,
                "status": "error",
                "http_status": None,
                "error": f"{type(exc).__name__}: {str(exc)[:500]}",
                "started_at": started,
                "finished_at": now_iso(),
            }
        finally:
            if connection is not None:
                try:
                    connection.close()
                except Exception:
                    pass

    def _network_p0_curl_probe(self, url, output_dir, timeout=30):
        curl = shutil.which("curl.exe") or shutil.which("curl")
        if not curl:
            return {"status": "unavailable", "reason": "curl_not_found"}
        output_dir.mkdir(parents=True, exist_ok=True)
        body_path = output_dir / f"curl_{hashlib.sha256(url.encode()).hexdigest()[:12]}.body"
        bounded_timeout = max(5, int(timeout))
        result = self._run_process(
            [curl, "-sS", "-L", "--max-time", str(bounded_timeout), "-D", "-", "-o", str(body_path), url],
            timeout=bounded_timeout + 10,
        )
        body_hash = ""
        body_bytes = 0
        if body_path.is_file():
            body_hash = file_hash(str(body_path))
            body_bytes = body_path.stat().st_size
            try:
                body_path.unlink()
            except Exception:
                pass
        return {
            "status": "completed",
            "returncode": result.get("returncode"),
            "stdout_headers_sha256": hashlib.sha256(str(result.get("stdout") or "").encode("utf-8", errors="replace")).hexdigest(),
            "stdout_headers_preview": str(result.get("stdout") or "")[-4000:],
            "body_sha256": body_hash,
            "body_bytes": body_bytes,
            "stderr_tail": str(result.get("stderr") or "")[-1000:],
        }

    def _execute_network_endpoint_p0_probe(self, task_id, params):
        """Read-only network and client-layer proof for public market endpoints.

        The probe records enough provenance to separate Binance responses from
        local DNS, proxy, TLS, or egress effects. It never signs requests and
        never starts Freqtrade trading, dry-run, or order-capable processes.
        """
        default_urls = [
            "https://fapi.binance.com/fapi/v1/ping",
            "https://fapi.binance.com/fapi/v1/time",
            "https://fapi.binance.com/fapi/v1/exchangeInfo",
            "https://fapi.binance.com/fapi/v1/openInterest?symbol=BNBUSDT",
            "https://futures/data/globalLongShortAccountRatio?symbol=BNBUSDT&period=1h&limit=1",
            "https://futures/data/takerlongshortRatio?symbol=BNBUSDT&period=1h&limit=1",
        ]
        urls = params.get("urls") if isinstance(params.get("urls"), list) else default_urls
        allowed_hosts = {"fapi.binance.com", "futures.binance.com", "data-api.binance.vision", "data.binance.vision"}
        safe_urls = []
        rejected_urls = []
        for value in urls:
            url = str(value)
            host = (urlparse(url).hostname or "").lower()
            if host in allowed_hosts and urlparse(url).scheme == "https":
                safe_urls.append(url)
            else:
                rejected_urls.append({"url": url, "reason": "host_not_allowlisted_or_not_https"})
        probe_dir = self.work_dir / "network_p0_probe" / task_id
        total_timeout = max(60, min(int(params.get("total_timeout_seconds", 180)), 300))
        deadline = time.monotonic() + total_timeout

        def remaining(default):
            return max(1, min(int(default), int(deadline - time.monotonic())))

        endpoint_results = []
        for url in safe_urls:
            if time.monotonic() >= deadline:
                endpoint_results.append({"url": url, "status": "skipped", "reason": "probe_budget_exhausted"})
                continue
            endpoint_results.append(
                self._network_p0_https_get(url, timeout=remaining(params.get("timeout_seconds", 20)))
            )
        curl_results = {}
        for url in safe_urls[:3]:
            if time.monotonic() >= deadline:
                curl_results[url] = {"status": "skipped", "reason": "probe_budget_exhausted"}
                continue
            curl_results[url] = self._network_p0_curl_probe(url, probe_dir, timeout=remaining(30))
        dns = self._network_p0_dns("fapi.binance.com")
        proxy = self._network_p0_proxy_state()
        egress_checks = []
        for url in ("https://api.ipify.org?format=json", "https://ifconfig.me/ip"):
            if time.monotonic() >= deadline:
                row = {"url": url, "status": "skipped", "reason": "probe_budget_exhausted"}
            else:
                row = self._network_p0_https_get(url, timeout=remaining(15))
            if row.get("body_preview"):
                row["body_preview"] = row["body_preview"][:256]
            egress_checks.append(row)
        public_ip = ""
        for row in egress_checks:
            preview = str(row.get("body_preview") or "").strip()
            try:
                candidate = json.loads(preview).get("ip", "") if preview.startswith("{") else preview
            except Exception:
                candidate = ""
            if re.fullmatch(r"[0-9a-fA-F:.]{3,45}", str(candidate)):
                public_ip = str(candidate)
                break
        geo = {}
        if public_ip and time.monotonic() < deadline:
            geo_row = self._network_p0_https_get(f"https://ipinfo.io/{public_ip}/json", timeout=remaining(15))
            try:
                payload = json.loads(str(geo_row.get("body_preview") or "{}"))
                geo = {key: payload.get(key) for key in ("ip", "hostname", "city", "region", "country", "loc", "org", "postal", "timezone") if payload.get(key) is not None}
            except Exception:
                geo = {"status": "unparsed", "body_sha256": geo_row.get("body_sha256", "")}
        ccxt_probe = {"status": "not_run"}
        if time.monotonic() >= deadline:
            ccxt_probe = {"status": "skipped", "reason": "probe_budget_exhausted"}
        else:
            try:
                import ccxt  # type: ignore
                exchange = ccxt.binanceusdm({"enableRateLimit": False, "timeout": remaining(15) * 1000, "options": {"defaultType": "future"}})
                try:
                    exchange.fetch_markets()
                    ccxt_probe = {"status": "success", "exchange": "binanceusdm", "version": getattr(ccxt, "__version__", "")}
                except Exception as exc:
                    ccxt_probe = {"status": "error", "exchange": "binanceusdm", "version": getattr(ccxt, "__version__", ""), "error_type": type(exc).__name__, "error": str(exc)[:500]}
                finally:
                    try:
                        exchange.close()
                    except Exception:
                        pass
            except Exception as exc:
                ccxt_probe = {"status": "unavailable", "error_type": type(exc).__name__, "error": str(exc)[:300]}
        status_codes = [row.get("http_status") for row in endpoint_results if row.get("status") == "completed"]
        restriction_count = sum(1 for code in status_codes if int(code or 0) == 451)
        budget_exhausted = time.monotonic() >= deadline
        evidence = {
            "schema_version": "network_endpoint_p0_probe_v1",
            "status_ok": not budget_exhausted,
            "result_status": "partial" if budget_exhausted else "success",
            "diagnostic_only": True,
            "no_api_key_used": True,
            "no_signed_request": True,
            "no_trading_started": True,
            "no_forward_dry_run_started": True,
            "no_live_small_started": True,
            "worker_version": VERSION,
            "runtime_instance_id": self._runtime_instance_id,
            "startup_owner": self._startup_owner,
            "probe_window": {"started_at": now_iso(), "finished_at": now_iso(), "same_run": True, "total_timeout_seconds": total_timeout, "budget_exhausted": budget_exhausted},
            "dns": dns,
            "proxy_state": proxy,
            "public_egress_ip": public_ip,
            "egress_ip_checks": egress_checks,
            "egress_geo_asn": geo,
            "endpoint_results": endpoint_results,
            "curl_comparison": curl_results,
            "ccxt_comparison": ccxt_probe,
            "freqtrade_comparison": {
                "status": "prior_evidence_only",
                "evidence_refs": params.get("freqtrade_evidence_refs") or [],
                "note": "Freqtrade process was not started by this read-only probe; prior task evidence must be joined by Hub.",
            },
            "http_451_count": restriction_count,
            "rejected_urls": rejected_urls,
            "diagnostic_classification": "SOURCE_OR_EDGE_RESTRICTION_OBSERVED" if restriction_count else "NO_451_OBSERVED_IN_THIS_RUN",
            "failure_reason": "probe_budget_exhausted" if budget_exhausted else "",
            "next_action": "Hub joins this P0 to local Freqtrade evidence and Hub control endpoint results; no blind retry.",
        }
        return self._finalize_light_evidence(task_id, "network_endpoint_p0_probe", evidence)

    def _vpn_status_probe(self):
        if platform.system() != "Windows":
            return {"status": "unknown", "reason": "non_windows_worker"}
        cmd = ["powershell", "-NoProfile", "-Command", "Get-NetAdapter | Where-Object {$_.Status -eq 'Up'} | Select-Object -ExpandProperty Name"]
        result = self._run_process(cmd, timeout=20)
        names = [line.strip() for line in (result.get("stdout") or "").splitlines() if line.strip()]
        joined = " ".join(names).lower()
        vpn_keywords = ["vpn", "wireguard", "tailscale", "zerotier", "clash", "tun", "tap", "openvpn", "sing", "mihomo"]
        detected = any(keyword in joined for keyword in vpn_keywords)
        return {"status": "vpn_detected" if detected else "not_detected", "adapters": names, "probe": result}

    def _binance_symbol(self, pair):
        text = str(pair or "").upper()
        if ":" in text:
            text = text.split(":", 1)[0]
        return text.replace("/", "").replace("-", "").replace("_", "")

    def _date_list_for_days(self, days):
        end = datetime.now(timezone.utc).date()
        return [(end - timedelta(days=offset)).strftime("%Y-%m-%d") for offset in range(int(days), 0, -1)]

    def _date_list_for_range(self, start_date, end_date):
        """Return an inclusive UTC date range with a bounded safety limit."""
        def parse_date(value):
            normalized = str(value or "").strip()
            for date_format in ("%Y-%m-%d", "%Y%m%d"):
                try:
                    return datetime.strptime(normalized, date_format).date()
                except ValueError:
                    continue
            raise ValueError(f"historical_date_format_invalid:{normalized}")

        start = parse_date(start_date)
        end = parse_date(end_date)
        if end < start:
            raise ValueError("historical_end_date_before_start_date")
        span = (end - start).days + 1
        if span > 800:
            raise ValueError("historical_backfill_range_exceeds_800_days")
        return [
            (start + timedelta(days=offset)).strftime("%Y-%m-%d")
            for offset in range(span)
        ]

    def _vision_data_prefix(self, market_type):
        normalized = str(market_type or "spot").lower().replace("-", "_")
        if normalized in {"futures", "future", "usdm", "um", "futures_um", "binanceusdm"}:
            return "data/futures/um/daily/klines"
        return "data/spot/daily/klines"

    def _binance_vision_endpoints(self, endpoint_preference):
        preference = str(endpoint_preference or "binance_vision").lower()
        endpoints = ["https://data-api.binance.vision", "https://data.binance.vision"]
        if "data.binance.vision" in preference and "data-api" not in preference:
            endpoints.reverse()
        return endpoints

    def _vision_zip_url(self, endpoint, symbol, timeframe, date_text, market_type="spot"):
        prefix = self._vision_data_prefix(market_type)
        filename = f"{symbol}-{timeframe}-{date_text}.zip"
        return f"{endpoint}/{prefix}/{symbol}/{timeframe}/{filename}"

    def _analyze_kline_zip(self, zip_path):
        candles = 0
        first_ts = None
        last_ts = None
        extracted_names = []
        try:
            with zipfile.ZipFile(zip_path, "r") as archive:
                for name in archive.namelist():
                    extracted_names.append(name)
                    raw = archive.read(name)
                    text = raw.decode("utf-8", errors="replace")
                    for line in io.StringIO(text):
                        parts = line.strip().split(",")
                        if not parts or not parts[0].strip().isdigit():
                            continue
                        ts_ms = int(parts[0].strip())
                        if ts_ms > 10_000_000_000_000_000:
                            ts_ms = ts_ms // 1_000_000
                        elif ts_ms > 10_000_000_000_000:
                            ts_ms = ts_ms // 1_000
                        if first_ts is None:
                            first_ts = ts_ms
                        last_ts = ts_ms
                        candles += 1
        except Exception as exc:
            return {"candles_count": candles, "parse_error": str(exc), "extracted_files": extracted_names}

        def ts_iso(ts_ms):
            if ts_ms is None:
                return ""
            try:
                return datetime.fromtimestamp(ts_ms / 1000, timezone.utc).isoformat()
            except Exception:
                return ""

        return {
            "candles_count": candles,
            "first_candle_time": ts_iso(first_ts),
            "last_candle_time": ts_iso(last_ts),
            "extracted_files": extracted_names,
        }

    def _probe_binance_vision_samples(self, endpoints, symbol, timeframe, dates, market_type="spot"):
        probes = []
        for endpoint in endpoints:
            for date_text in reversed(dates[-7:] or dates):
                url = self._vision_zip_url(endpoint, symbol, timeframe, date_text, market_type)
                probe = self._probe_http_endpoint(url, timeout=20)
                probe["date"] = date_text
                probe["endpoint"] = endpoint
                probe["sample_url"] = url
                probes.append(probe)
                if probe.get("ok") and probe.get("status_code") == 200:
                    return endpoint, probes
        return "", probes

    def _download_binance_vision_klines(
        self,
        layout,
        pair,
        timeframe,
        days,
        endpoint_preference="binance_vision",
        split_mode=True,
        incremental=True,
        market_type="spot",
        historical_start_date="",
        historical_end_date="",
    ):
        endpoints = self._binance_vision_endpoints(endpoint_preference)
        raw_root = layout["data_path"] / "binance_vision_raw"
        raw_root.mkdir(parents=True, exist_ok=True)
        records = []
        success = 0
        reused = 0
        total = 0
        symbol = self._binance_symbol(pair)
        dates = (
            self._date_list_for_range(
                historical_start_date, historical_end_date
            )
            if historical_start_date and historical_end_date
            else self._date_list_for_days(days)
        )
        selected_endpoint, sample_probes = self._probe_binance_vision_samples(endpoints, symbol, timeframe, dates, market_type)
        target_dir = raw_root / symbol / timeframe
        target_dir.mkdir(parents=True, exist_ok=True)

        for date_text in dates:
            total += 1
            filename = f"{symbol}-{timeframe}-{date_text}.zip"
            zip_path = target_dir / filename
            candidate_endpoints = [selected_endpoint] + [e for e in endpoints if e != selected_endpoint] if selected_endpoint else endpoints
            record = {
                "pair": pair,
                "symbol": symbol,
                "timeframe": timeframe,
                "date": date_text,
                "start_date": date_text,
                "end_date": date_text,
                "zip_path": str(zip_path),
                "data_path": str(target_dir),
                "ok": False,
                "reused_existing": False,
            }
            if incremental and zip_path.exists() and zip_path.stat().st_size > 0:
                analysis = self._analyze_kline_zip(zip_path)
                record.update(analysis)
                record.update({
                    "ok": analysis.get("candles_count", 0) > 0,
                    "reused_existing": True,
                    "endpoint_used": "local_existing",
                    "source_url": "local_existing",
                    "http_status": 200,
                    "file_size": zip_path.stat().st_size,
                    "file_hash": file_hash(str(zip_path)),
                })
                if record["ok"]:
                    reused += 1
                    success += 1
                    records.append(record)
                    continue
                record["reused_existing"] = False
                record["existing_invalid"] = True
                try:
                    zip_path.unlink(missing_ok=True)
                except Exception:
                    pass

            for endpoint in candidate_endpoints:
                if not endpoint:
                    continue
                url = self._vision_zip_url(endpoint, symbol, timeframe, date_text, market_type)
                record["source_url"] = url
                record["endpoint_used"] = endpoint
                try:
                    req = Request(url, headers={"User-Agent": f"quant-fabric-worker/{VERSION}"})
                    with urlopen(req, timeout=120) as response:
                        data = response.read()
                        record["http_status"] = int(getattr(response, "status", 200))
                    zip_path.write_bytes(data)
                    analysis = self._analyze_kline_zip(zip_path)
                    with zipfile.ZipFile(zip_path, "r") as archive:
                        archive.extractall(target_dir)
                    record.update(analysis)
                    record["ok"] = analysis.get("candles_count", 0) > 0
                    record["file_size"] = len(data)
                    record["file_hash"] = hashlib.sha256(data).hexdigest()
                    if record["ok"]:
                        success += 1
                        break
                except HTTPError as exc:
                    record["http_status"] = exc.code
                    record["error"] = str(exc)
                except Exception as exc:
                    record["http_status"] = record.get("http_status")
                    record["error"] = str(exc)
            records.append(record)
        data_files = [str(path) for path in sorted(raw_root.rglob("*")) if path.is_file()]
        candle_counts = [int(r.get("candles_count", 0) or 0) for r in records if r.get("ok")]
        first_times = [r.get("first_candle_time") for r in records if r.get("first_candle_time")]
        last_times = [r.get("last_candle_time") for r in records if r.get("last_candle_time")]
        endpoint_used = selected_endpoint or (records[0].get("endpoint_used") if records else "")
        return {
            "endpoint_used": endpoint_used,
            "candidate_endpoints": endpoints,
            "sample_url_probes": sample_probes,
            "source_trust": "official_public_binance_vision",
            "pair": pair,
            "timeframe": timeframe,
            "start_date": dates[0] if dates else "",
            "end_date": dates[-1] if dates else "",
            "historical_range_explicit": bool(
                historical_start_date and historical_end_date
            ),
            "split_mode": bool(split_mode),
            "incremental": bool(incremental),
            "success_count": success,
            "reused_existing_count": reused,
            "total_count": total,
            "zip_files_downloaded": success - reused,
            "candles_count": sum(candle_counts),
            "first_candle_time": min(first_times) if first_times else "",
            "last_candle_time": max(last_times) if last_times else "",
            "records": records,
            "data_files": data_files,
        }

    def _execute_freqtrade_download_sample_data(self, task_id, params):
        layout = self._freqtrade_layout(params)
        self._ensure_freqtrade_dirs(layout)
        raw_pairs = params.get("pairs") or [params.get("pair") or "BTC/USDT"]
        if isinstance(raw_pairs, str):
            raw_pairs = [raw_pairs]
        raw_timeframes = params.get("timeframes") or [params.get("timeframe") or "5m"]
        if isinstance(raw_timeframes, str):
            raw_timeframes = [raw_timeframes]
        pair = params.get("pair") or raw_pairs[0]
        timeframe = params.get("timeframe") or raw_timeframes[0]
        pairs = [pair]
        timeframes = list(dict.fromkeys(str(value) for value in raw_timeframes))
        days = int(params.get("days", 3))
        endpoint_preference = params.get("endpoint_preference") or params.get("prefer_endpoint") or "binance_vision"
        split_mode = bool(params.get("split_mode", True))
        incremental = bool(params.get("incremental", True))
        market_type = self._normalize_market_type(params, pairs)
        pairs = self._normalize_pairs_for_market(pairs, market_type)
        pair = pairs[0]
        timerange = params.get("timerange") or self._recent_timerange(days)
        config_path = self._write_public_freqtrade_config(layout, pairs, params)
        if params.get("skip_binance_main_api") or endpoint_preference == "binance_vision":
            main_probe = {"ok": False, "skipped": True, "reason": "endpoint_preference_binance_vision"}
        else:
            main_probe = self._probe_http_endpoint("https://api.binance.com/api/v3/time", timeout=15)
        vpn_status = self._vpn_status_probe()
        historical_ranges = (
            params.get("historical_ranges")
            if isinstance(params.get("historical_ranges"), dict)
            else {}
        )
        vision_downloads = {}
        for requested_timeframe in timeframes:
            range_spec = (
                historical_ranges.get(requested_timeframe)
                if isinstance(
                    historical_ranges.get(requested_timeframe), dict
                )
                else {}
            )
            historical_start_date = str(
                range_spec.get("start_date")
                or params.get("historical_start_date")
                or ""
            )
            historical_end_date = str(
                range_spec.get("end_date")
                or params.get("historical_end_date")
                or ""
            )
            vision_downloads[requested_timeframe] = (
                self._download_binance_vision_klines(
                    layout,
                    pair,
                    requested_timeframe,
                    days,
                    endpoint_preference=endpoint_preference,
                    split_mode=split_mode,
                    incremental=incremental,
                    market_type=market_type,
                    historical_start_date=historical_start_date,
                    historical_end_date=historical_end_date,
                )
            )
        vision_download = vision_downloads.get(timeframe) or next(
            iter(vision_downloads.values()), {}
        )
        data_conversions = {
            requested_timeframe: (
                self._convert_binance_vision_raw_to_freqtrade_json(
                    layout,
                    pair,
                    requested_timeframe,
                    market_type,
                )
            )
            for requested_timeframe in timeframes
        }
        network_status = {
            "binance_main_api": main_probe,
            "binance_vision_sample_probes": [
                probe
                for item in vision_downloads.values()
                for probe in item.get("sample_url_probes", [])
            ],
            "vpn_status": vpn_status,
            "hub_network_status": self._get_network_status(),
        }

        endpoint_used = vision_download.get("endpoint_used") or "binance_vision_unavailable"
        fallback_reason = ""
        external_limit = False
        if main_probe.get("status_code") == 451:
            external_limit = True
            fallback_reason = "binance_main_api_http_451_region_restricted"
        elif main_probe.get("skipped"):
            fallback_reason = main_probe.get("reason", "")
        data_files = sorted({
            path
            for item in vision_downloads.values()
            for path in item.get("data_files", [])
        })

        checks = self._base_freqtrade_checks(layout)
        endpoint_ok = bool(vision_downloads) and all(
            item.get("success_count", 0) > 0
            for item in vision_downloads.values()
        )
        all_downloaded = bool(vision_downloads) and all(
            item.get("success_count", 0) == item.get("total_count", 0)
            and item.get("total_count", 0) > 0
            for item in vision_downloads.values()
        )
        missing_dates = {
            requested_timeframe: [
                record.get("date")
                for record in item.get("records", [])
                if not record.get("ok")
            ]
            for requested_timeframe, item in vision_downloads.items()
        }
        expected_files = sum(
            int(item.get("total_count", 0) or 0)
            for item in vision_downloads.values()
        )
        available_files = sum(
            int(item.get("success_count", 0) or 0)
            for item in vision_downloads.values()
        )
        coverage_pct = round(
            available_files / expected_files * 100, 4
        ) if expected_files else 0.0
        conversion_ok = bool(data_conversions) and all(
            item.get("ok") for item in data_conversions.values()
        )
        status_ok = (
            endpoint_ok
            and conversion_ok
            and bool(data_files)
            and checks["no_exchange_key_confirmed"]
            and checks["no_dry_run_process"]
            and checks["no_live_process"]
            and checks["no_trade_process"]
        )
        if status_ok and all_downloaded:
            result_status = "success"
            failure_reason = ""
            next_action = "hub_absorb_coverage_then_rerun_fixed_parent_once"
        elif endpoint_ok and all_downloaded and not conversion_ok:
            result_status = "partial"
            failure_reason = "freqtrade_json_conversion_failed"
            next_action = "repair_conversion_before_any_backtest_rerun"
        elif endpoint_ok:
            result_status = "partial"
            failure_reason = "official_binance_vision_partial_download"
            next_action = "retry_missing_dates_incrementally"
        else:
            result_status = "partial"
            failure_reason = "official_public_binance_vision_unreachable_or_no_valid_zip"
            next_action = "request_network_exit_or_retry_later; do_not_use_untrusted_data"
        evidence = {
            "status_ok": status_ok,
            "result_status": result_status,
            "failure_reason": failure_reason,
            "next_action": next_action,
            "pair": pair,
            "pairs": pairs,
            "timeframe": timeframe,
            "timeframes": timeframes,
            "days": days,
            "endpoint_preference": endpoint_preference,
            "split_mode": split_mode,
            "incremental": incremental,
            "market_type": market_type,
            "timeframe": timeframe,
            "timerange": timerange,
            "config_path": str(config_path),
            "endpoint_used": endpoint_used,
            "fallback_reason": fallback_reason,
            "external_limit": external_limit,
            "network_status": network_status,
            "vpn_status": vpn_status,
            "binance_vision_download": vision_download,
            "binance_vision_downloads": vision_downloads,
            "freqtrade_data_conversions": data_conversions,
            "backfill_mode": params.get("backfill_mode") or "",
            "historical_ranges": historical_ranges,
            "expected_files": expected_files,
            "available_files": available_files,
            "missing_dates": missing_dates,
            "coverage_pct": coverage_pct,
            "backfill_complete": all_downloaded and conversion_ok,
            "coverage_fingerprint": hashlib.sha256(
                json.dumps(
                    {
                        "pair": pair,
                        "historical_ranges": historical_ranges,
                        "downloads": {
                            key: {
                                "first": value.get("first_candle_time"),
                                "last": value.get("last_candle_time"),
                                "success": value.get("success_count"),
                                "total": value.get("total_count"),
                            }
                            for key, value in vision_downloads.items()
                        },
                        "conversions": {
                            key: {
                                "first": value.get("first_candle_ms"),
                                "last": value.get("last_candle_ms"),
                                "candles": value.get("converted_candles"),
                                "target": value.get("target_path"),
                            }
                            for key, value in data_conversions.items()
                        },
                    },
                    sort_keys=True,
                ).encode("utf-8")
            ).hexdigest(),
            "source_trust": "official_public_binance_vision",
            "untrusted_data_used": False,
            "data_file_count": len(data_files),
            "data_files_sample": data_files[:100],
            "workload_class": "light_medium",
            "resource_request": "" if endpoint_ok else "Need stable network/VPN/cloud egress that can reach official Binance Vision ZIP URLs.",
            **checks,
            "no_trading_started": True,
        }
        return self._finalize_light_evidence(task_id, "freqtrade_download_sample_data", evidence)

    def _execute_freqtrade_futures_data_continuity(self, task_id, params):
        """Repair and prove exact-window OHLCV, mark and funding history."""
        task_type = "freqtrade_futures_data_continuity"
        artifact_prepare = self._prepare_research_input_artifact(task_id, params)
        if artifact_prepare.get("requested") and not artifact_prepare.get("ok"):
            evidence = {
                "status_ok": False,
                "result_status": "failed",
                "failure_reason": "research_input_artifact_invalid",
                "next_action": "hub_reject_or_republish_research_input_artifact",
                "research_input_artifact": artifact_prepare,
                "no_external_fetch": True,
                "no_trading_started": True,
            }
            return self._finalize_light_evidence(
                task_id, task_type, evidence, task_type
            )
        if artifact_prepare.get("requested"):
            # An artifact task is isolated to its materialized data root.  It
            # must never silently fall back to the worker's external fetch.
            params = dict(params)
            params["_prepared_research_input_artifact"] = artifact_prepare
            params["data_path"] = artifact_prepare["data_root"]
            params["auto_download_missing_data"] = False
        layout = self._freqtrade_layout(params)
        self._ensure_freqtrade_dirs(layout)
        raw_pairs = params.get("pairs") or [params.get("pair") or "BNB/USDT:USDT"]
        if isinstance(raw_pairs, str):
            raw_pairs = [raw_pairs]
        market_type = self._normalize_market_type(params, raw_pairs)
        pairs = self._normalize_pairs_for_market(raw_pairs, market_type)
        pair = pairs[0]
        timeframe = str(params.get("timeframe") or "1h")
        timerange = str(params.get("timerange") or "")
        bounds = self._timerange_bounds_ms(timerange)
        startup_by_tf = params.get("startup_candle_count_by_timeframe")
        startup_by_tf = startup_by_tf if isinstance(startup_by_tf, dict) else {}
        startup_candles = int(
            startup_by_tf.get(timeframe)
            or params.get("startup_candle_count")
            or 0
        )
        step_ms = self._timeframe_milliseconds(timeframe)
        identity_errors = []
        if market_type != "futures":
            identity_errors.append("market_type_must_be_futures")
        if timeframe != "1h" or step_ms != 3600 * 1000:
            identity_errors.append("timeframe_must_be_1h")
        if pair not in {
            "BNB/USDT:USDT", "BTC/USDT:USDT", "ETH/USDT:USDT"
        }:
            identity_errors.append("pair_outside_v7_futures_universe")
        if not bounds:
            identity_errors.append("fixed_timerange_required")
        for key in (
            "research_only", "live_forbidden", "deploy_forbidden",
            "dry_run_forbidden",
        ):
            if params.get(key) is not True:
                identity_errors.append(f"{key}_must_be_true")
        if identity_errors:
            evidence = {
                "status_ok": False,
                "result_status": "failed",
                "failure_reason": "continuity_task_identity_invalid",
                "next_action": "hub_reject_invalid_continuity_task",
                "identity_errors": identity_errors,
                "params_redacted": {
                    "pair": pair,
                    "timeframe": timeframe,
                    "timerange": timerange,
                },
                "no_trading_started": True,
            }
            return self._finalize_light_evidence(
                task_id, task_type, evidence, task_type
            )

        start_ms, end_ms = bounds
        required_start_ms = start_ms - startup_candles * step_ms
        self._write_public_freqtrade_config(layout, [pair], params)

        if artifact_prepare.get("requested"):
            ohlcv_component = artifact_prepare["components"].get("ohlcv") or {}
            ohlcv_target = Path(str(ohlcv_component.get("path") or ""))
            ohlcv_rows = []
            try:
                loaded = json.loads(ohlcv_target.read_text(encoding="utf-8"))
                ohlcv_rows = loaded if isinstance(loaded, list) else []
            except Exception:
                ohlcv_rows = []
            ohlcv_conversion = {
                "ok": ohlcv_target.is_file(),
                "target_path": str(ohlcv_target),
                "converted_candles": len(ohlcv_rows),
                "first_candle_ms": ohlcv_rows[0][0] if ohlcv_rows else None,
                "last_candle_ms": ohlcv_rows[-1][0] if ohlcv_rows else None,
                "source_trust": "hub_prepared_offline_research_artifact",
                "artifact_id": artifact_prepare.get("artifact_id"),
                "artifact_version": artifact_prepare.get("artifact_version"),
            }
            ohlcv_sources = {
                "component": "ohlcv",
                "source_mode": "hub_prepared_offline",
                "artifact_id": artifact_prepare.get("artifact_id"),
                "artifact_version": artifact_prepare.get("artifact_version"),
                "artifact_bundle_sha256": artifact_prepare.get("bundle_sha256"),
                "artifact_manifest_sha256": artifact_prepare.get("manifest_sha256"),
                "manifest_complete": True,
                "records": [],
            }
        else:
            ohlcv_sources = self._download_futures_component_archives(
                layout, pair, timeframe, "klines", required_start_ms, end_ms
            )
            ohlcv_conversion = self._convert_binance_vision_raw_to_freqtrade_json(
                layout, pair, timeframe, market_type
            )
            ohlcv_target = Path(str(ohlcv_conversion.get("target_path") or ""))
            ohlcv_rows = []
        try:
            if not ohlcv_rows:
                ohlcv_rows = json.loads(ohlcv_target.read_text(encoding="utf-8"))
        except Exception:
            ohlcv_rows = []
        ohlcv_check = self._regular_series_continuity(
            ohlcv_rows if isinstance(ohlcv_rows, list) else [],
            required_start_ms,
            end_ms,
            step_ms,
        )
        ohlcv_check["archive_manifest_complete"] = bool(
            ohlcv_sources.get("manifest_complete")
        )
        ohlcv_check["target_path"] = str(ohlcv_target)
        ohlcv_check["target_sha256"] = (
            hashlib.sha256(ohlcv_target.read_bytes()).hexdigest()
            if ohlcv_target.is_file() else ""
        )
        ohlcv_check["passed"] = bool(
            ohlcv_check.get("passed")
            and ohlcv_sources.get("manifest_complete")
        )

        if artifact_prepare.get("requested"):
            mark_component = artifact_prepare["components"].get("mark") or {}
            mark_target = Path(str(mark_component.get("path") or ""))
            try:
                loaded = json.loads(mark_target.read_text(encoding="utf-8"))
                mark_rows = loaded if isinstance(loaded, list) else []
            except Exception:
                mark_rows = []
            mark_sources = {
                "component": "mark",
                "source_mode": "hub_prepared_offline",
                "artifact_id": artifact_prepare.get("artifact_id"),
                "artifact_version": artifact_prepare.get("artifact_version"),
                "artifact_bundle_sha256": artifact_prepare.get("bundle_sha256"),
                "artifact_manifest_sha256": artifact_prepare.get("manifest_sha256"),
                "manifest_complete": True,
                "records": [],
            }
            mark_parsed = {"duplicate_input_rows": 0, "invalid_input_rows": 0}
            missing_mark_timestamps = []
            mark_gap_fallback = {"requested_count": 0, "recovered_count": 0, "source_complete": True}
        else:
            mark_sources = self._download_futures_component_archives(
                layout, pair, timeframe, "markPriceKlines", required_start_ms, end_ms
            )
            mark_parsed = self._parse_kline_archive_rows(mark_sources.get("records") or [])
            missing_mark_timestamps = self._missing_regular_timestamps(
                mark_parsed.get("rows") or [], required_start_ms, end_ms, step_ms
            )
            mark_gap_fallback = self._download_mark_price_gap_rows(
                pair, timeframe, missing_mark_timestamps, step_ms
            )
            mark_target = self._freqtrade_aux_json_path(layout, pair, timeframe, "mark")
            mark_rows = self._merge_write_freqtrade_rows(
                mark_target,
                (mark_parsed.get("rows") or []) + (mark_gap_fallback.get("rows") or []),
            )
        mark_check = self._regular_series_continuity(
            mark_rows, required_start_ms, end_ms, step_ms
        )
        mark_check.update({
            "archive_manifest_complete": bool(mark_sources.get("manifest_complete")),
            "duplicate_input_rows": mark_parsed.get("duplicate_input_rows", 0),
            "invalid_input_rows": mark_parsed.get("invalid_input_rows", 0),
            "missing_before_api_gap_repair": len(missing_mark_timestamps),
            "api_gap_repair": {
                key: value for key, value in mark_gap_fallback.items() if key != "rows"
            },
            "target_path": str(mark_target),
            "target_sha256": hashlib.sha256(mark_target.read_bytes()).hexdigest(),
        })
        mark_check["passed"] = bool(
            mark_check.get("passed")
            and (
                not missing_mark_timestamps
                or mark_gap_fallback.get("source_complete")
            )
        )
        mark_sources["gap_fallback"] = {
            key: value for key, value in mark_gap_fallback.items() if key != "rows"
        }

        if artifact_prepare.get("requested"):
            funding_component = artifact_prepare["components"].get("funding") or {}
            funding_target = Path(str(funding_component.get("path") or ""))
            try:
                loaded = json.loads(funding_target.read_text(encoding="utf-8"))
                funding_rows = loaded if isinstance(loaded, list) else []
            except Exception:
                funding_rows = []
            funding = {
                "rows": funding_rows,
                "sources": [],
                "source_complete": True,
                "invalid_input_rows": 0,
                "target_path": str(funding_target),
                "target_sha256": file_hash(str(funding_target)) if funding_target.is_file() else "",
                "source_mode": "hub_prepared_offline",
                "artifact_id": artifact_prepare.get("artifact_id"),
                "artifact_version": artifact_prepare.get("artifact_version"),
                "artifact_bundle_sha256": artifact_prepare.get("bundle_sha256"),
                "artifact_manifest_sha256": artifact_prepare.get("manifest_sha256"),
            }
        else:
            funding = self._download_funding_history(
                layout, pair, timeframe, required_start_ms, end_ms
            )
        funding_check = self._funding_series_continuity(
            funding.get("rows") or [], required_start_ms, end_ms
        )
        funding_check.update({
            "source_complete": bool(funding.get("source_complete")),
            "invalid_input_rows": funding.get("invalid_input_rows", 0),
            "target_path": funding.get("target_path"),
            "target_sha256": funding.get("target_sha256"),
        })
        funding_check["passed"] = bool(
            funding_check.get("passed") and funding.get("source_complete")
        )

        checks = self._base_freqtrade_checks(layout)
        component_checks = {
            "ohlcv": ohlcv_check,
            "mark": mark_check,
            "funding": funding_check,
        }
        proof_passed = all(
            item.get("passed") for item in component_checks.values()
        )
        safety_passed = bool(
            checks.get("no_exchange_key_confirmed")
            and checks.get("no_dry_run_process")
            and checks.get("no_live_process")
            and checks.get("no_trade_process")
        )
        identity = {
            "candidate_id": params.get("candidate_id"),
            "candidate_stage": params.get("candidate_stage"),
            "strategy_artifact_sha256": params.get("strategy_artifact_sha256"),
            "strategy_contract_sha256": params.get("strategy_contract_sha256"),
            "pair": pair,
            "timeframe": timeframe,
            "timerange": timerange,
            "startup_candle_count": startup_candles,
        }
        fingerprint_input = {
            "semantics_version": "futures_exact_window_continuity_v1",
            "identity": identity,
            "required_start_ms": required_start_ms,
            "required_end_exclusive_ms": end_ms,
            "component_hashes": {
                name: item.get("target_sha256")
                for name, item in component_checks.items()
            },
            "component_rows": {
                name: item.get("actual_rows")
                for name, item in component_checks.items()
            },
        }
        continuity_fingerprint = hashlib.sha256(
            json.dumps(
                fingerprint_input, sort_keys=True, separators=(",", ":")
            ).encode("utf-8")
        ).hexdigest()
        continuity_proof = {
            **fingerprint_input,
            "passed": bool(proof_passed and safety_passed),
            "components": component_checks,
            "continuity_fingerprint": continuity_fingerprint,
            "source_policy": {
                "ohlcv": "Binance public-data archive plus published SHA256",
                "mark": "Binance public-data markPriceKlines plus published SHA256; official USD-M markPriceKlines API repairs bounded archive gaps",
                "funding": "Binance public-data fundingRate plus official fapi fallback for unpublished partial month",
                "untrusted_data_used": False,
            },
        }
        status_ok = bool(continuity_proof["passed"])
        failed_components = [
            name for name, item in component_checks.items()
            if not item.get("passed")
        ]
        evidence = {
            "status_ok": status_ok,
            "result_status": "success" if status_ok else "partial",
            "failure_reason": "" if status_ok else (
                "futures_data_continuity_incomplete:"
                + ",".join(failed_components or ["safety_gate"])
            ),
            "next_action": (
                "hub_absorb_proof_then_rerun_same_hash_pinned_discovery_once"
                if status_ok else
                "retry_only_failed_continuity_components"
            ),
            "task_family": params.get("task_family"),
            "research_axis": params.get("research_axis"),
            "candidate_id": params.get("candidate_id"),
            "candidate_stage": params.get("candidate_stage"),
            "strategy_artifact_sha256": params.get("strategy_artifact_sha256"),
            "strategy_contract_sha256": params.get("strategy_contract_sha256"),
            "pair": pair,
            "timeframe": timeframe,
            "timerange": timerange,
            "startup_candle_count": startup_candles,
            "continuity_proof": continuity_proof,
            "ohlcv_sources": ohlcv_sources,
            "mark_sources": mark_sources,
            "funding_sources": funding.get("sources") or [],
            "official_source_semantics": {
                "repository": "https://github.com/binance/binance-public-data",
                "repository_commit": params.get("official_source_commit") or "",
                "freqtrade_data_types": ["ohlcv", "mark", "funding_rate"],
            },
            "research_input_artifact": artifact_prepare,
            "external_fetch_allowed": not bool(artifact_prepare.get("requested")),
            "no_stale_or_future_fill": True,
            "workload_class": "medium_data_repair",
            "no_trading_started": True,
            **checks,
        }
        return self._finalize_light_evidence(
            task_id, task_type, evidence, task_type
        )

    def _safe_identifier(self, value, default="QuantFabricStrategy"):
        text = re.sub(r"[^A-Za-z0-9_]+", "_", str(value or default)).strip("_")
        if not text:
            text = default
        if text[0].isdigit():
            text = "QF_" + text
        return text[:80]

    def _strategy_file_contains_class(self, path, class_name):
        try:
            text = Path(path).read_text(encoding="utf-8", errors="replace")
        except Exception:
            return False
        return re.search(rf"(?m)^\s*class\s+{re.escape(class_name)}\b", text) is not None

    def _parse_percent_decimal(self, value, default=0.0):
        if value is None or value == "":
            return default
        if isinstance(value, dict):
            return value
        if isinstance(value, (int, float)):
            return float(value)
        text = str(value).strip()
        try:
            if text.endswith("%"):
                return float(text[:-1].strip()) / 100.0
            return float(text)
        except Exception:
            return default

    def _roi_dict_from_params(self, params):
        value = params.get("minimal_roi", params.get("roi"))
        if isinstance(value, dict):
            return value
        return {"0": self._parse_percent_decimal(value, 0.01)}

    def _sync_packaged_strategies(self, layout):
        src_dir = Path(__file__).resolve().parent / "strategies_to_deploy"
        copied = []
        if not src_dir.exists():
            return copied
        layout["strategies_path"].mkdir(parents=True, exist_ok=True)
        for src in sorted(src_dir.glob("*.py")):
            target = layout["strategies_path"] / src.name
            try:
                src_bytes = src.read_bytes()
                if target.exists() and target.read_bytes() == src_bytes:
                    continue
                shutil.copy2(src, target)
                copied.append({"source": str(src), "target": str(target), "sha256": hashlib.sha256(src_bytes).hexdigest()})
            except Exception as exc:
                copied.append({"source": str(src), "target": str(target), "error": str(exc)})
        return copied

    def _resolve_strategy_file_hint(self, layout, file_hint):
        if not file_hint:
            return None
        raw = Path(str(file_hint))
        candidates = []
        if raw.is_absolute():
            candidates.append(raw)
        else:
            candidates.extend([
                layout["strategies_path"] / raw,
                Path(__file__).resolve().parent / "strategies_to_deploy" / raw,
                Path.cwd() / raw,
            ])
        for candidate in candidates:
            if candidate.exists():
                if candidate.parent != layout["strategies_path"]:
                    target = layout["strategies_path"] / candidate.name
                    shutil.copy2(candidate, target)
                    return target
                return candidate
        return candidates[0] if candidates else None

    def _safe_strategy_filename(self, value, strategy_class):
        raw = str(value or f"{strategy_class}.py").replace("\\", "/")
        name = Path(raw).name or f"{strategy_class}.py"
        if not name.lower().endswith(".py"):
            name = f"{name}.py"
        name = re.sub(r"[^A-Za-z0-9_.-]+", "_", name).strip("._")
        if not name:
            name = f"{strategy_class}.py"
        if name[0].isdigit():
            name = f"QF_{name}"
        return name[:120]

    def _deploy_strategy_payload_file(self, layout, params, strategy_class):
        """Deploy a custom strategy payload into user_data/strategies.

        This is intentionally narrow: it writes only Python strategy files into
        the configured Freqtrade strategies directory, verifies optional SHA256,
        and lets the later list-strategies/backtest precheck prove class support.
        """
        content = params.get("strategy_file_content")
        content_b64 = params.get("strategy_file_base64") or params.get("strategy_file_content_base64")
        url = params.get("strategy_file_url") or params.get("strategy_url")
        if not any([content, content_b64, url]):
            return None

        source_type = ""
        raw_bytes = b""
        if content_b64:
            source_type = "base64"
            raw_bytes = base64.b64decode(str(content_b64).encode("utf-8"), validate=True)
        elif content is not None:
            source_type = "inline_content"
            raw_bytes = str(content).encode("utf-8")
        else:
            source_type = "url"
            req = Request(str(url), headers={"User-Agent": f"quant-fabric-worker/{VERSION}"})
            with urlopen(req, timeout=int(params.get("strategy_file_url_timeout", 60))) as response:
                raw_bytes = response.read()

        if not raw_bytes:
            raise RuntimeError("empty_strategy_payload")
        filename = self._safe_strategy_filename(
            params.get("strategy_file_name") or params.get("strategy_file") or params.get("strategy_path"),
            strategy_class,
        )
        target = layout["strategies_path"] / filename
        target.parent.mkdir(parents=True, exist_ok=True)
        existed_before = target.exists()
        if not raw_bytes.endswith(b"\n"):
            raw_bytes += b"\n"
        target.write_bytes(raw_bytes)
        sha256 = hashlib.sha256(raw_bytes).hexdigest()
        expected = str(params.get("strategy_file_sha256") or params.get("sha256") or "").strip().lower()
        return {
            "custom_strategy_deployed": True,
            "source_type": source_type,
            "source_url": str(url or ""),
            "target_path": str(target),
            "file_name": filename,
            "size_bytes": len(raw_bytes),
            "sha256": sha256,
            "expected_sha256": expected,
            "sha256_ok": (not expected) or sha256.lower() == expected,
            "existed_before": existed_before,
        }

    def _write_strategy_variant_wrapper(self, layout, class_name, params):
        base_path, _ = self._write_sample_strategy(layout)
        target = layout["strategies_path"] / f"{class_name}.py"
        roi = self._roi_dict_from_params(params)
        stoploss = self._parse_percent_decimal(params.get("stoploss"), -0.05)
        timeframe = params.get("timeframe") or "5m"
        code = f'''# Auto-generated QuantFabric strategy variant.
# Purpose: make payload strategy_class/file explicit for Freqtrade backtesting.
# Generated by local_worker_client V{VERSION}; not a live-trading authorization.

from QuantFabricSampleStrategy import QuantFabricSampleStrategy


class {class_name}(QuantFabricSampleStrategy):
    INTERFACE_VERSION = 3
    timeframe = "{timeframe}"
    minimal_roi = {json.dumps(roi, ensure_ascii=False)}
    stoploss = {float(stoploss)}
'''
        existed_before = target.exists()
        target.write_text(code, encoding="utf-8")
        return target, existed_before, {
            "autocreated": True,
            "base_strategy_path": str(base_path),
            "roi": roi,
            "stoploss": float(stoploss),
            "timeframe": timeframe,
        }

    def _resolve_backtest_strategy(self, layout, params, strategy_name=None, strategy_path=None):
        copied = self._sync_packaged_strategies(layout)
        strategy_class = self._safe_identifier(
            params.get("strategy_class") or params.get("class_name") or strategy_name or params.get("strategy") or "QuantFabricSampleStrategy",
            "QuantFabricSampleStrategy",
        )
        strategy_file_hint = params.get("strategy_file") or params.get("strategy_path")
        existed_before = False
        autocreated = False
        variant_details = {}
        custom_deploy = self._deploy_strategy_payload_file(layout, params, strategy_class)
        if custom_deploy:
            resolved_path = Path(custom_deploy["target_path"])
            existed_before = bool(custom_deploy.get("existed_before"))
        elif strategy_path:
            resolved_path = Path(strategy_path)
            existed_before = resolved_path.exists()
        elif strategy_file_hint:
            resolved_path = self._resolve_strategy_file_hint(layout, strategy_file_hint)
            existed_before = bool(resolved_path and Path(resolved_path).exists())
        elif strategy_class == "QuantFabricSampleStrategy":
            resolved_path, existed_before = self._write_sample_strategy(layout)
        else:
            resolved_path = layout["strategies_path"] / f"{strategy_class}.py"
            existed_before = resolved_path.exists()

        class_found = bool(resolved_path and Path(resolved_path).exists() and self._strategy_file_contains_class(resolved_path, strategy_class))
        can_autowrap = (
            not class_found
            and not strategy_path
            and not strategy_file_hint
            and not custom_deploy
            and (strategy_class.startswith("QuantFabricSampleStrategy_") or params.get("roi") is not None or params.get("stoploss") is not None or params.get("minimal_roi") is not None)
        )
        if can_autowrap:
            resolved_path, existed_before, variant_details = self._write_strategy_variant_wrapper(layout, strategy_class, params)
            autocreated = True
            class_found = self._strategy_file_contains_class(resolved_path, strategy_class)

        freqai_precheck_profile = self._freqai_backtest_profile(layout, params, strategy_class, resolved_path)
        list_cmd = self._list_strategies_command(
            layout,
            "--userdir", str(layout["user_data_path"]),
            "--strategy-path", str(layout["strategies_path"]),
        )
        list_result = self._run_process(list_cmd, cwd=layout["repo_dir"], timeout=120)
        normal_detected = self._strategy_is_listed(list_result, strategy_class)

        alternate_list_result = {}
        alternate_cmd = []
        alternate_detected = False
        alternate_precheck_passed = False
        if freqai_precheck_profile.get("enabled"):
            freqai_config = freqai_precheck_profile.get("config_path")
            if freqai_config:
                alternate_cmd = self._list_strategies_command(
                    layout,
                    "--config", str(freqai_config),
                    "--userdir", str(layout["user_data_path"]),
                    "--strategy-path", str(layout["strategies_path"]),
                )
                alternate_list_result = self._run_process(alternate_cmd, cwd=layout["repo_dir"], timeout=180)
                alternate_detected = self._strategy_is_listed(alternate_list_result, strategy_class)
                alternate_precheck_passed = bool(
                    alternate_list_result.get("returncode") == 0
                    and (alternate_detected or class_found)
                )

        effective_detected = bool(normal_detected or alternate_precheck_passed or alternate_detected)
        effective_class_found = bool(class_found or (freqai_precheck_profile.get("enabled") and alternate_detected))
        effective_list_returncode = (
            alternate_list_result.get("returncode")
            if alternate_precheck_passed
            else list_result.get("returncode")
        )
        return strategy_class, resolved_path, {
            "strategy_class": strategy_class,
            "strategy_file_hint": str(strategy_file_hint or ""),
            "strategy_path": str(resolved_path) if resolved_path else "",
            "strategy_file_exists": bool(resolved_path and Path(resolved_path).exists()),
            "strategy_existed_before": existed_before,
            "class_found_in_file": effective_class_found,
            "class_found_in_file_text_scan": class_found,
            "autocreated_variant": autocreated,
            "variant_details": variant_details,
            "custom_strategy_deploy": custom_deploy or {},
            "packaged_strategies_copied": copied,
            "list_strategies_returncode": effective_list_returncode,
            "normal_list_strategies_returncode": list_result.get("returncode"),
            "normal_list_strategies_detected_class": normal_detected,
            "list_strategies_detected_class": effective_detected,
            "list_strategies_output_mode": "one_column_exact_class_names",
            "list_strategies_stdout_tail": (list_result.get("stdout") or "")[-1200:],
            "list_strategies_stderr_tail": (list_result.get("stderr") or "")[-1200:],
            "freqai_strategy": bool(freqai_precheck_profile.get("enabled")),
            "freqai_aware_precheck": bool(freqai_precheck_profile.get("enabled")),
            "freqai_config_used": str(freqai_precheck_profile.get("config_path") or ""),
            "freqai_config_exists": bool(freqai_precheck_profile.get("config_exists")),
            "freqai_config_selected_reason": freqai_precheck_profile.get("config_selected_reason", ""),
            "freqai_config_candidates": freqai_precheck_profile.get("config_candidates", []),
            "freqai_model": freqai_precheck_profile.get("freqai_model", ""),
            "freqai_precheck_command": alternate_cmd,
            "alternate_precheck_passed": bool(alternate_precheck_passed),
            "alternate_list_strategies_returncode": alternate_list_result.get("returncode"),
            "alternate_list_strategies_detected_class": bool(alternate_detected),
            "alternate_list_strategies_stdout_tail": (alternate_list_result.get("stdout") or "")[-1200:],
            "alternate_list_strategies_stderr_tail": (alternate_list_result.get("stderr") or "")[-1200:],
            "stdout_tail": (alternate_list_result.get("stdout") or list_result.get("stdout") or "")[-1200:],
            "stderr_tail": (alternate_list_result.get("stderr") or list_result.get("stderr") or "")[-1200:],
        }

    def _write_parameter_strategy(self, layout, class_name, parameter_set):
        roi = parameter_set.get("roi") or parameter_set.get("minimal_roi") or {"0": 0.01}
        stoploss = float(parameter_set.get("stoploss", -0.05))
        sell_rsi = float(parameter_set.get("sell_rsi", parameter_set.get("exit_threshold", 65)))
        buy_rsi = float(parameter_set.get("buy_rsi", 35))
        timeframe = parameter_set.get("timeframe", "5m")
        entry_signal_mode = str(
            parameter_set.get("entry_signal_mode") or "ema_and_rsi"
        ).lower()
        supported_entry_modes = {
            "ema_and_rsi",
            "rsi_only",
            "ema_only",
            "ema_rsi_adx",
            "ema_rsi_adx_1h",
            "ema_rsi_adx_1h_4h",
            "ema_rsi_adx_4h",
            "ema_cross_rsi_adx_1h",
            "close_reclaim_rsi_adx_1h",
            "ema_cross_rsi_adx_1h_rising",
            "breakout_rsi_adx_1h",
            "breakout_rsi_adx_4h",
            "mean_reversion_bb",
        }
        if entry_signal_mode not in supported_entry_modes:
            raise ValueError(f"unsupported_entry_signal_mode:{entry_signal_mode}")
        adx_threshold = parameter_set.get("adx_threshold")
        if (
            entry_signal_mode.startswith("ema_rsi_adx")
            or "breakout_rsi_adx" in entry_signal_mode
            or entry_signal_mode == "mean_reversion_bb"
        ):
            adx_threshold = float(adx_threshold if adx_threshold is not None else 20)
        informative_timeframes = [
            str(value)
            for value in parameter_set.get("informative_timeframes") or []
            if str(value) in {"1h", "4h"}
        ]
        if entry_signal_mode in {
            "ema_rsi_adx_1h",
            "ema_cross_rsi_adx_1h",
            "close_reclaim_rsi_adx_1h",
            "ema_cross_rsi_adx_1h_rising",
            "breakout_rsi_adx_1h",
        } and "1h" not in informative_timeframes:
            informative_timeframes.append("1h")
        if entry_signal_mode in {
            "ema_rsi_adx_4h",
            "breakout_rsi_adx_4h",
        } and "4h" not in informative_timeframes:
            informative_timeframes.append("4h")
        if entry_signal_mode == "ema_rsi_adx_1h_4h":
            for value in ("1h", "4h"):
                if value not in informative_timeframes:
                    informative_timeframes.append(value)
        base_entry_expression = (
            f'((dataframe["ema_fast"] > dataframe["ema_slow"]) & '
            f'(dataframe["rsi"] > {buy_rsi}))'
        )
        entry_expressions = {
            "ema_and_rsi": base_entry_expression,
            "rsi_only": f'(dataframe["rsi"] > {buy_rsi})',
            "ema_only": '(dataframe["ema_fast"] > dataframe["ema_slow"])',
            "ema_rsi_adx": (
                f'({base_entry_expression} & '
                f'(dataframe["adx"] > {adx_threshold}) & '
                '(dataframe["plus_di"] > dataframe["minus_di"]))'
            ),
            "ema_rsi_adx_1h": (
                f'({base_entry_expression} & '
                f'(dataframe["adx"] > {adx_threshold}) & '
                '(dataframe["plus_di"] > dataframe["minus_di"]) & '
                '(dataframe["ema_fast_1h"] > dataframe["ema_slow_1h"]) & '
                f'(dataframe["adx_1h"] > {adx_threshold}) & '
                '(dataframe["plus_di_1h"] > dataframe["minus_di_1h"]))'
            ),
            "ema_rsi_adx_1h_4h": (
                f'({base_entry_expression} & '
                f'(dataframe["adx"] > {adx_threshold}) & '
                '(dataframe["plus_di"] > dataframe["minus_di"]) & '
                '(dataframe["ema_fast_1h"] > dataframe["ema_slow_1h"]) & '
                f'(dataframe["adx_1h"] > {adx_threshold}) & '
                '(dataframe["plus_di_1h"] > dataframe["minus_di_1h"]) & '
                '(dataframe["ema_fast_4h"] > dataframe["ema_slow_4h"]) & '
                f'(dataframe["adx_4h"] > {adx_threshold}) & '
                '(dataframe["plus_di_4h"] > dataframe["minus_di_4h"]))'
            ),
            "ema_rsi_adx_4h": (
                f'({base_entry_expression} & '
                f'(dataframe["adx"] > {adx_threshold}) & '
                '(dataframe["plus_di"] > dataframe["minus_di"]) & '
                '(dataframe["ema_fast_4h"] > dataframe["ema_slow_4h"]) & '
                f'(dataframe["adx_4h"] > {adx_threshold}) & '
                '(dataframe["plus_di_4h"] > dataframe["minus_di_4h"]))'
            ),
            "ema_cross_rsi_adx_1h": (
                f'((dataframe["ema_fast"] > dataframe["ema_slow"]) & '
                '(dataframe["ema_fast"].shift(1) <= dataframe["ema_slow"].shift(1)) & '
                f'(dataframe["rsi"] > {buy_rsi}) & '
                f'(dataframe["adx"] > {adx_threshold}) & '
                '(dataframe["plus_di"] > dataframe["minus_di"]) & '
                '(dataframe["ema_fast_1h"] > dataframe["ema_slow_1h"]) & '
                f'(dataframe["adx_1h"] > {adx_threshold}) & '
                '(dataframe["plus_di_1h"] > dataframe["minus_di_1h"]))'
            ),
            "close_reclaim_rsi_adx_1h": (
                f'((dataframe["close"] > dataframe["ema_fast"]) & '
                '(dataframe["close"].shift(1) <= dataframe["ema_fast"].shift(1)) & '
                '(dataframe["ema_fast"] > dataframe["ema_slow"]) & '
                f'(dataframe["rsi"] > {buy_rsi}) & '
                f'(dataframe["adx"] > {adx_threshold}) & '
                '(dataframe["plus_di"] > dataframe["minus_di"]) & '
                '(dataframe["ema_fast_1h"] > dataframe["ema_slow_1h"]) & '
                f'(dataframe["adx_1h"] > {adx_threshold}) & '
                '(dataframe["plus_di_1h"] > dataframe["minus_di_1h"]))'
            ),
            "ema_cross_rsi_adx_1h_rising": (
                f'((dataframe["ema_fast"] > dataframe["ema_slow"]) & '
                '(dataframe["ema_fast"].shift(1) <= dataframe["ema_slow"].shift(1)) & '
                f'(dataframe["rsi"] > {buy_rsi}) & '
                f'(dataframe["adx"] > {adx_threshold}) & '
                '(dataframe["adx"] > dataframe["adx"].shift(1)) & '
                '(dataframe["plus_di"] > dataframe["minus_di"]) & '
                '(dataframe["ema_fast_1h"] > dataframe["ema_slow_1h"]) & '
                f'(dataframe["adx_1h"] > {adx_threshold}) & '
                '(dataframe["plus_di_1h"] > dataframe["minus_di_1h"]))'
            ),
            "breakout_rsi_adx_1h": (
                f'((dataframe["close"] > dataframe["donchian_high_20"]) & '
                '(dataframe["volume"] > dataframe["volume_mean_20"]) & '
                f'(dataframe["rsi"] > {buy_rsi}) & '
                f'(dataframe["adx"] > {adx_threshold}) & '
                '(dataframe["plus_di"] > dataframe["minus_di"]) & '
                '(dataframe["ema_fast_1h"] > dataframe["ema_slow_1h"]) & '
                f'(dataframe["adx_1h"] > {adx_threshold}) & '
                '(dataframe["plus_di_1h"] > dataframe["minus_di_1h"]))'
            ),
            "breakout_rsi_adx_4h": (
                f'((dataframe["close"] > dataframe["donchian_high_20"]) & '
                '(dataframe["volume"] > dataframe["volume_mean_20"]) & '
                f'(dataframe["rsi"] > {buy_rsi}) & '
                f'(dataframe["adx"] > {adx_threshold}) & '
                '(dataframe["plus_di"] > dataframe["minus_di"]) & '
                '(dataframe["ema_fast_4h"] > dataframe["ema_slow_4h"]) & '
                f'(dataframe["adx_4h"] > {adx_threshold}) & '
                '(dataframe["plus_di_4h"] > dataframe["minus_di_4h"]))'
            ),
            "mean_reversion_bb": (
                f'((dataframe["close"] < dataframe["bb_lower"]) & '
                f'(dataframe["rsi"] < {buy_rsi}) & '
                f'(dataframe["adx"] < {adx_threshold}))'
            ),
        }
        entry_expression = entry_expressions[entry_signal_mode]
        exit_signal_mode = str(parameter_set.get("exit_signal_mode") or "rsi_only").lower()
        if exit_signal_mode not in {"ema_or_rsi", "ema_and_rsi", "rsi_only", "ema_only"}:
            raise ValueError(f"unsupported_exit_signal_mode:{exit_signal_mode}")
        exit_expressions = {
            "ema_or_rsi": f'((dataframe["ema_fast"] < dataframe["ema_slow"]) | (dataframe["rsi"] > {sell_rsi}))',
            "ema_and_rsi": f'((dataframe["ema_fast"] < dataframe["ema_slow"]) & (dataframe["rsi"] > {sell_rsi}))',
            "rsi_only": f'(dataframe["rsi"] > {sell_rsi})',
            "ema_only": '(dataframe["ema_fast"] < dataframe["ema_slow"])',
        }
        exit_expression = exit_expressions[exit_signal_mode]
        strategy_path = layout["strategies_path"] / f"{class_name}.py"
        informative_methods = ""
        for informative_timeframe in informative_timeframes:
            method_suffix = informative_timeframe.replace("-", "_")
            informative_methods += f'''
    @informative("{informative_timeframe}")
    def populate_indicators_{method_suffix}(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe["ema_fast"] = dataframe["close"].ewm(span=8, adjust=False).mean()
        dataframe["ema_slow"] = dataframe["close"].ewm(span=21, adjust=False).mean()
        dataframe["adx"] = ta.ADX(dataframe, timeperiod=14)
        dataframe["plus_di"] = ta.PLUS_DI(dataframe, timeperiod=14)
        dataframe["minus_di"] = ta.MINUS_DI(dataframe, timeperiod=14)
        return dataframe
'''
        code = f'''from freqtrade.strategy import IStrategy, informative
from pandas import DataFrame
import talib.abstract as ta


class {class_name}(IStrategy):
    INTERFACE_VERSION = 3
    timeframe = "{timeframe}"
    can_short = False
    minimal_roi = {json.dumps(roi, ensure_ascii=False)}
    stoploss = {stoploss}
    startup_candle_count = 100
    use_exit_signal = True
    exit_profit_only = False
    ignore_roi_if_entry_signal = False
    qf_buy_rsi = {buy_rsi}
    qf_sell_rsi = {sell_rsi}
    qf_entry_signal_mode = "{entry_signal_mode}"
    qf_exit_signal_mode = "{exit_signal_mode}"
    qf_strategy_family = "{parameter_set.get("strategy_family") or entry_signal_mode}"
    qf_adx_threshold = {repr(adx_threshold)}
    qf_informative_timeframes = {json.dumps(informative_timeframes)}

    def populate_indicators(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe["ema_fast"] = dataframe["close"].ewm(span=8, adjust=False).mean()
        dataframe["ema_slow"] = dataframe["close"].ewm(span=21, adjust=False).mean()
        delta = dataframe["close"].diff()
        gain = delta.clip(lower=0).ewm(alpha=1/14, adjust=False).mean()
        loss = (-delta.clip(upper=0)).ewm(alpha=1/14, adjust=False).mean()
        rs = gain / loss.replace(0, 1e-9)
        dataframe["rsi"] = 100 - (100 / (1 + rs))
        dataframe["adx"] = ta.ADX(dataframe, timeperiod=14)
        dataframe["plus_di"] = ta.PLUS_DI(dataframe, timeperiod=14)
        dataframe["minus_di"] = ta.MINUS_DI(dataframe, timeperiod=14)
        dataframe["donchian_high_20"] = dataframe["high"].rolling(20).max().shift(1)
        dataframe["volume_mean_20"] = dataframe["volume"].rolling(20).mean().shift(1)
        dataframe["bb_mid"] = dataframe["close"].rolling(20).mean()
        dataframe["bb_std"] = dataframe["close"].rolling(20).std()
        dataframe["bb_lower"] = dataframe["bb_mid"] - (2.0 * dataframe["bb_std"])
        return dataframe
{informative_methods}

    def populate_entry_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe.loc[
            {entry_expression} &
            (dataframe["volume"] > 0),
            ["enter_long", "enter_tag"],
        ] = (1, "{entry_signal_mode}_buy_rsi_{buy_rsi:g}")
        return dataframe

    def populate_exit_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe.loc[
            {exit_expression} &
            (dataframe["volume"] > 0),
            ["exit_long", "exit_tag"],
        ] = (1, "{exit_signal_mode}_sell_rsi_{sell_rsi:g}")
        return dataframe
'''
        strategy_path.write_text(code, encoding="utf-8")
        return strategy_path, {
            "proof_version": "strategy_parameter_consumption_v1",
            "strategy_path": str(strategy_path),
            "strategy_file_sha256": file_hash(str(strategy_path)),
            "buy_rsi": buy_rsi,
            "sell_rsi": sell_rsi,
            "entry_signal_mode": entry_signal_mode,
            "strategy_family": parameter_set.get("strategy_family")
            or entry_signal_mode,
            "exit_signal_mode": exit_signal_mode,
            "adx_threshold": adx_threshold,
            "informative_timeframes": informative_timeframes,
            "regime_consensus": parameter_set.get("regime_consensus"),
            "entry_expression": entry_expression,
            "exit_expression": exit_expression,
            "consumed_by": [
                "populate_entry_trend.buy_rsi",
                "populate_entry_trend.entry_signal_mode",
                "populate_entry_trend.strategy_family",
                "populate_entry_trend.adx_threshold",
                "populate_entry_trend.informative_timeframes",
                "populate_exit_trend.sell_rsi",
                "populate_exit_trend.exit_signal_mode",
            ],
            "freqtrade_flags": {
                "use_exit_signal": True,
                "exit_profit_only": False,
                "ignore_roi_if_entry_signal": False,
            },
        }

    def _load_backtest_export_json(self, result_path, require_trade_cashflows=False):
        if require_trade_cashflows:
            from qf_research_cashflow import load_export
            return load_export(result_path)
        result_path = Path(result_path)
        if result_path.suffix.lower() == ".zip":
            with zipfile.ZipFile(result_path) as zf:
                names = [name for name in zf.namelist() if name.endswith(".json") and not name.endswith(".meta.json")]
                if not names:
                    raise RuntimeError(f"no json result inside {result_path}")
                with zf.open(names[0]) as fh:
                    return json.loads(fh.read().decode("utf-8"))
        return json.loads(result_path.read_text(encoding="utf-8"))

    def _backtest_result_patterns(self, recursive=False):
        prefixes = [
            "backtest-result*.zip",
            "backtest-result*.json",
            "backtest_results*.zip",
            "backtest_results*.json",
            "*backtest-result*.zip",
            "*backtest-result*.json",
        ]
        if recursive:
            return [f"**/{pattern}" for pattern in prefixes]
        return prefixes

    def _started_epoch_floor(self, started_at):
        if not started_at:
            return 0
        try:
            return datetime.fromisoformat(str(started_at).replace("Z", "+00:00")).timestamp() - 5
        except Exception:
            return 0

    def _is_backtest_result_file(self, path):
        p = Path(path)
        name = p.name.lower()
        if name.endswith(".meta.json") or name.endswith(".config.json"):
            return False
        if p.suffix.lower() not in {".zip", ".json"}:
            return False
        if "backtest-result" in name or "backtest_results" in name:
            return True
        return False

    def _extract_export_paths_from_text(self, text, run_dir=None, fallback_root=None):
        paths = []
        raw_text = str(text or "")
        path_re = re.compile(r"(?P<path>(?:[A-Za-z]:\\\\|/)[^\\s'\"<>]+?\\.(?:zip|json))", re.IGNORECASE)
        for match in path_re.finditer(raw_text):
            paths.append(match.group("path").strip())
        quoted_re = re.compile(r"['\"](?P<path>[^'\"]+?\\.(?:zip|json))['\"]", re.IGNORECASE)
        for match in quoted_re.finditer(raw_text):
            paths.append(match.group("path").strip())
        normalized = []
        for raw in paths:
            raw = raw.strip().rstrip(".,;)")
            candidates = [Path(raw)]
            if run_dir and not Path(raw).is_absolute():
                candidates.append(Path(run_dir) / raw)
            if fallback_root and not Path(raw).is_absolute():
                candidates.append(Path(fallback_root) / raw)
            for candidate in candidates:
                if str(candidate) not in normalized:
                    normalized.append(str(candidate))
        return normalized

    def _collect_backtest_result_files(self, root, started_epoch=0, recursive=False, limit=200):
        root = Path(root)
        files = []
        if not root.exists():
            return files
        patterns = self._backtest_result_patterns(recursive=recursive)
        for pattern in patterns:
            iterator = root.glob(pattern)
            for p in iterator:
                if not p.is_file() or not self._is_backtest_result_file(p):
                    continue
                try:
                    st = p.stat()
                    if started_epoch and st.st_mtime < started_epoch:
                        continue
                    files.append(p)
                except Exception:
                    continue
        unique = {}
        for p in files:
            unique[str(p)] = p
        files = list(unique.values())
        files.sort(key=lambda p: p.stat().st_mtime if p.exists() else 0, reverse=True)
        return files[:limit]

    def _latest_backtest_result_file(self, backtest_dir, fallback_root=None, started_at=None, stdout="", stderr="", export_filename=None):
        run_dir = Path(backtest_dir)
        started_epoch = self._started_epoch_floor(started_at)
        explicit_paths = []
        if export_filename:
            explicit_paths.extend([str(export_filename), str(run_dir / str(export_filename))])
        explicit_paths.extend(self._extract_export_paths_from_text(stdout, run_dir=run_dir, fallback_root=fallback_root))
        explicit_paths.extend(self._extract_export_paths_from_text(stderr, run_dir=run_dir, fallback_root=fallback_root))
        for raw in explicit_paths:
            p = Path(raw)
            if not p.is_file() or not self._is_backtest_result_file(p):
                continue
            try:
                if started_epoch and p.stat().st_mtime < started_epoch:
                    continue
            except Exception:
                continue
            return p

        files = self._collect_backtest_result_files(run_dir, started_epoch=started_epoch, recursive=False)
        if not files:
            files = self._collect_backtest_result_files(run_dir, started_epoch=started_epoch, recursive=True)
        if not files and fallback_root:
            files = self._collect_backtest_result_files(Path(fallback_root), started_epoch=started_epoch, recursive=True)
        if not files:
            return None
        return max(files, key=lambda p: p.stat().st_mtime)

    def _backtest_export_diagnostics(self, run_dir, fallback_root=None, started_at=None, stdout="", stderr="", export_filename=None):
        run_dir = Path(run_dir)
        patterns = self._backtest_result_patterns(recursive=False)
        started_epoch = self._started_epoch_floor(started_at)
        parsed_paths = []
        if export_filename:
            parsed_paths.extend([str(export_filename), str(run_dir / str(export_filename))])
        parsed_paths.extend(self._extract_export_paths_from_text(stdout, run_dir=run_dir, fallback_root=fallback_root))
        parsed_paths.extend(self._extract_export_paths_from_text(stderr, run_dir=run_dir, fallback_root=fallback_root))
        parsed_export_paths = []
        for raw in dict.fromkeys(parsed_paths):
            p = Path(raw)
            try:
                parsed_export_paths.append({"path": str(p), "exists": p.exists(), "size": p.stat().st_size if p.exists() and p.is_file() else 0})
            except Exception:
                parsed_export_paths.append({"path": str(p), "exists": False})
        run_files = []
        for p in self._collect_backtest_result_files(run_dir, started_epoch=started_epoch, recursive=False):
            try:
                run_files.append({"path": str(p), "size": p.stat().st_size, "mtime": p.stat().st_mtime})
            except Exception:
                run_files.append({"path": str(p)})
        recursive_run_files = []
        for p in self._collect_backtest_result_files(run_dir, started_epoch=started_epoch, recursive=True):
            try:
                recursive_run_files.append({"path": str(p), "size": p.stat().st_size, "mtime": p.stat().st_mtime})
            except Exception:
                recursive_run_files.append({"path": str(p)})
        # P0 FIX: when export glob returns empty but dir exists, capture listing.
        all_dir_files = []
        if not run_files and run_dir.exists():
            try:
                all_dir_files = sorted([
                    {"name": str(f.relative_to(run_dir)), "size": f.stat().st_size if f.is_file() else 0, "is_dir": f.is_dir()}
                    for f in run_dir.rglob("*")
                ], key=lambda x: x["name"])[:200]
            except Exception:
                all_dir_files = []
        fallback_files = []
        if fallback_root:
            for p in self._collect_backtest_result_files(Path(fallback_root), started_epoch=started_epoch, recursive=True, limit=50):
                try:
                    st = p.stat()
                    fallback_files.append({"path": str(p), "size": st.st_size, "mtime": st.st_mtime})
                except Exception:
                    fallback_files.append({"path": str(p)})
            fallback_files = sorted(fallback_files, key=lambda x: x.get("mtime", 0), reverse=True)[:20]
        return {
            "parser_stage": "post_backtest_export_discovery",
            "run_dir": str(run_dir),
            "glob_pattern": patterns,
            "run_dir_exists": run_dir.exists(),
            "run_dir_files": run_files,
            "recursive_run_dir_files": recursive_run_files,
            "all_dir_files": all_dir_files,
            "fallback_root": str(fallback_root or ""),
            "fallback_candidates": fallback_files,
            "parsed_export_paths": parsed_export_paths,
            "explicit_export_filename": str(export_filename or ""),
            "stdout_tail": str(stdout or "")[-2000:],
            "stderr_tail": str(stderr or "")[-2000:],
        }

    def _classify_process_failure_text(self, stdout="", stderr="", rc=None):
        text = f"{stdout or ''}\n{stderr or ''}".lower()
        if "untrusted" in text and ("mount" in text or "装入点" in text):
            return "worker_path_junction_untrusted_mount"
        if "winerror 448" in text or "不受信任的装入点" in text:
            return "worker_path_junction_untrusted_mount"
        if (
            "exchangeinfo" in text
            or "fetch_markets" in text
            or "load_markets" in text
            or "could not load markets" in text
            or "exchangenotavailable" in text
        ):
            if "testnet.binancefuture.com" in text:
                return "exchange_testnet_market_metadata_unreachable"
            if "fapi.binance.com" in text or "binanceusdm" in text:
                return "exchange_market_metadata_unreachable"
            return "exchange_market_metadata_unreachable"
        # Freqtrade prints benign timeout-shaped labels such as unfilledtimeout
        # and Entry/Exit Timeouts in successful reports. Treat only process or
        # transport timeout evidence as process_timeout.
        hard_timeout_markers = (
            "process_timeout",
            "subprocess.timeout",
            "subprocess timed out",
            "timeout expired",
            "timed out after",
            "command timed out",
            "read timed out",
            "connection timed out",
            "request timed out",
            "operation timed out",
        )
        benign_timeout_markers = (
            "unfilledtimeout",
            "entry/exit timeouts",
            "entry timeouts",
            "exit timeouts",
            "timeout_count",
            "exit_timeout_count",
            "entry_timeout_count",
        )
        if rc == 124:
            return "process_timeout"
        if any(marker in text for marker in hard_timeout_markers):
            if not any(marker in text for marker in benign_timeout_markers):
                return "process_timeout"
        if "jwt_secret_key" in text or "ws_token" in text or (
            "api_server" in text and "too short" in text
        ):
            return "config_schema_error"
        if "no data found" in text or "no history for" in text or "no pair data" in text:
            return "no_data_found"
        if "configuration" in text or "invalid" in text or "operationalexception" in text:
            return "config_error"
        if rc not in (0, None):
            return "returncode_nonzero"
        return ""
    def _classify_backtest_failure(self, backtest, parse_error, export_diagnostics):
        rc = backtest.get("returncode")
        failure = self._classify_process_failure_text(
            backtest.get("stdout") or "",
            backtest.get("stderr") or "",
            rc,
        )
        if failure:
            return failure
        if parse_error and "no_backtest_export_file_found" in parse_error:
            if not export_diagnostics.get("run_dir_files") and not export_diagnostics.get("recursive_run_dir_files") and not export_diagnostics.get("parsed_export_paths"):
                return "glob_empty"
            return "export_missing"
        if parse_error:
            return "parse_error"
        return ""

    def _normalize_exit_reason_value(self, value):
        raw = str(value or "").strip()
        if not raw or raw.lower() in {"none", "null", "nan", "n/a", "-"}:
            return "unknown"
        normalized = raw.lower().replace(" ", "_").replace("-", "_")
        aliases = {
            "roi": "roi",
            "minimal_roi": "roi",
            "exit_signal": "signal_exit",
            "signal": "signal_exit",
            "sell_signal": "signal_exit",
            "custom_exit": "custom_exit",
            "stop_loss": "stop_loss",
            "stoploss": "stop_loss",
            "trailing_stop_loss": "trailing_stop_loss",
            "force_exit": "force_exit",
            "force_sell": "force_exit",
            "emergency_exit": "emergency_exit",
            "timeout": "timeout",
            "liquidation": "liquidation",
        }
        return aliases.get(normalized, normalized[:120])

    def _extract_exit_reason_from_trade(self, trade):
        if not isinstance(trade, dict):
            return "unknown", ""
        for key in (
            "exit_reason", "sell_reason", "close_reason", "exit_tag",
            "exit_type", "sell_tag", "reason", "order_reason", "close_reason_type",
            "exit_signal_reason", "exit_reason_type", "trade_exit_reason"
        ):
            reason = self._normalize_exit_reason_value(trade.get(key))
            if reason != "unknown":
                return reason, key
        orders = trade.get("orders") or trade.get("order_list") or []
        if isinstance(orders, list):
            for order in reversed(orders):
                if isinstance(order, dict):
                    for key in ("exit_reason", "ft_order_tag", "order_tag", "reason", "side", "type", "order_type"):
                        reason = self._normalize_exit_reason_value(order.get(key))
                        if reason not in {"unknown", "buy", "entry", "long"}:
                            return reason, "orders." + key
        return "unknown", ""

    def _extract_exit_summary_item(self, item):
        if not isinstance(item, dict):
            return "unknown", 0, ""
        reason = "unknown"
        source = ""
        for key in (
            "exit_reason", "reason", "sell_reason", "close_reason", "exit_tag",
            "exit_type", "key", "name", "label", "Exit Reason", "exit reason"
        ):
            reason = self._normalize_exit_reason_value(item.get(key))
            if reason != "unknown":
                source = key
                break
        count = 0
        for key in ("trades", "count", "exits", "exit_count", "Exits", "Trades"):
            try:
                count = int(float(item.get(key) or 0))
            except Exception:
                count = 0
            if count:
                break
        return reason, count, source

    def _parse_box_table_cells(self, line):
        if "│" not in line:
            return []
        cells = [part.strip() for part in line.split("│")[1:-1]]
        return [cell for cell in cells]

    def _recover_exit_reason_counts_from_stdout(self, stdout_text):
        if not stdout_text:
            return {}, {}
        lines = str(stdout_text).splitlines()
        in_table = False
        header_seen = False
        counts = {}
        details = {}
        for line in lines:
            if "EXIT REASON STATS" in line:
                in_table = True
                header_seen = False
                continue
            if not in_table:
                continue
            if "MIXED TAG STATS" in line or "SUMMARY METRICS" in line or "STRATEGY SUMMARY" in line:
                break
            cells = self._parse_box_table_cells(line)
            if not cells:
                continue
            if cells and cells[0].lower().replace(" ", "_") == "exit_reason":
                header_seen = True
                continue
            if not header_seen or len(cells) < 2:
                continue
            reason = self._normalize_exit_reason_value(cells[0])
            if reason in {"unknown", "total"}:
                continue
            try:
                count = int(float(cells[1].replace(",", "")))
            except Exception:
                continue
            if count <= 0:
                continue
            counts[reason] = counts.get(reason, 0) + count
            details[reason] = {
                "source": "stdout.EXIT_REASON_STATS",
                "raw_reason": cells[0],
                "count": count,
                "avg_profit_pct": cells[2] if len(cells) > 2 else "",
                "profit_abs": cells[3] if len(cells) > 3 else "",
                "avg_duration": cells[5] if len(cells) > 5 else "",
            }
        return counts, details

    def _futures_risk_evidence(self, structured, params, market_type):
        pairs = structured.get("pairs") or [structured.get("pair")]
        pair_text = ",".join([str(p) for p in pairs if p])
        is_futures = str(market_type or "").lower() == "futures" or ":USDT" in pair_text
        if not is_futures:
            return {}
        requested_leverage = _float_or(params.get("leverage") or params.get("requested_leverage") or params.get("leverage_value"), 1.0)
        if requested_leverage <= 0:
            requested_leverage = 1.0
        stake = _float_or(structured.get("stake_amount"), 0.0)
        if stake <= 0:
            stake = _float_or(params.get("stake_amount"), 100.0)
        total_trades = int(structured.get("total_trades") or 0)
        total_stake = max(stake * max(total_trades, 1), 0.0)
        notional = total_stake * requested_leverage
        avg_duration_min = _float_or(structured.get("avg_duration") or structured.get("average_duration"), 0.0)
        funding_rate = _float_or(params.get("funding_rate_assumption") or params.get("funding_rate"), 0.0)
        slippage = _float_or(params.get("slippage_assumption") or params.get("slippage"), 0.0)
        maintenance_margin = _float_or(params.get("maintenance_margin_ratio") or params.get("maintenance_margin"), 0.005)
        funding_periods = (avg_duration_min / 60.0 / 8.0) * max(total_trades, 0)
        funding_cost = notional * funding_rate * funding_periods if funding_rate else 0.0
        slippage_cost = notional * slippage * 2.0 if slippage else 0.0
        liquidation_distance = max((1.0 / requested_leverage) - maintenance_margin, 0.0) if requested_leverage else 0.0
        if liquidation_distance < 0.15:
            liquidation_risk_level = "high"
        elif liquidation_distance < 0.35:
            liquidation_risk_level = "medium"
        else:
            liquidation_risk_level = "low"
        native_effective = bool(params.get("leverage_native_confirmed"))
        raw_profit = _float_or(structured.get("profit_total_abs"), 0.0)
        leverage_adjusted_profit = raw_profit * requested_leverage - funding_cost - slippage_cost
        return {
            "market_type": "futures",
            "contract_pair": structured.get("pair"),
            "requested_leverage": requested_leverage,
            "leverage_native_confirmed": native_effective,
            "leverage_effective_source": "freqtrade_native_confirmed" if native_effective else "post_process_estimate_not_exchange_execution",
            "margin_mode": params.get("margin_mode") or "isolated",
            "stake_margin_estimate": round(total_stake, 8),
            "notional_exposure_estimate": round(notional, 8),
            "funding_rate_assumption": funding_rate,
            "funding_cost_estimate": round(funding_cost, 8),
            "slippage_assumption": slippage,
            "slippage_cost_estimate": round(slippage_cost, 8),
            "maintenance_margin_assumption": maintenance_margin,
            "liquidation_distance_pct_estimate": round(liquidation_distance * 100.0, 4),
            "liquidation_risk_level": liquidation_risk_level,
            "leverage_adjusted_profit_abs_estimate": round(leverage_adjusted_profit, 8),
            "risk_model_version": "futures_risk_postprocess_v1123_15",
            "risk_note": "Risk fields are evidence estimates for futures gate; they do not authorize live trading and do not prove exchange-native leverage execution unless leverage_native_confirmed=true.",
        }

    @staticmethod
    def _native_profit_fields_for_json(strategy_data):
        from qf_research_cashflow import native_profit_fields_for_json
        return native_profit_fields_for_json(strategy_data)

    @staticmethod
    def _native_export_error_observation(exc, stage):
        from qf_native_execution_artifact import SourceError
        from qf_research_cashflow import CashflowError
        stages = {"capture_export", "parse_export_json", "extract_metrics", "hash_export",
                  "recompute_native_execution"}
        cashflow_codes = {
            "export_byte_limit", "zip_member_limit", "ambiguous_export_json",
            "invalid_json", "structure_limit", "object_limit", "invalid_text",
            "collection_limit", "number_required", "invalid_decimal",
            "nonfinite_number", "numeric_bound_exceeded", "value_limit",
            "duplicate_json_key",
        }
        family, code = "Exception", "native_export_parse_failed"
        if isinstance(exc, CashflowError):
            family = "CashflowError"
            code = exc.code if isinstance(exc.code, str) and exc.code in cashflow_codes else "unrecognized_cashflow_error"
        elif isinstance(exc, SourceError):
            family, code = "SourceError", "native_source_error"
        return {
            "schema_version": "native_export_parse_failure_v1",
            "stage": stage if isinstance(stage, str) and stage in stages else "unknown",
            "exception_family": family,
            "code": code,
            "evidence_validated": False,
        }

    def _extract_backtest_metrics(self, export_data, strategy_name, pair, timeframe, timerange, result_file, backtest, params, *, observed_cost_runtime=None):
        cashflow_report = None
        from qf_freqtrade_cost_consumer import dispatch_cashflow, requested
        if params.get("require_trade_cashflows") or requested(params):
            cashflow_report = dispatch_cashflow(export_data, strategy_name, params,
                                                runtime=observed_cost_runtime)
            if not cashflow_report["complete"]:
                # Do not send malformed trades through the permissive legacy
                # parser or turn an incomplete export into valid zero trades.
                return {"trade_cashflow_evidence": cashflow_report}
        strategies = export_data.get("strategy") if isinstance(export_data, dict) else {}
        strategy_data = {}
        if isinstance(strategies, dict):
            strategy_data = strategies.get(strategy_name) or (next(iter(strategies.values())) if strategies else {})
        if not isinstance(strategy_data, dict):
            strategy_data = {}
        trades = strategy_data.get("trades") or []
        total_trades = int(strategy_data.get("total_trades", len(trades)) or 0)
        exit_summary = (
            strategy_data.get("exit_reason_summary")
            or strategy_data.get("exit_reason_stats")
            or strategy_data.get("exit_reasons")
            or strategy_data.get("sell_reason_summary")
            or []
        )
        exit_reason_counts = {}
        parser_field_source = {}
        for item in exit_summary:
            reason, count, source = self._extract_exit_summary_item(item)
            if count:
                exit_reason_counts[reason] = exit_reason_counts.get(reason, 0) + count
                parser_field_source[reason] = source or "exit_reason_summary.missing_reason"
        summary_total = sum(int(v or 0) for v in exit_reason_counts.values())
        summary_unknown = int(exit_reason_counts.get("unknown", 0) or 0)
        summary_credible = bool(exit_reason_counts) and (
            summary_total <= max(total_trades, 0) and summary_unknown < summary_total
        )
        if not summary_credible:
            exit_reason_counts = {}
            parser_field_source = {}
        has_exit_summary = summary_credible
        wins = int(strategy_data.get("wins", 0) or 0)
        losses = int(strategy_data.get("losses", 0) or 0)
        draws = int(strategy_data.get("draws", 0) or 0)
        winrate = round((wins / total_trades) * 100, 2) if total_trades else 0.0
        profit_total_abs = float(strategy_data.get("profit_total_abs", 0) or 0)
        profit_total_raw = strategy_data.get("profit_total_pct")
        if profit_total_raw is None:
            profit_total_raw = float(strategy_data.get("profit_total", 0) or 0) * 100
        profit_total_pct = float(profit_total_raw or 0)
        profit_mean_pct = float(strategy_data.get("profit_mean_pct", (strategy_data.get("profit_mean", 0) or 0) * 100) or 0)
        max_drawdown = strategy_data.get("max_drawdown_account")
        if max_drawdown is None:
            max_drawdown = strategy_data.get("max_drawdown")
        if max_drawdown is None:
            max_drawdown = strategy_data.get("max_drawdown_abs", 0)
        durations = []
        fee_estimate = 0.0
        signal_count = 0
        enter_tag_counts = {}
        rejected_signals = int(strategy_data.get("rejected_signals", strategy_data.get("rejected_entries", 0)) or 0)
        gross_profit_abs = 0.0
        gross_loss_abs = 0.0
        total_stake = 0.0
        for trade in trades:
            if not isinstance(trade, dict):
                continue
            signal_count += 1
            enter_tag = str(
                trade.get("enter_tag")
                or trade.get("buy_tag")
                or "unknown"
            ).strip() or "unknown"
            enter_tag_counts[enter_tag] = enter_tag_counts.get(enter_tag, 0) + 1
            if not has_exit_summary:
                reason, source = self._extract_exit_reason_from_trade(trade)
                exit_reason_counts[reason] = exit_reason_counts.get(reason, 0) + 1
                parser_field_source[reason] = source or "trade.missing_exit_reason_field"
            try:
                durations.append(float(trade.get("trade_duration", 0) or 0))
            except Exception:
                pass
            try:
                stake = float(trade.get("stake_amount", 0) or 0)
                total_stake += stake
                fee_open = float(trade.get("fee_open", 0) or 0)
                fee_close = float(trade.get("fee_close", 0) or 0)
                fee_estimate += stake * (fee_open + fee_close)
            except Exception:
                pass
            try:
                profit_abs = float(trade.get("profit_abs", trade.get("close_profit_abs", 0)) or 0)
                if profit_abs > 0:
                    gross_profit_abs += profit_abs
                elif profit_abs < 0:
                    gross_loss_abs += abs(profit_abs)
            except Exception:
                pass
        avg_duration = round(sum(durations) / len(durations), 2) if durations else 0
        profit_factor_raw = strategy_data.get("profit_factor")
        if profit_factor_raw is None:
            if gross_loss_abs > 0:
                profit_factor = gross_profit_abs / gross_loss_abs
            elif gross_profit_abs > 0:
                profit_factor = 999.0
            else:
                profit_factor = 0.0
        else:
            profit_factor = float(profit_factor_raw or 0)
        fee_ratio = fee_estimate / max(abs(profit_total_abs) + fee_estimate, 1e-9) if fee_estimate else 0.0
        fee_to_profit_ratio = fee_estimate / max(abs(profit_total_abs), 1e-9) if fee_estimate else 0.0
        fee_to_stake_ratio = fee_estimate / max(total_stake, 1e-9) if total_stake else 0.0
        no_trade_reason = ""
        valid_no_trade_evidence = False
        if total_trades == 0:
            valid_no_trade_evidence = True
            no_trade_reason = "backtest_export_returned_zero_trades; treat as valid no-trade evidence and expand sample/timeframe/pair before strategy failure"
        cost_failure_reason = ""
        if total_trades > 0 and profit_total_abs <= 0 and fee_estimate > abs(profit_total_abs):
            cost_failure_reason = "fee_drag_or_cost_profile_exceeds_gross_edge"
        stdout_exit_reason_counts = {}
        stdout_exit_reason_details = {}
        if total_trades > 0:
            stdout_exit_reason_counts, stdout_exit_reason_details = self._recover_exit_reason_counts_from_stdout(backtest.get("stdout") or "")
        if stdout_exit_reason_counts:
            stdout_total = sum(int(v or 0) for v in stdout_exit_reason_counts.values())
            current_unknown = int(exit_reason_counts.get("unknown", 0) or 0)
            current_total = sum(int(v or 0) for v in exit_reason_counts.values())
            if current_unknown >= max(total_trades, 1) or current_total > total_trades or current_total == 0:
                exit_reason_counts = stdout_exit_reason_counts
                parser_field_source = {reason: "stdout.EXIT_REASON_STATS" for reason in stdout_exit_reason_counts}
        if total_trades > 0 and profit_total_abs <= 0 and exit_reason_counts.get("signal_exit", 0) >= max(1, int(total_trades * 0.5)):
            if cost_failure_reason:
                cost_failure_reason = "exit_signal_loss_dominant_plus_fee_drag"
            else:
                cost_failure_reason = "exit_signal_loss_dominant"
        unknown_exit_count = int(exit_reason_counts.get("unknown", 0) or 0)
        exit_reason_unknown_ratio = round(unknown_exit_count / max(total_trades, 1), 6) if total_trades else 0.0
        if total_trades and not exit_reason_counts:
            exit_reason_parser_status = "export_missing_exit_reason_field"
        elif unknown_exit_count >= max(total_trades, 1):
            exit_reason_parser_status = "parser_mapping_gap"
        elif stdout_exit_reason_counts and parser_field_source and all(v == "stdout.EXIT_REASON_STATS" for v in parser_field_source.values()):
            exit_reason_parser_status = "stdout_tag_stats_recovered"
        else:
            exit_reason_parser_status = "trade_or_export_field_parsed"
        structured = {
            "pair": pair,
            "pairs": params.get("pairs") or [pair],
            "strategy": strategy_name,
            "timeframe": timeframe,
            "timerange": timerange,
            "stake_amount": params.get("stake_amount", "config"),
            "total_trades": total_trades,
            "wins": wins,
            "losses": losses,
            "draws": draws,
            "winrate": winrate,
            "profit_total_abs": profit_total_abs,
            "profit_total_pct": profit_total_pct,
            "profit_total_pct_semantics_version": "native_pct_or_ratio_times_100_v1",
            "native_profit_fields": self._native_profit_fields_for_json(strategy_data),
            "native_profit_fields_encoding": "selected_decimal_values_as_lossless_strings_v1",
            "profit_mean_pct": profit_mean_pct,
            "max_drawdown": float(max_drawdown or 0),
            "fee": params.get("fee", ""),
            "fee_setting": params.get("fee", ""),
            "fee_estimate": round(fee_estimate, 8),
            "fee_ratio": round(fee_ratio, 8),
            "fee_to_profit_ratio": round(fee_to_profit_ratio, 8),
            "fee_to_stake_ratio": round(fee_to_stake_ratio, 8),
            "profit_factor": round(float(profit_factor or 0), 6),
            "average_profit": profit_mean_pct,
            "average_duration": avg_duration,
            "avg_duration": avg_duration,
            "rejected_signals": rejected_signals,
            "enter_tag_counts": enter_tag_counts,
            "entry_count": total_trades,
            "entry_count_source": "backtest_trades",
            "exit_reason_counts": exit_reason_counts,
            "unknown_count": unknown_exit_count,
            "unknown_ratio": exit_reason_unknown_ratio,
            "exit_reason_unknown_ratio": exit_reason_unknown_ratio,
            "parser_field_source": parser_field_source,
            "exit_reason_parser_status": exit_reason_parser_status,
            "exit_reason_stdout_tag_stats": stdout_exit_reason_details,
            "exit_reason_parser_note": "Freqtrade 2026.5.1 compatible exit summary/trade/stdout parser" if total_trades else "",
            "signal_count": signal_count,
            "no_trade_reason": no_trade_reason,
            "valid_no_trade_evidence": valid_no_trade_evidence,
            "cost_failure_reason": cost_failure_reason,
            "result_file": str(result_file) if result_file else "",
            "backtest_result_file": str(result_file) if result_file else "",
            "export_file_hash": file_hash(str(result_file)) if result_file and Path(result_file).exists() else "",
            "parser_version": "worker_parser_exit_reason_compat_2026051_v1123_16",
            "stdout_tail": (backtest.get("stdout") or "")[-4000:],
            "stderr_tail": (backtest.get("stderr") or "")[-4000:],
        }
        market_type = self._normalize_market_type(params, params.get("pairs") or [pair])
        futures_risk = self._futures_risk_evidence(structured, params, market_type)
        if futures_risk:
            structured["futures_risk"] = futures_risk
            structured["leverage_requested"] = futures_risk.get("requested_leverage")
            structured["liquidation_distance_pct_estimate"] = futures_risk.get("liquidation_distance_pct_estimate")
            structured["funding_cost_estimate"] = futures_risk.get("funding_cost_estimate")
            structured["slippage_cost_estimate"] = futures_risk.get("slippage_cost_estimate")
        if cashflow_report is not None:
            structured["trade_cashflow_evidence"] = cashflow_report
        return structured

    def _decision_from_structured_backtest(self, structured, params=None):
        params = params or {}
        if params.get("require_trade_cashflows"):
            report = structured.get("trade_cashflow_evidence") or {}
            return {
                "promote_candidate": False, "demote_candidate": False,
                "eliminate_candidate": False, "needs_more_sample": False,
                "needs_parameter_test": False, "needs_pair_expansion": False,
                "needs_timeframe_expansion": False, "dry_run_candidate": False,
                "live_small_candidate": False, "no_signal_evidence": False,
                "cost_failure_reason": "",
                "decision_reason": (
                    "development_cashflow_evidence_not_oos_promotion"
                    if report.get("status") == "VALID"
                    else "required_trade_cashflow_evidence_invalid"
                ),
                "evidence_class": "development",
                "next_experiment": "independent_control_and_acceptance_owned_by_main",
            }
        total = structured.get("total_trades", 0)
        profit = structured.get("profit_total_abs", 0)
        winrate = structured.get("winrate", 0)
        drawdown = abs(float(structured.get("max_drawdown", 0) or 0))
        decision = {
            "promote_candidate": False,
            "demote_candidate": False,
            "eliminate_candidate": False,
            "needs_more_sample": False,
            "needs_parameter_test": False,
            "needs_pair_expansion": False,
            "needs_timeframe_expansion": False,
            "cost_failure_reason": structured.get("cost_failure_reason", ""),
            "no_signal_evidence": False,
            "dry_run_candidate": False,
            "live_small_candidate": False,
            "next_experiment": "",
            "decision_reason": "",
        }
        if params.get("task_family") == "bnb_strategy_family_artifact_v1":
            gates = params.get("success_gates") or {}
            minimum_trades = int(gates.get("minimum_trades") or 20)
            minimum_profit_factor = float(
                gates.get("minimum_profit_factor") or 1.0
            )
            minimum_net_pnl = float(gates.get("minimum_net_pnl") or 0.0)
            maximum_drawdown = float(gates.get("maximum_drawdown") or 0.15)
            maximum_unknown = float(
                gates.get("maximum_unknown_exit_ratio") or 0.05
            )
            minimum_stress_net = float(
                gates.get("minimum_slippage_stress_net") or 0.0
            )
            profit_factor = float(structured.get("profit_factor") or 0)
            unknown_ratio = float(
                structured.get("exit_reason_unknown_ratio")
                or structured.get("unknown_ratio")
                or 0
            )
            stake = float(params.get("stake_amount") or 0)
            slippage = float(params.get("slippage_assumption") or 0)
            slippage_stress_net = float(profit or 0) - (
                int(total or 0) * 2 * stake * slippage
            )
            checks = {
                "sample_thickness": int(total or 0) >= minimum_trades,
                "net_after_fee": float(profit or 0) > minimum_net_pnl,
                "profit_factor": profit_factor >= minimum_profit_factor,
                "drawdown": drawdown <= maximum_drawdown,
                "exit_reason_completeness": unknown_ratio <= maximum_unknown,
                "slippage_stress_net": slippage_stress_net > minimum_stress_net,
            }
            gate_passed = all(checks.values())
            decision.update({
                "promote_candidate": False,
                "demote_candidate": not gate_passed,
                "eliminate_candidate": False,
                "needs_more_sample": not checks["sample_thickness"],
                "needs_parameter_test": False,
                "needs_pair_expansion": False,
                "needs_timeframe_expansion": False,
                "dry_run_candidate": False,
                "live_small_candidate": False,
                "candidate_gate_passed": gate_passed,
                "research_signal_positive": bool(
                    float(profit or 0) > 0 and profit_factor > 1
                ),
                "gate_checks": checks,
                "gate_metrics": {
                    "total_trades": int(total or 0),
                    "net_after_fee": float(profit or 0),
                    "profit_factor": profit_factor,
                    "max_drawdown": drawdown,
                    "unknown_exit_ratio": unknown_ratio,
                    "slippage_stress_net": round(slippage_stress_net, 8),
                },
                "canonical_gate_owner": "hub_strategy_family_candidate_state_machine",
                "next_experiment": (
                    "Hub may evaluate the next frozen stage"
                    if gate_passed
                    else "cold-archive or replace hypothesis; do not open dry-run"
                ),
                "decision_reason": (
                    "research_only_candidate_gate_passed_pending_hub_stage_evaluation"
                    if gate_passed
                    else "research_only_candidate_gate_rejected"
                ),
            })
            return decision
        if total == 0:
            decision.update({
                "needs_more_sample": True,
                "needs_pair_expansion": True,
                "needs_timeframe_expansion": True,
                "no_signal_evidence": True,
                "next_experiment": "expand timerange/pair/timeframe before judging profitability",
                "decision_reason": "valid_no_trade_evidence",
            })
        elif structured.get("cost_failure_reason"):
            decision.update({
                "demote_candidate": True,
                "needs_parameter_test": True,
                "next_experiment": "test lower fee/slippage assumptions, stronger signal threshold, wider ROI/stoploss",
                "decision_reason": structured.get("cost_failure_reason"),
            })
        elif profit > 0 and winrate >= 50 and drawdown <= 10:
            decision.update({
                "promote_candidate": True,
                "dry_run_candidate": True,
                "needs_more_sample": total < 20,
                "next_experiment": "increase sample size then dry-run candidate if evidence remains positive",
                "decision_reason": "positive_after_fee_small_drawdown",
            })
        elif profit <= 0:
            decision.update({
                "demote_candidate": True,
                "needs_parameter_test": True,
                "next_experiment": "small parameter matrix or strategy variant",
                "decision_reason": "negative_structured_backtest",
            })
        else:
            decision.update({
                "needs_more_sample": True,
                "needs_parameter_test": True,
                "next_experiment": "more samples and parameter perturbation",
                "decision_reason": "inconclusive_sample",
            })
        return decision

    def _native_execution_conformance(self, task_id, params, snapshot, audit_raw, structured, backtest):
        from qf_native_execution_artifact import (
            ARCHIVE_TYPE, SCHEMA, SourceError, execution_window, make_capsule,
            need, recompute_native_execution, sha,
        )
        context = getattr(self, "_current_claim_context", None) or {}
        need(snapshot is not None, "native_export_source_unavailable")
        need(context.get("task_id") == task_id == self.config.get("current_task")
             and context.get("worker_generation") == self._runtime_instance_id
             and all(isinstance(context.get(key), str) and context[key]
                     for key in ("claim_id", "worker_generation", "lease_token")),
             "native_export_active_claim_required")
        window = execution_window(backtest)
        capsule = make_capsule(snapshot, audit_raw, window)
        io = getattr(self, "_research_d_io", None)
        evidence_root = io.active_path("evidence") if io is not None and io.active else self.evidence_dir
        target = evidence_root / ("native_execution_sources_" + sha(capsule) + ".zip")
        temporary = target.with_name(target.name + "." + uuid.uuid4().hex + ".partial")
        try:
            with temporary.open("xb") as handle:
                handle.write(capsule)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary, target)
        except OSError:
            raise SourceError("native_capsule_write_failed") from None
        finally:
            temporary.unlink(missing_ok=True)
        upload = self.upload_evidence(task_id, str(target), ARCHIVE_TYPE)
        receipt_ok = self._original_export_recovery_upload_ok(upload)
        receipt = {key: upload[key] for key in ("status", "file_id", "evidence_id") if key in upload}
        result = {"schema_version": SCHEMA, "requested": True,
                  "producer_claim": {key: context[key] for key in ("task_id", "claim_id", "worker_generation")},
                  "source_capsule_upload": receipt, "source_capsule_receipt_present": receipt_ok}
        try:
            result["report"] = recompute_native_execution(capsule, params, structured, window)
        except Exception as exc:
            result["source_error"] = str(exc) if isinstance(exc, SourceError) else "native_execution_check_failed"
            result["parse_diagnostic"] = self._native_export_error_observation(exc, "recompute_native_execution")
        return result

    def _run_structured_backtest(self, task_id, params, strategy_name=None, strategy_path=None, parameter_set=None):
        if params.get('freqtrade_version') == '2026.9' and params.get('D_ft_child_export') == 'typed-FT9-native-CLI-parent-capture-r19-v1':
            from qf_r19_native_cli_r1.entry import execute
            return execute(self, task_id, params)
        if params.get("freqtrade_version") == "2026.9" and params.get("D_ft_child_export") == "typed-FT9-finite-backtesting-memory-r5":
            from qf_ft9_kernel_parent_r7.entry import execute
            return execute(self, task_id, params)
        import qf_freqtrade_cost_consumer as cost
        cost_producer = None
        if cost.requested(params):
            try:
                # The legacy resolver can copy or fetch these task-supplied sources.
                if any(key in params for key in (
                        "strategy_file", "strategy_path", "strategy_file_url", "strategy_url",
                        "strategy_file_content", "strategy_file_base64", "strategy_file_content_base64")):
                    raise cost.CostSourceError("cost_strategy_source_override_forbidden")
                if (strategy_path is not None or parameter_set is not None or
                        strategy_name is not None and strategy_name != params.get("strategy_class")):
                    raise ValueError("cost_original_request_only")
                from qf_research_d_forward import prepare_cost
                cost_producer = prepare_cost(self, task_id, params)
            except Exception as exc:
                held = cost.execution_held()
                held["failure_reason"] = (str(exc) if isinstance(exc, cost.CostSourceError)
                                          else "cost_producer_preparation_" + type(exc).__name__)
                held["failure_stage"] = "prepare_producer"
                held["missing_inputs"] = ["validated_package_claim_runtime_and_explicit_offline_inputs"]
                return held
        initial_balance = params.get("initial_balance")
        if "initial_balance" in params:
            try:
                if isinstance(initial_balance, bool) or not isinstance(initial_balance, (int, float)):
                    raise ValueError
                initial_balance = float(initial_balance)
                if not math.isfinite(initial_balance) or initial_balance <= 0:
                    raise ValueError
            except (TypeError, ValueError, OverflowError):
                raise ValueError("initial_balance must be a finite positive number") from None
        native_required = params.get("require_native_execution_contract_v1", False)
        if type(native_required) is not bool:
            raise ValueError("require_native_execution_contract_v1 must be boolean")
        native_required = native_required or cost_producer is not None
        if native_required and not (
            params.get("require_trade_cashflows") is True and "initial_balance" in params
            and params.get("research_only") is True and params.get("candidate_stage") == "discovery"
            and params.get("live_forbidden") is True and params.get("dry_run_forbidden") is True
            and not params.get("oos_timerange")
        ):
            raise ValueError("native_execution_contract_development_scope_required")
        artifact_prepare = self._prepare_research_input_artifact(task_id, params)
        if artifact_prepare.get("requested") and not artifact_prepare.get("ok"):
            # Stop before layout, auxiliary fetches, engine or stale export lookup.
            # No missing cashflows can overwrite an input transport first cause.
            reason = "research_input_artifact_invalid"
            decision = {key: False for key in (
                "promote_candidate", "demote_candidate", "eliminate_candidate",
                "needs_more_sample", "needs_parameter_test", "needs_pair_expansion",
                "needs_timeframe_expansion", "no_signal_evidence", "dry_run_candidate",
                "live_small_candidate",
            )}
            decision["decision_reason"] = reason
            return {
                "status_ok": False, "result_status": "failed", "failure_reason": reason,
                "preflight_blocked": True, "preflight_reason": reason,
                "engine_started": False, "economic_outcome": False,
                "research_input_artifact": artifact_prepare,
                "external_fetch_allowed": False, "no_stale_or_future_fill": True,
                "data_prepare": {
                    "all_ready": False, "source_mode": "hub_prepared_offline_invalid",
                    "artifact_errors": list(artifact_prepare.get("errors") or []),
                },
                "no_trading_started": True, "structured_backtest_result": {},
                "promotion_decision": decision, "backtest_result_file": "",
                "backtest_command": {
                    "command": "not_executed input_preflight_blocked",
                    "returncode": 2, "stdout": "", "stderr": reason,
                    "preflight_blocked": True, "preflight_reason": reason,
                    "timeout": False,
                },
            }
        if artifact_prepare.get("requested"):
            params = dict(params)
            params["_prepared_research_input_artifact"] = artifact_prepare
            params["auto_download_missing_data"] = False
            if artifact_prepare.get("ok"):
                params["data_path"] = artifact_prepare["data_root"]
        layout = ({key: Path(value) for key, value in cost_producer["route"]["layout"].items()}
                  if cost_producer else self._freqtrade_layout(params))
        self._ensure_freqtrade_dirs(layout)
        if cost_producer and artifact_prepare.get("ok"):
            layout["data_path"] = Path(artifact_prepare["data_root"])
        strategy_name, strategy_path, strategy_precheck = self._resolve_backtest_strategy(layout, params, strategy_name=strategy_name, strategy_path=strategy_path)
        strategy_existed = strategy_precheck.get("strategy_existed_before", False)
        pair = params.get("pair") or "BTC/USDT"
        pairs = params.get("pairs") or [pair]
        market_type = self._normalize_market_type(params, pairs)
        pairs = self._normalize_pairs_for_market(pairs, market_type)
        pair = pairs[0]
        timeframe = params.get("timeframe") or "5m"
        timerange = params.get("timerange") or self._recent_timerange(int(params.get("days", 3)))
        freqai_profile = self._freqai_backtest_profile(layout, params, strategy_name, strategy_path)
        if freqai_profile.get("enabled"):
            config_path = freqai_profile.get("config_path") or (layout["user_data_path"] / "config_freqai_boost005.json")
        else:
            config_path = self._write_public_freqtrade_config(layout, pairs, params)
        config_effective = self._read_json_config_safe(config_path)
        run_dir = (cost_producer["root"] / "exports" if cost_producer else
                   layout["backtest_results_path"] / "quant_fabric_structured" / re.sub(r"[^A-Za-z0-9_.-]+", "_", task_id))
        run_dir.mkdir(parents=True, exist_ok=True)
        data_prepare = self._prepare_backtest_data(
            layout, pairs, timeframe, market_type, params
        )
        feature_sidecars = self._prepare_feature_sidecars(
            layout, params, run_dir
        )
        deterministic_metadata = self._prepare_deterministic_validator_metadata(
            params, run_dir, pairs, market_type, layout=layout
        )
        input_dataset_manifest = self._backtest_input_dataset_manifest(
            layout, pairs, timeframe, data_prepare, feature_sidecars,
            deterministic_metadata,
        )
        process_environment = None
        if feature_sidecars.get("environment") or deterministic_metadata.get("environment"):
            process_environment = os.environ.copy()
            process_environment.update(feature_sidecars["environment"])
            process_environment.update(deterministic_metadata.get("environment") or {})
            # An offline-replay task must never obtain a network route through
            # inherited proxy variables.  The launcher also blocks CCXT fetch,
            # but clearing the route makes the task contract explicit.
            if deterministic_metadata.get("required"):
                for key in (
                    "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY",
                    "http_proxy", "https_proxy", "all_proxy", "no_proxy",
                ):
                    process_environment.pop(key, None)
        input_ready = bool(
            data_prepare.get("all_ready")
            and feature_sidecars.get("all_ready")
            and deterministic_metadata.get("all_ready")
        )
        if cost_producer:
            input_ready = input_ready and deterministic_metadata.get("required") is True and not freqai_profile.get("enabled")
        export_filename = f"backtest-result-{re.sub(r'[^A-Za-z0-9_.-]+', '_', task_id)}.zip"
        if cost_producer:
            export_filename = "backtest-result-" + cost.sha(
                (task_id + cost_producer["context"][0]).encode())[:24] + ".zip"
        cache_policy_raw = str(
            params.get("backtest_cache_policy")
            or params.get("cache_policy")
            or params.get("cache")
            or "none"
        ).lower()
        cache_policy = cache_policy_raw
        cache_note = ""
        if cache_policy not in {"none", "day", "week", "month"}:
            cache_note = f"invalid_cache_policy:{cache_policy_raw};fallback=none"
            cache_policy = "none"
        command_arguments = [
            "backtesting",
            "--config", str(config_path),
            "--userdir", str(layout["user_data_path"]),
            "--datadir", str(layout["data_path"]),
            "--strategy", strategy_name,
            "--strategy-path", str(layout["strategies_path"]),
            "--timeframe", timeframe,
            "--timerange", timerange,
            "--export", "trades",
            "--backtest-directory", str(run_dir),
            "--export-filename", export_filename,
            "--cache", cache_policy,
            "--pairs", *pairs,
        ]
        if freqai_profile.get("enabled") and freqai_profile.get("freqai_model"):
            command_arguments.extend(["--freqaimodel", str(freqai_profile.get("freqai_model"))])
        if freqai_profile.get("enabled") and params.get("freqai_model_path"):
            command_arguments.extend(["--freqaimodel-path", str(params.get("freqai_model_path"))])
        if initial_balance is not None:
            command_arguments.extend(["--dry-run-wallet", str(initial_balance)])
        if params.get("fee") is not None:
            command_arguments.extend(["--fee", str(params.get("fee"))])
        if params.get("stake_amount") is not None:
            command_arguments.extend(["--stake-amount", str(params.get("stake_amount"))])
        if params.get("max_open_trades") is not None:
            command_arguments.extend(["--max-open-trades", str(params.get("max_open_trades"))])
        if input_ready:
            if cost_producer:
                command = self._freqtrade_execution_command(
                    layout, deterministic_metadata, *command_arguments, cost_producer=cost_producer)
                backtest = cost.run_producer(self, cost_producer, command, {
                    **(feature_sidecars.get("environment") or {}),
                    **(deterministic_metadata.get("environment") or {}),
                })
            else:
                command = self._freqtrade_execution_command(
                    layout, deterministic_metadata, *command_arguments
                )
                backtest = self._run_process(
                    command,
                    cwd=layout["repo_dir"],
                    timeout=int(params.get("timeout_seconds", 1800)),
                    env=process_environment,
                )
        else:
            # Preserve the preflight result as evidence and do not construct a
            # runnable Freqtrade command that could be mistaken for execution.
            command = ["not_executed", "input_preflight_blocked"]
            ts = now_iso()
            preflight_reason = (
                "research_input_artifact_invalid"
                if artifact_prepare.get("requested") and not artifact_prepare.get("ok")
                else "feature_sidecar_not_ready"
                if not feature_sidecars.get("all_ready")
                else "deterministic_validator_metadata_not_ready"
                if not deterministic_metadata.get("all_ready")
                else "requested_timerange_not_covered"
            )
            backtest = {
                "command": " ".join(command),
                "cwd": str(layout["repo_dir"]),
                "started_at": ts,
                "finished_at": ts,
                "returncode": 2,
                "stdout": "",
                "stderr": (
                    "Input preflight failed: "
                    f"{preflight_reason} (quant_fabric_window_precheck)."
                ),
                "timeout": False,
                "preflight_blocked": True,
                "preflight_reason": preflight_reason,
            }
        result_file = self._latest_backtest_result_file(
            run_dir,
            fallback_root=layout["backtest_results_path"],
            started_at=backtest.get("started_at"),
            stdout=backtest.get("stdout", ""),
            stderr=backtest.get("stderr", ""),
            export_filename=run_dir / export_filename,
        )
        export_diagnostics = self._backtest_export_diagnostics(
            run_dir,
            fallback_root=layout["backtest_results_path"],
            started_at=backtest.get("started_at"),
            stdout=backtest.get("stdout", ""),
            stderr=backtest.get("stderr", ""),
            export_filename=run_dir / export_filename,
        )
        structured = {}
        parse_error = ""
        native_snapshot = None
        native_parse_diagnostic = {}
        native_parse_stage = "capture_export"
        if result_file:
            try:
                if native_required:
                    from qf_native_execution_artifact import capture_export_sources, sha
                    from qf_research_cashflow import load_export_bytes
                    native_snapshot = capture_export_sources(result_file, run_dir, strategy_name)
                    native_parse_stage = "parse_export_json"
                    export_data = load_export_bytes(native_snapshot["stats"])
                else:
                    export_data = self._load_backtest_export_json(
                        result_file, require_trade_cashflows=bool(params.get("require_trade_cashflows"))
                    )
                native_parse_stage = "extract_metrics"
                if cost_producer:
                    observed, _, _ = cost.produced_runtime(cost_producer, native_snapshot, backtest)
                    structured = self._extract_backtest_metrics(
                        export_data, strategy_name, pair, timeframe, timerange, None, backtest,
                        cost_producer["params"], observed_cost_runtime=observed)
                else:
                    structured = self._extract_backtest_metrics(export_data, strategy_name, pair, timeframe, timerange, None if native_required else result_file, backtest, params)
                if native_required:
                    native_parse_stage = "hash_export"
                    structured["export_file_hash"] = sha(native_snapshot["archive"])
            except Exception as exc:
                if native_required:
                    from qf_native_execution_artifact import SourceError
                    parse_error = str(exc) if isinstance(exc, SourceError) else "native_export_parse_failed"
                    native_parse_diagnostic = self._native_export_error_observation(exc, native_parse_stage)
                else:
                    parse_error = str(exc)
        else:
            parse_error = "no_backtest_export_file_found"
        if params.get("require_trade_cashflows") and not structured:
            from qf_research_cashflow import failed_cashflow_evidence
            structured = {"trade_cashflow_evidence": failed_cashflow_evidence()}
        failure_reason = self._classify_backtest_failure(backtest, parse_error, export_diagnostics)
        if not input_ready:
            failure_reason = (
                "feature_sidecar_not_ready"
                if not feature_sidecars.get("all_ready")
                else "deterministic_validator_metadata_not_ready"
                if not deterministic_metadata.get("all_ready")
                else "no_data_found"
            )
        metadata_runtime_audit = {}
        native_audit_raw = None
        metadata_runtime_ok = not deterministic_metadata.get("required")
        if deterministic_metadata.get("required"):
            audit_path = Path(str(deterministic_metadata.get("runtime_audit_path") or ""))
            try:
                if native_required:
                    from qf_native_execution_artifact import AUDIT_KEYS, AUDIT_LIMIT, json_object, need, read_bounded
                    _, _, expected_audit = self._metadata_compact_workspace(
                        layout, run_dir, deterministic_metadata.get("bundle_sha256"),
                        deterministic_metadata.get("execution_contract_sha256"))
                    need(audit_path.absolute() == expected_audit.absolute(), "native_runtime_audit_path_binding")
                    native_audit_raw = read_bounded(expected_audit, AUDIT_LIMIT, "native_runtime_audit")
                    native_audit = json_object(native_audit_raw)
                    need(set(native_audit) <= AUDIT_KEYS, "native_runtime_audit_field_scope")
                    metadata_runtime_audit = native_audit
                else:
                    metadata_runtime_audit = json.loads(
                        audit_path.read_text(encoding="utf-8")
                    ) if audit_path.is_file() else {}
            except Exception as exc:
                metadata_runtime_audit = {"parse_error": "native_runtime_audit_unavailable" if native_required else str(exc)[:240]}
            metadata_runtime_ok = bool(
                metadata_runtime_audit.get("status") == "installed"
                and metadata_runtime_audit.get("bundle_sha256")
                == deterministic_metadata.get("bundle_sha256")
                and metadata_runtime_audit.get("contract_sha256")
                == deterministic_metadata.get("execution_contract_sha256")
                and metadata_runtime_audit.get("network_block")
                == "ccxt_sync_and_async_fetch_for_binanceusdm"
            )
            if not metadata_runtime_ok and not failure_reason:
                failure_reason = "deterministic_validator_metadata_runtime_audit_missing_or_invalid"
        checks = self._base_freqtrade_checks(layout)
        status_ok = backtest.get("returncode") == 0 and bool(structured) and metadata_runtime_ok and checks["no_exchange_key_confirmed"] and checks["no_dry_run_process"] and checks["no_live_process"] and checks["no_trade_process"]
        if params.get("require_trade_cashflows"):
            cashflow_report = structured.get("trade_cashflow_evidence") or {}
            cashflow_ok = (
                params.get("require_trade_cashflows") is True
                and cashflow_report.get("status") == "VALID"
                and cashflow_report.get("valid") is True
                and cashflow_report.get("complete") is True
            )
            status_ok = status_ok and cashflow_ok
            if not cashflow_ok and not failure_reason:
                failure_reason = "required_trade_cashflow_evidence_invalid"
        if cost_producer:
            return cost.finalize_producer(self, cost_producer, native_snapshot, native_audit_raw,
                                          structured, backtest, status_ok and input_ready, failure_reason)
        if native_required:
            try:
                native_result = self._native_execution_conformance(
                    task_id, params, native_snapshot, native_audit_raw, structured, backtest)
            except Exception as exc:
                from qf_native_execution_artifact import SCHEMA, SourceError
                native_result = {"schema_version": SCHEMA, "requested": True,
                    "source_error": str(exc) if isinstance(exc, SourceError) else "native_execution_check_failed"}
            structured["native_execution_conformance"] = native_result
            native_checks = (native_result.get("report") or {}).get("checks") or {}
            native_ok = bool(native_checks) and all(item.get("quality") == "MATCH" for item in native_checks.values())
            native_ok = native_ok and native_result.get("source_capsule_receipt_present") is True
            status_ok = status_ok and native_ok
            if not native_ok and not failure_reason:
                failure_reason = "native_execution_contract_unproven_or_mismatch"
        if status_ok:
            failure_reason = ""
        decision = self._decision_from_structured_backtest(structured, params) if structured else {
            "promote_candidate": False,
            "demote_candidate": False,
            "eliminate_candidate": False,
            "needs_more_sample": True,
            "needs_parameter_test": False,
            "needs_pair_expansion": False,
            "needs_timeframe_expansion": False,
            "cost_failure_reason": "",
            "no_signal_evidence": False,
            "dry_run_candidate": False,
            "live_small_candidate": False,
            "next_experiment": "repair structured backtest export parser or upstream data/config gap",
            "decision_reason": failure_reason or parse_error or "backtest_failed",
        }
        result_status = "success" if status_ok else ("partial" if backtest.get("returncode") == 0 else "failed")
        evidence = {
            "status_ok": status_ok,
            "result_status": result_status,
            "strategy_path": str(strategy_path),
            "strategy_class": strategy_name,
            "strategy_precheck": strategy_precheck,
            "strategy_existed_before": strategy_existed,
            "pairs": pairs,
            "data_pairs": data_prepare.get("data_pairs") or pairs,
            "pair": pair,
            "timeframe": timeframe,
            "timerange": timerange,
            "config_path": str(config_path),
            "config_effective_summary": {
                "exchange_name": (config_effective.get("exchange") or {}).get("name", ""),
                "trading_mode": config_effective.get("trading_mode", ""),
                "margin_mode": config_effective.get("margin_mode", ""),
                "pair_whitelist": (config_effective.get("exchange") or {}).get("pair_whitelist", []),
                "dataformat_ohlcv": config_effective.get("dataformat_ohlcv", ""),
                "dataformat_trades": config_effective.get("dataformat_trades", ""),
                "freqai_enabled": bool((config_effective.get("freqai") or {}).get("enabled")),
                "freqai_identifier": (config_effective.get("freqai") or {}).get("identifier", ""),
            },
            "freqai_backtest": bool(freqai_profile.get("enabled")),
            "freqai_profile": {
                "enabled": bool(freqai_profile.get("enabled")),
                "reasons": freqai_profile.get("reasons", []),
                "freqai_model": freqai_profile.get("freqai_model", ""),
                "config_path": str(freqai_profile.get("config_path") or ""),
                "config_selected_reason": freqai_profile.get("config_selected_reason", ""),
                "config_exists": bool(freqai_profile.get("config_exists")),
                "config_candidates": freqai_profile.get("config_candidates", []),
                "freqaimodel_injected": bool(freqai_profile.get("enabled") and freqai_profile.get("freqai_model")),
            },
            "market_type": market_type,
            "backtest_results_dir": str(run_dir),
            "backtest_result_file": str(result_file) if result_file else "",
            "export_dir": str(run_dir),
            "export_diagnostics": export_diagnostics,
            "available_files": export_diagnostics.get("run_dir_files", []),
            "glob_pattern": export_diagnostics.get("glob_pattern", []),
            "backtest_command": backtest,
            "cache_policy": cache_policy,
            "cache_note": cache_note,
            "cache_control": {
                "cache_policy": cache_policy,
                "requested_cache_policy": cache_policy_raw,
                "note": cache_note,
                "freqtrade_cache_argv": ["--cache", cache_policy],
            },
            "data_prepare": data_prepare,
            "research_input_artifact": artifact_prepare,
            "external_fetch_allowed": not bool(artifact_prepare.get("requested")),
            "no_stale_or_future_fill": True,
            "feature_sidecar_preparation": feature_sidecars,
            "feature_sidecar_consumption_proof": {
                "required": bool(feature_sidecars.get("required")),
                "environment_injected": bool(
                    (feature_sidecars.get("environment") or {}).get(
                        "QF_RESEARCH_FEATURE_SIDECAR"
                    )
                ),
                "successful_backtest_proves_strategy_path_consumed": bool(
                    status_ok and feature_sidecars.get("required")
                ),
                "contract_sha256": feature_sidecars.get("contract_sha256"),
                "canonical_rows_sha256": feature_sidecars.get(
                    "canonical_rows_sha256"
                ),
            },
            "deterministic_validator_metadata": {
                "required": bool(deterministic_metadata.get("required")),
                "prepared": bool(deterministic_metadata.get("all_ready")),
                "runtime_audit_valid": metadata_runtime_ok,
                "bundle_sha256": deterministic_metadata.get("bundle_sha256"),
                "execution_contract_sha256": deterministic_metadata.get(
                    "execution_contract_sha256"
                ),
                "raw_exchange_info_sha256": deterministic_metadata.get(
                    "raw_exchange_info_sha256"
                ),
                "semantic_class": deterministic_metadata.get(
                    "metadata_semantic_class"
                ),
                "execution_assumption_semantic_class": deterministic_metadata.get(
                    "execution_assumption_semantic_class"
                ),
                "historical_truth": False if deterministic_metadata.get("required") else None,
                "network_mode": deterministic_metadata.get("network_mode"),
                "required_symbols": deterministic_metadata.get("required_symbols") or [],
                "launcher_sha256": deterministic_metadata.get("launcher_sha256"),
                "support_sha256": deterministic_metadata.get("support_sha256"),
                "preflight_failure_class": (
                    "deterministic_validator_metadata_preflight_failed"
                    if deterministic_metadata.get("required")
                    and not deterministic_metadata.get("all_ready")
                    else ""
                ),
                "error_observation_schema_version": (
                    deterministic_metadata.get("failure_observation_schema_version")
                    or "deterministic_validator_metadata_failure_observation_v1"
                ),
                "materialization_stage": deterministic_metadata.get(
                    "materialization_stage"
                ),
                "materialization_substage": deterministic_metadata.get(
                    "materialization_substage"
                ),
                "error_observations": self._safe_deterministic_metadata_error_observations(
                    deterministic_metadata.get("errors") or []
                ),
                "error_codes": self._safe_deterministic_metadata_error_codes(
                    deterministic_metadata.get("errors") or []
                ),
                "error_count": len(deterministic_metadata.get("errors") or []),
                "runtime_audit": metadata_runtime_audit,
                "successful_backtest_proves_offline_startup": bool(
                    status_ok and deterministic_metadata.get("required")
                ),
            },
            "input_dataset_manifest": input_dataset_manifest,
            "input_dataset_sha256": input_dataset_manifest.get(
                "input_dataset_sha256"
            ),
            "structured_backtest_result": structured,
            "promotion_decision": decision,
            "parameter_set": parameter_set or params.get("parameter_set") or {},
            "parse_error": parse_error,
            "native_export_parse_diagnostic": native_parse_diagnostic,
            "failure_reason": failure_reason,
            "parser_stage": export_diagnostics.get("parser_stage", ""),
            "is_freqai": bool(freqai_profile.get("enabled")),
            "freqai_identifier": (config_effective.get("freqai") or {}).get("identifier", ""),
            "purpose": "structured strategy-money-loop evidence; profitability/cost/signal quality can be evaluated",
            **checks,
            "no_trading_started": True,
        }
        if structured:
            structured["input_dataset_sha256"] = input_dataset_manifest.get(
                "input_dataset_sha256"
            )
            structured["feature_sidecar_consumption_proof"] = evidence[
                "feature_sidecar_consumption_proof"
            ]
        evidence["ephemeral_artifact_cleanup"] = self._cleanup_ephemeral_strategy_artifact(
            strategy_path, layout, params
        )
        return evidence


    def _looks_like_config_file_deploy(self, params):
        target = str(params.get("file_path") or params.get("config_path") or params.get("target_path") or "")
        package_type = str(params.get("package_type") or params.get("deploy_type") or "").lower()
        has_config_content = any(params.get(k) is not None for k in (
            "config_content", "config_content_base64", "config_file_content", "config_file_base64",
            "file_content", "file_content_base64", "content", "content_base64"
        ))
        return bool(has_config_content and (target.lower().endswith(".json") or "config" in package_type))

    def _decode_config_file_payload(self, params):
        content_obj = None
        source_type = ""
        for key in ("config_content", "config_file_content", "file_content", "content"):
            if params.get(key) is not None:
                content_obj = params.get(key)
                source_type = key
                break
        if content_obj is not None:
            if isinstance(content_obj, (dict, list)):
                raw = json.dumps(content_obj, ensure_ascii=False, indent=2).encode("utf-8")
            else:
                raw = str(content_obj).encode("utf-8")
            return raw if raw.endswith(b"\n") else raw + b"\n", source_type

        for key in ("config_content_base64", "config_file_base64", "file_content_base64", "content_base64"):
            if params.get(key):
                raw = base64.b64decode(str(params.get(key)).encode("utf-8"), validate=True)
                return raw if raw.endswith(b"\n") else raw + b"\n", key
        raise RuntimeError("missing_config_file_content")

    def _config_hash(self, path):
        path = Path(path)
        if not path.exists():
            return ""
        return hashlib.sha256(path.read_bytes()).hexdigest()

    def _deep_merge_config_payload(self, base, patch):
        if not isinstance(base, dict) or not isinstance(patch, dict):
            return patch
        merged = dict(base)
        for key, value in patch.items():
            if isinstance(value, dict) and isinstance(merged.get(key), dict):
                merged[key] = self._deep_merge_config_payload(merged[key], value)
            else:
                merged[key] = value
        return merged

    def _validate_freqai_futures_config_payload(self, data, params):
        expected_pair = params.get("expected_pair") or params.get("pair") or "BNB/USDT:USDT"
        expected_exchange = str(params.get("expected_exchange") or "binanceusdm").lower()
        expected_mode = str(params.get("expected_trading_mode") or "futures").lower()
        expected_margin = str(params.get("expected_margin_mode") or "isolated").lower()
        min_jwt_len = int(params.get("min_jwt_secret_len", 32))
        issues = []

        api_server = data.get("api_server") if isinstance(data.get("api_server"), dict) else {}
        jwt = str(api_server.get("jwt_secret_key") or "")
        if len(jwt) < min_jwt_len:
            issues.append(f"api_server.jwt_secret_key length {len(jwt)} < {min_jwt_len}")

        exchange = data.get("exchange")
        if isinstance(exchange, dict):
            exchange_name = str(exchange.get("name") or exchange.get("exchange") or "").lower()
            pair_whitelist = exchange.get("pair_whitelist") or data.get("pair_whitelist") or []
        else:
            exchange_name = str(exchange or "").lower()
            pair_whitelist = data.get("pair_whitelist") or []
        if exchange_name != expected_exchange:
            issues.append(f"exchange.name {exchange_name!r} != {expected_exchange!r}")

        trading_mode = str(data.get("trading_mode") or "").lower()
        if trading_mode != expected_mode:
            issues.append(f"trading_mode {trading_mode!r} != {expected_mode!r}")

        margin_mode = str(data.get("margin_mode") or "").lower()
        if margin_mode != expected_margin:
            issues.append(f"margin_mode {margin_mode!r} != {expected_margin!r}")

        if expected_pair and expected_pair not in pair_whitelist:
            issues.append(f"pair_whitelist missing {expected_pair}")

        stake_currency = str(data.get("stake_currency") or "").upper()
        if stake_currency and stake_currency != "USDT":
            issues.append(f"stake_currency {stake_currency!r} != 'USDT'")

        if data.get("dry_run") is False and not params.get("allow_dry_run_false"):
            issues.append("dry_run=false is not allowed by config_file_deploy")

        return {
            "validation_ok": not issues,
            "issues": issues,
            "jwt_secret_key_len": len(jwt),
            "exchange_name": exchange_name,
            "trading_mode": trading_mode,
            "margin_mode": margin_mode,
            "pair_whitelist": pair_whitelist,
            "expected_pair": expected_pair,
            "expected_exchange": expected_exchange,
        }

    def _execute_config_file_deploy(self, task_id, params):
        layout = self._freqtrade_layout(params)
        target_raw = params.get("file_path") or params.get("config_path") or params.get("target_path")
        evidence = {
            "status_ok": False,
            "result_status": "failed",
            "capability": "config_file_deploy_v1123_14",
            "target_path": str(target_raw or ""),
            "backup_created": False,
            "no_trading_started": True,
            "live_forbidden": True,
            "deploy_kind": "config_file_deploy",
        }
        try:
            if not target_raw:
                raise RuntimeError("missing_file_path")
            target = Path(str(target_raw))
            if not str(target).lower().endswith(".json") and not params.get("allow_non_json"):
                raise RuntimeError("config_file_deploy_refuses_non_json_target")

            raw, source_type = self._decode_config_file_payload(params)
            parsed = json.loads(raw.decode("utf-8"))
            merge_existing = bool(params.get("merge_existing") or params.get("patch_mode"))
            if merge_existing and Path(str(target_raw)).exists():
                existing = json.loads(Path(str(target_raw)).read_text(encoding="utf-8"))
                parsed = self._deep_merge_config_payload(existing, parsed)
                raw = json.dumps(parsed, ensure_ascii=False, indent=2).encode("utf-8") + b"\n"
            validation = self._validate_freqai_futures_config_payload(parsed, params)
            if not validation.get("validation_ok") and not params.get("allow_validation_warnings"):
                evidence.update({"source_type": source_type, "schema_preflight": validation, "failure_reason": "schema_preflight_failed"})
                return self._finalize_light_evidence(task_id, "config_file_deploy", evidence)

            target.parent.mkdir(parents=True, exist_ok=True)
            before_exists = target.exists()
            before_sha = self._config_hash(target)
            backup_path = ""
            if before_exists and params.get("backup", True):
                suffix = params.get("backup_suffix") or datetime.now(timezone.utc).strftime("backup_%Y%m%dT%H%M%SZ")
                backup = target.with_name(f"{target.name}.{suffix}")
                shutil.copy2(target, backup)
                backup_path = str(backup)

            tmp = target.with_name(f"{target.name}.tmp.{os.getpid()}")
            tmp.write_bytes(raw)
            written = json.loads(tmp.read_text(encoding="utf-8"))
            post_validation = self._validate_freqai_futures_config_payload(written, params)
            if not post_validation.get("validation_ok") and not params.get("allow_validation_warnings"):
                try:
                    tmp.unlink()
                except Exception:
                    pass
                evidence.update({"source_type": source_type, "schema_preflight": post_validation, "failure_reason": "post_write_preflight_failed", "backup_path": backup_path})
                return self._finalize_light_evidence(task_id, "config_file_deploy", evidence)
            os.replace(tmp, target)
            after_sha = self._config_hash(target)

            preflight = {}
            if params.get("preflight_list_strategies"):
                cmd = self._list_strategies_command(
                    layout,
                    "--config", str(target),
                    "--userdir", str(layout["user_data_path"]),
                    "--strategy-path", str(layout["strategies_path"]),
                )
                if params.get("freqai_model"):
                    cmd.extend(["--freqaimodel", str(params.get("freqai_model"))])
                preflight = self._run_process(cmd, cwd=layout["repo_dir"], timeout=int(params.get("preflight_timeout_seconds", 180)))

            status_ok = bool(after_sha and after_sha != before_sha and post_validation.get("validation_ok"))
            if preflight:
                status_ok = status_ok and preflight.get("returncode") == 0
            evidence.update({
                "status_ok": status_ok,
                "result_status": "success" if status_ok else "partial",
                "source_type": source_type,
                "merge_existing": bool(params.get("merge_existing") or params.get("patch_mode")),
                "target_path": str(target),
                "backup_created": bool(backup_path),
                "backup_path": backup_path,
                "sha256_before": before_sha,
                "sha256_after": after_sha,
                "size_bytes": len(raw),
                "schema_preflight": post_validation,
                "freqtrade_preflight": {
                    "enabled": bool(preflight),
                    "returncode": preflight.get("returncode"),
                    "stdout_tail": (preflight.get("stdout") or "")[-1200:],
                    "stderr_tail": (preflight.get("stderr") or "")[-1200:],
                },
                "rollback_instruction": f"copy backup_path over target_path" if backup_path else "no previous file backup created",
                "next_action": "dispatch FreqAI BNB/USDT:USDT futures backtest after L02 evidence confirms config preflight",
                "failure_reason": "" if status_ok else "config_deployed_with_preflight_warning_or_no_hash_change",
            })
        except Exception as exc:
            evidence.update({"failure_reason": str(exc), "traceback_tail": traceback.format_exc()[-2000:]})
        return self._finalize_light_evidence(task_id, "config_file_deploy", evidence)

    def _execute_download_package(self, task_id, params):
        layout = self._freqtrade_layout(params)
        self._ensure_freqtrade_dirs(layout)
        package_type = str(params.get("package_type") or params.get("deploy_type") or "strategy").lower()
        strategy_class = self._safe_identifier(
            params.get("strategy_class") or params.get("class_name") or params.get("strategy") or "QuantFabricStrategy",
            "QuantFabricStrategy",
        )
        deploy = {}
        list_result = {}
        class_found = False
        status_ok = False
        failure_reason = ""

        try:
            if package_type in {"strategy", "strategy_file", "freqtrade_strategy"} or any(
                params.get(key) for key in ("strategy_file_content", "strategy_file_base64", "strategy_file_content_base64", "strategy_file_url", "strategy_url")
            ):
                deploy = self._deploy_strategy_payload_file(layout, params, strategy_class) or {}
                if not deploy:
                    raise RuntimeError("missing_strategy_payload")
                target = Path(deploy.get("target_path", ""))
                class_found = bool(target.exists() and self._strategy_file_contains_class(target, strategy_class))
                list_cmd = self._list_strategies_command(
                    layout,
                    "--userdir", str(layout["user_data_path"]),
                    "--strategy-path", str(layout["strategies_path"]),
                )
                list_result = self._run_process(list_cmd, cwd=layout["repo_dir"], timeout=120)
                status_ok = bool(
                    deploy.get("sha256_ok", True)
                    and class_found
                    and self._strategy_is_listed(list_result, strategy_class)
                )
            else:
                raise RuntimeError(f"unsupported_package_type:{package_type}")
        except Exception as exc:
            failure_reason = str(exc)

        checks = self._base_freqtrade_checks(layout)
        status_ok = bool(status_ok and checks["no_exchange_key_confirmed"] and checks["no_dry_run_process"] and checks["no_live_process"] and checks["no_trade_process"])
        result_status = "success" if status_ok else "failed"
        evidence = {
            "status_ok": status_ok,
            "result_status": result_status,
            "package_type": package_type,
            "strategy_class": strategy_class,
            "deploy": deploy,
            "class_found_in_file": class_found,
            "list_strategies_returncode": list_result.get("returncode"),
            "list_strategies_detected_class": self._strategy_is_listed(list_result, strategy_class),
            "list_strategies_output_mode": "one_column_exact_class_names",
            "list_strategies_stdout_tail": (list_result.get("stdout") or "")[-1200:],
            "list_strategies_stderr_tail": (list_result.get("stderr") or "")[-1200:],
            "failure_reason": failure_reason,
            "next_action": "" if status_ok else "fix strategy payload/class name/hash before backtest",
            "purpose": "deploy custom Freqtrade strategy file into worker strategies directory with sha/class precheck",
            **checks,
            "no_trading_started": True,
        }
        return self._finalize_light_evidence(task_id, "download_package", evidence)

    def _cleanup_ephemeral_strategy_artifact(self, strategy_path, layout, params):
        result = {
            "requested": params.get("artifact_deploy_scope") == "ephemeral_research_only",
            "removed": False,
            "reason": "not_ephemeral",
        }
        if not result["requested"]:
            return result
        try:
            path = Path(strategy_path).resolve()
            root = Path(layout["strategies_path"]).resolve()
            path.relative_to(root)
            expected = str(params.get("strategy_file_sha256") or "").lower()
            actual = hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else ""
            result.update({"path": str(path), "expected_sha256": expected, "actual_sha256": actual})
            if not path.is_file():
                result["reason"] = "already_absent"
            elif not re.fullmatch(r"[0-9a-f]{64}", expected):
                result["reason"] = "missing_pinned_sha256"
            elif actual != expected:
                result["reason"] = "hash_drift_refuses_cleanup"
            else:
                path.unlink()
                result.update({"removed": True, "reason": "ephemeral_hash_pinned_artifact_removed"})
        except Exception as exc:
            result["reason"] = f"cleanup_error:{exc}"
        return result

    def _strategy_analysis_context(self, task_id, params):
        layout = self._freqtrade_layout(params)
        self._ensure_freqtrade_dirs(layout)
        strategy_name, strategy_path, precheck = self._resolve_backtest_strategy(layout, params)
        pairs = params.get("pairs") or [params.get("pair") or "BNB/USDT:USDT"]
        market_type = self._normalize_market_type(params, pairs)
        pairs = self._normalize_pairs_for_market(pairs, market_type)
        pair = pairs[0]
        timeframe = str(params.get("timeframe") or "1h")
        timerange = str(params.get("timerange") or "")
        config_path = self._write_public_freqtrade_config(layout, pairs, params)
        data_prepare = self._prepare_backtest_data(
            layout, pairs, timeframe, market_type, params
        )
        run_dir = (
            layout["backtest_results_path"]
            / "quant_fabric_research_validation"
            / re.sub(r"[^A-Za-z0-9_.-]+", "_", task_id)
        )
        run_dir.mkdir(parents=True, exist_ok=True)
        return {
            "layout": layout,
            "strategy_name": strategy_name,
            "strategy_path": strategy_path,
            "strategy_precheck": precheck,
            "pairs": pairs,
            "pair": pair,
            "market_type": market_type,
            "timeframe": timeframe,
            "timerange": timerange,
            "config_path": config_path,
            "data_prepare": data_prepare,
            "run_dir": run_dir,
        }

    def _run_process_full_capture(self, command, run_dir, stem, cwd=None, timeout=1800):
        started = now_iso()
        stdout = ""
        stderr = ""
        returncode = 1
        timed_out = False
        try:
            result = subprocess.run(
                command,
                cwd=str(cwd) if cwd else None,
                capture_output=True,
                text=True,
                timeout=timeout,
            )
            stdout = result.stdout or ""
            stderr = result.stderr or ""
            returncode = result.returncode
        except subprocess.TimeoutExpired as exc:
            timed_out = True
            returncode = 124
            stdout = exc.stdout if isinstance(exc.stdout, str) else ""
            stderr = exc.stderr if isinstance(exc.stderr, str) else ""
        except Exception as exc:
            stderr = str(exc)
        stdout_path = Path(run_dir) / f"{stem}.stdout.log"
        stderr_path = Path(run_dir) / f"{stem}.stderr.log"
        stdout_path.write_text(stdout, encoding="utf-8")
        stderr_path.write_text(stderr, encoding="utf-8")
        return {
            "command": " ".join(str(item) for item in command),
            "cwd": str(cwd) if cwd else None,
            "started_at": started,
            "finished_at": now_iso(),
            "returncode": returncode,
            "timeout": timed_out,
            "stdout_tail": stdout[-12000:],
            "stderr_tail": stderr[-12000:],
            "stdout_path": str(stdout_path),
            "stderr_path": str(stderr_path),
            "stdout_sha256": hashlib.sha256(stdout.encode("utf-8")).hexdigest(),
            "stderr_sha256": hashlib.sha256(stderr.encode("utf-8")).hexdigest(),
            "_stdout_full": stdout,
            "_stderr_full": stderr,
        }

    def _execute_freqtrade_bias_analysis(self, task_id, params):
        kind = str(params.get("analysis_kind") or "").strip().lower()
        if kind not in {"lookahead", "recursive"}:
            return self._finalize_light_evidence(task_id, "freqtrade_bias_analysis", {
                "status_ok": False,
                "result_status": "failed",
                "analysis_completed": False,
                "analysis_passed": False,
                "engineering_failure": True,
                "failure_reason": "analysis_kind_must_be_lookahead_or_recursive",
                "no_trading_started": True,
                "live_forbidden": True,
            })
        context = self._strategy_analysis_context(task_id, params)
        layout = context["layout"]
        base = self._freqtrade_command(
            layout,
            "lookahead-analysis" if kind == "lookahead" else "recursive-analysis",
            "--config", str(context["config_path"]),
            "--userdir", str(layout["user_data_path"]),
            "--datadir", str(layout["data_path"]),
            "--strategy", context["strategy_name"],
            "--strategy-path", str(layout["strategies_path"]),
            "--timeframe", context["timeframe"],
            "--timerange", context["timerange"],
            "--pairs", *context["pairs"],
        )
        if params.get("fee") is not None and kind == "lookahead":
            base.extend(["--fee", str(params.get("fee"))])
        csv_path = Path(context["run_dir"]) / "lookahead-analysis.csv"
        if kind == "lookahead":
            base.extend([
                "--minimum-trade-amount", str(int(params.get("minimum_trade_amount") or 8)),
                "--targeted-trade-amount", str(int(params.get("targeted_trade_amount") or 20)),
                "--lookahead-analysis-exportfilename", str(csv_path),
            ])
        else:
            startup = params.get("startup_candles") or [120, 240, 480, 960]
            base.extend(["--startup-candle", *[str(int(value)) for value in startup]])
        if context["data_prepare"].get("all_ready"):
            process = self._run_process_full_capture(
                base,
                context["run_dir"],
                kind,
                cwd=layout["repo_dir"],
                timeout=int(params.get("timeout_seconds") or 1800),
            )
        else:
            process = {
                "returncode": 2,
                "timeout": False,
                "stdout_tail": "",
                "stderr_tail": "requested timerange is not covered by prepared OHLCV files",
                "_stdout_full": "",
                "_stderr_full": "",
            }
        analysis_completed = False
        analysis_passed = False
        classification = "ENGINEERING_FAILURE"
        details = {}
        if kind == "lookahead":
            rows = []
            if csv_path.is_file():
                try:
                    with csv_path.open(encoding="utf-8-sig", newline="") as handle:
                        rows = list(csv.DictReader(handle))
                except Exception as exc:
                    details["csv_parse_error"] = str(exc)
            def truthy(value):
                return str(value or "").strip().lower() in {"1", "true", "yes", "y"}
            has_bias = any(truthy(row.get("has_bias")) for row in rows)
            biased_entry = sum(int(float(row.get("biased_entry_signals") or 0)) for row in rows)
            biased_exit = sum(int(float(row.get("biased_exit_signals") or 0)) for row in rows)
            total_signals = sum(int(float(row.get("total_signals") or 0)) for row in rows)
            minimum_signals = int(params.get("minimum_trade_amount") or 8)
            analysis_completed = process.get("returncode") == 0 and bool(rows)
            enough_signals = total_signals >= minimum_signals
            analysis_passed = analysis_completed and enough_signals and not has_bias
            classification = (
                "NO_LOOKAHEAD_BIAS"
                if analysis_passed
                else "LOOKAHEAD_BIAS_DETECTED"
                if analysis_completed and has_bias
                else "INSUFFICIENT_SIGNALS"
                if analysis_completed
                else "ENGINEERING_FAILURE"
            )
            details.update({
                "has_bias": has_bias,
                "biased_entry_signals": biased_entry,
                "biased_exit_signals": biased_exit,
                "total_signals": total_signals,
                "minimum_signals": minimum_signals,
                "csv_path": str(csv_path),
                "csv_sha256": hashlib.sha256(csv_path.read_bytes()).hexdigest() if csv_path.is_file() else "",
                "rows": rows[:20],
            })
        else:
            stdout = process.get("_stdout_full") or ""
            table_lines = [line for line in stdout.splitlines() if "│" in line]
            variance_values = []
            for line in table_lines:
                variance_values.extend(
                    float(value) for value in re.findall(r"(?<![0-9.])([0-9]+(?:\.[0-9]+)?)%", line)
                )
            max_variance = max(variance_values) if variance_values else 0.0
            threshold = float(params.get("max_indicator_variance_pct") or 1.0)
            analysis_completed = process.get("returncode") == 0 and bool(table_lines)
            analysis_passed = analysis_completed and max_variance <= threshold
            classification = (
                "RECURSIVE_STABLE"
                if analysis_passed
                else "RECURSIVE_VARIANCE_EXCEEDED"
                if analysis_completed
                else "ENGINEERING_FAILURE"
            )
            details.update({
                "max_indicator_variance_pct": max_variance,
                "variance_threshold_pct": threshold,
                "variance_value_count": len(variance_values),
                "table_row_count": len(table_lines),
            })
        process.pop("_stdout_full", None)
        process.pop("_stderr_full", None)
        cleanup = self._cleanup_ephemeral_strategy_artifact(
            context["strategy_path"], layout, params
        )
        evidence = {
            "status_ok": analysis_completed,
            "result_status": "success" if analysis_completed else "failed",
            "candidate_id": params.get("candidate_id"),
            "candidate_stage": params.get("candidate_stage"),
            "analysis_kind": kind,
            "analysis_completed": analysis_completed,
            "analysis_passed": analysis_passed,
            "analysis_classification": classification,
            "engineering_failure": not analysis_completed,
            "failure_reason": "" if analysis_completed else "analysis_command_or_output_failed",
            "strategy_class": context["strategy_name"],
            "strategy_file_sha256": params.get("strategy_file_sha256"),
            "pair": context["pair"],
            "timeframe": context["timeframe"],
            "timerange": context["timerange"],
            "data_prepare": context["data_prepare"],
            "strategy_precheck": context["strategy_precheck"],
            "process": process,
            "ephemeral_artifact_cleanup": cleanup,
            **details,
            "research_only": True,
            "live_forbidden": True,
            "deploy_forbidden": True,
            "dry_run_forbidden": True,
            "no_trading_started": True,
        }
        return self._finalize_light_evidence(task_id, "freqtrade_bias_analysis", evidence)

    def _execute_freqtrade_walk_forward_validation(self, task_id, params):
        folds = params.get("walk_forward_folds") or []
        errors = []
        if not isinstance(folds, list) or not (2 <= len(folds) <= 6):
            errors.append("walk_forward_folds_must_be_list_2_to_6")
            folds = []
        parsed = []
        for index, fold in enumerate(folds):
            raw = str((fold or {}).get("timerange") or "")
            if not re.fullmatch(r"\d{8}-\d{8}", raw):
                errors.append(f"fold_{index}_timerange_invalid")
                continue
            left, right = raw.split("-", 1)
            if left >= right:
                errors.append(f"fold_{index}_timerange_reversed")
            parsed.append((left, right, fold))
        parsed.sort(key=lambda item: item[0])
        for previous, current in zip(parsed, parsed[1:]):
            if previous[1] > current[0]:
                errors.append("walk_forward_folds_overlap")
        oos = str(params.get("oos_timerange") or "")
        if re.fullmatch(r"\d{8}-\d{8}", oos):
            oos_start, oos_end = oos.split("-", 1)
            if any(left < oos_start or right > oos_end for left, right, _ in parsed):
                errors.append("walk_forward_fold_outside_oos_window")
        if errors:
            return self._finalize_light_evidence(task_id, "freqtrade_walk_forward_validation", {
                "status_ok": False,
                "result_status": "failed",
                "analysis_completed": False,
                "walk_forward_passed": False,
                "engineering_failure": True,
                "failure_reason": ",".join(sorted(set(errors))),
                "research_only": True,
                "live_forbidden": True,
                "no_trading_started": True,
            })
        fold_rows = []
        for left, right, fold in parsed:
            fold_id = str(fold.get("fold_id") or f"fold_{len(fold_rows)+1}")
            sub_params = dict(params)
            sub_params["timerange"] = f"{left}-{right}"
            sub_params["candidate_stage"] = "walk_forward_fold"
            sub = self._run_structured_backtest(
                f"{task_id}_{fold_id}", sub_params
            )
            structured = sub.get("structured_backtest_result") or {}
            trades = int(structured.get("total_trades") or 0)
            net = float(structured.get("profit_total_abs") or 0)
            pf = float(structured.get("profit_factor") or 0)
            command_ok = bool(sub.get("status_ok"))
            fold_passed = bool(command_ok and trades > 0 and net > 0 and pf >= 1.0)
            fold_rows.append({
                "fold_id": fold_id,
                "timerange": f"{left}-{right}",
                "command_ok": command_ok,
                "fold_passed": fold_passed,
                "total_trades": trades,
                "net_pnl": net,
                "profit_factor": pf,
                "max_drawdown": structured.get("max_drawdown"),
                "exit_reason_counts": structured.get("exit_reason_counts") or {},
                "failure_reason": sub.get("failure_reason") or "",
                "result_file": sub.get("backtest_result_file") or "",
                "ephemeral_artifact_cleanup": sub.get("ephemeral_artifact_cleanup") or {},
            })
        completed = sum(bool(row.get("command_ok")) for row in fold_rows)
        passing = sum(bool(row.get("fold_passed")) for row in fold_rows)
        aggregate_net = sum(float(row.get("net_pnl") or 0) for row in fold_rows)
        min_passing = int(params.get("walk_forward_min_passing_folds") or 2)
        analysis_completed = completed == len(fold_rows) and bool(fold_rows)
        walk_forward_passed = bool(
            analysis_completed and passing >= min_passing and aggregate_net > 0
        )
        evidence = {
            "status_ok": analysis_completed,
            "result_status": "success" if analysis_completed else "failed",
            "candidate_id": params.get("candidate_id"),
            "candidate_stage": params.get("candidate_stage"),
            "analysis_completed": analysis_completed,
            "analysis_passed": walk_forward_passed,
            "walk_forward_passed": walk_forward_passed,
            "analysis_classification": "FROZEN_WALK_FORWARD_PASS" if walk_forward_passed else "FROZEN_WALK_FORWARD_REJECT",
            "engineering_failure": not analysis_completed,
            "failure_reason": "" if analysis_completed else "one_or_more_fold_commands_failed",
            "completed_folds": completed,
            "passing_folds": passing,
            "total_folds": len(fold_rows),
            "minimum_passing_folds": min_passing,
            "aggregate_net_pnl": aggregate_net,
            "folds": fold_rows,
            "validation_semantics": "frozen_parameter_rolling_oos_diagnostic_not_independent_forward_evidence",
            "research_only": True,
            "live_forbidden": True,
            "deploy_forbidden": True,
            "dry_run_forbidden": True,
            "no_trading_started": True,
        }
        return self._finalize_light_evidence(
            task_id, "freqtrade_walk_forward_validation", evidence
        )

    def _original_export_recovery_claim(self, task_id, params, task):
        from qf_original_export_recovery import ORIGINAL, require
        require(isinstance(task_id, str) and bool(task_id)
                and task_id != ORIGINAL["task_id"], "recovery_new_task_required")
        context = getattr(self, "_current_claim_context", None)
        require(isinstance(task, dict) and isinstance(context, dict)
                and task.get("task_type") == "freqtrade_original_export_recovery"
                and task.get("task_id") == task_id and context.get("task_id") == task_id
                and self.config.get("current_task") == task_id
                and task.get("params") == params, "recovery_active_task_context_mismatch")
        for key in ("claim_id", "lease_token", "worker_generation"):
            value = context.get(key)
            require(isinstance(value, str) and bool(value.strip()) and task.get(key) == value,
                    "recovery_active_claim_context_mismatch")
        require(context["claim_id"] != ORIGINAL["claim_id"], "recovery_new_claim_required")
        custody = params.get("original_custody") if isinstance(params, dict) else None
        require(isinstance(custody, dict)
                and context["worker_generation"] == self._runtime_instance_id
                and context["worker_generation"] != custody.get("runtime_instance_id"),
                "recovery_current_generation_required")
        # Use the live claim context, never a durable-state fallback or caller pins.
        return {key: context[key] for key in ("task_id", "claim_id", "worker_generation")}

    @staticmethod
    def _original_export_recovery_upload_ok(upload):
        return bool(isinstance(upload, dict)
                    and upload.get("status") != "skipped_duplicate"
                    and upload.get("evidence_id") != "duplicate_local"
                    and upload.get("file_id") != "duplicate_local"
                    and (upload.get("file_id") or upload.get("evidence_id")
                         or upload.get("status") == "stored"))

    def _execute_freqtrade_original_export_recovery(self, task_id, params, task=None):
        if params.get('schema_version') == 'normal_run_source_recovery_request_v2':
            return self._execute_normal_run_source_recovery(task_id, params, task)
        from qf_original_export_recovery import recover_original_export, RecoveryError
        try:
            maintenance_claim = self._original_export_recovery_claim(task_id, params, task)
        except RecoveryError as exc:
            # An invalid maintenance envelope must not read or upload anything.
            return {"status": "failed", "task_id": task_id, "node_id": self.node_id,
                    "summary": exc.code, "evidence_count": 0,
                    "details": {"failure_reason": exc.code, "engine_started": False,
                                "economic_rerun": False, "recovery_read_started": False}}
        # Recovery callers cannot choose a filesystem root or an engine command.
        root = self._freqtrade_layout({})["backtest_results_path"]
        try:
            recovered = recover_original_export(params, root, self.node_id, self.work_dir)
            export_data = recovered.pop("export_data", None)
            export_raw = recovered.pop("original_export_raw", None)
            original_params = recovered.pop("original_params", None)
            if export_data is not None:
                structured = self._extract_backtest_metrics(
                    export_data, recovered["strategy"], original_params["pair"],
                    original_params["timeframe"], original_params["timerange"], None,
                    {"stdout": "", "stderr": ""}, original_params,
                )
                structured["export_file_hash"] = recovered["original_export_sha256"]
                recovered["structured_backtest_result"] = structured
                # Recovery succeeded as an engineering action even for a losing
                # or invalid accounting observation. It never changes that result.
                recovered["accounting_status"] = (structured.get("trade_cashflow_evidence") or {}).get("status", "UNKNOWN")
                recovered["accounting_recomputation"] = {
                    "worker_version": VERSION,
                    "mode": "v106_parser_only_no_current_engine_inspection",
                    "original_freqtrade_version": recovered["original_execution_audit"]["freqtrade_version"],
                    "original_version_source": "retained_offline_runtime_audit",
                    "native_export_version": recovered["original_execution_audit"]["native_export_version"],
                }
                suffix = Path(recovered["original_export_basename"]).suffix
                archive_path = self.evidence_dir / ("original_export_" + recovered["original_export_sha256"] + suffix)
                temporary = archive_path.with_name(archive_path.name + "." + uuid.uuid4().hex + ".partial")
                try:
                    with temporary.open("xb") as handle:
                        handle.write(export_raw)
                        handle.flush()
                        os.fsync(handle.fileno())
                    os.replace(temporary, archive_path)
                finally:
                    temporary.unlink(missing_ok=True)
                recovered["original_archive_upload"] = self.upload_evidence(
                    task_id, str(archive_path), "freqtrade_original_export_archive"
                )
            evidence = dict(recovered, status_ok=True, result_status="success")
            if export_data is not None:
                upload = recovered["original_archive_upload"]
                if not self._original_export_recovery_upload_ok(upload):
                    evidence.update(status_ok=False, result_status="partial",
                                    failure_reason="original_archive_current_claim_receipt_missing")
        except RecoveryError as exc:
            evidence = {"status_ok": False, "result_status": "failed",
                        "failure_reason": exc.code, "structured_backtest_result": {}}
            if exc.diagnostic is not None:
                evidence["recovery_diagnostic"] = exc.diagnostic
            if exc.diagnostic_inventory:
                evidence["diagnostic_inventory"] = exc.diagnostic_inventory
        evidence.update({
            "recovery_maintenance_claim": maintenance_claim,
            "recovery_worker_identity": self._local_package_identity(),
            "recovery_worker_source_sha256": self._runtime_source_hash,
            "recovery_runtime_instance_id": self._runtime_instance_id,
            "engine_started": False, "economic_rerun": False,
            "external_fetch_allowed": False, "no_trading_started": True,
            "backtest_command": {"command": "not_executed original_export_recovery"},
            "promotion_decision": {"promote_candidate": False, "demote_candidate": False,
                                   "eliminate_candidate": False, "dry_run_candidate": False,
                                   "live_small_candidate": False},
        })
        result = self._finalize_light_evidence(task_id, "freqtrade_original_export_recovery", evidence)
        if not self._original_export_recovery_upload_ok(result.get("upload")):
            if result["status"] == "success":
                result["status"] = "partial"
            evidence.update(status_ok=False, result_status=result["status"])
            if not evidence.get("failure_reason"):
                evidence["failure_reason"] = "recovery_evidence_current_claim_receipt_missing"
            result["summary"] = "freqtrade_original_export_recovery " + result["status"]
            self._safe_write_json(Path(result["evidence_file"]), evidence)
        return result

    def _execute_freqtrade_min_backtest(self, task_id, params):
        evidence = self._run_structured_backtest(task_id, params)
        if params.get("freqtrade_version") == "2026.9" and params.get("D_ft_child_export") == "typed-FT9-finite-backtesting-memory-r5":
            return dict(evidence, task_id=task_id, status=evidence["result_status"])
        from qf_freqtrade_cost_consumer import requested
        if requested(params):
            # Producer already stored both immutable originals through upload_evidence.
            # The permissive legacy finalizer is not a confirmation for this branch.
            return dict(evidence, task_id=task_id, status=evidence.get("result_status", "failed"))
        return self._finalize_light_evidence(task_id, "freqtrade_min_backtest", evidence)

    def _normalize_fee_sensitivity_samples(self, params):
        samples = params.get("samples")
        if samples is None and isinstance(params.get("fee_sensitivity"), dict):
            samples = params["fee_sensitivity"].get("samples")
        if samples is None and params.get("taker_fee") is not None and params.get("maker_fee") is not None:
            samples = [
                {"sample_id": "taker", "fee": params.get("taker_fee")},
                {"sample_id": "maker", "fee": params.get("maker_fee")},
            ]
        if not isinstance(samples, list) or not (2 <= len(samples) <= 8):
            raise RuntimeError("fee_sensitivity requires 2..8 samples")

        normalized = []
        identifiers = set()
        fees = set()
        allowed = {"sample_id", "label", "role", "fee"}
        for index, raw in enumerate(samples):
            if not isinstance(raw, dict):
                raise RuntimeError(f"fee_sensitivity sample[{index}] must be an object")
            unsupported = sorted(set(raw) - allowed)
            if unsupported:
                raise RuntimeError(
                    f"fee_sensitivity sample[{index}] changes non-fee fields: {unsupported}"
                )
            sample_id = self._safe_identifier(
                raw.get("sample_id") or raw.get("label") or raw.get("role") or f"fee_{index:02d}",
                f"fee_{index:02d}",
            )
            if sample_id in identifiers:
                raise RuntimeError(f"duplicate fee_sensitivity sample_id: {sample_id}")
            try:
                fee = float(raw.get("fee"))
            except (TypeError, ValueError):
                raise RuntimeError(f"fee_sensitivity sample[{index}] fee must be numeric")
            if not 0 < fee <= 0.01:
                raise RuntimeError(f"fee_sensitivity sample[{index}] fee out of safe range")
            identifiers.add(sample_id)
            fees.add(fee)
            normalized.append({
                "sample_id": sample_id,
                "label": str(raw.get("label") or raw.get("role") or sample_id),
                "fee": fee,
            })
        if len(fees) < 2:
            raise RuntimeError("fee_sensitivity samples must contain at least two distinct fees")
        return normalized

    def _fee_sensitivity_failure_summary(self, sample_results):
        counts = {}
        retryable = False
        retry_after_seconds = 0
        blocked_by = []
        for row in sample_results:
            reason = str(row.get("failure_reason") or "").strip() or "unknown"
            counts[reason] = counts.get(reason, 0) + 1
            if reason.startswith("exchange_") or reason in {
                "process_timeout",
                "returncode_nonzero",
            }:
                retryable = True
                retry_after_seconds = max(retry_after_seconds, 6 * 3600)
                blocked_by.append("worker_network_or_exchange_metadata")
            elif reason == "worker_path_junction_untrusted_mount":
                retryable = False
                blocked_by.append("worker_path_junction")
            elif reason in {"config_schema_error", "config_error"}:
                retryable = False
                blocked_by.append("worker_config_schema")
        failure_class = ""
        if counts:
            failure_class = sorted(
                counts.items(), key=lambda item: (item[1], item[0]), reverse=True
            )[0][0]
        if retryable and failure_class.startswith("exchange_"):
            next_action = (
                "cooldown fee-sensitivity retries; rerun only after worker network "
                "or exchange metadata probe passes"
            )
        elif failure_class == "worker_path_junction_untrusted_mount":
            next_action = (
                "run worker-side path junction cleanup / avoid untrusted hyperopts "
                "mount before retry"
            )
        elif failure_class:
            next_action = f"repair {failure_class} before retry"
        else:
            next_action = "no failure detected"
        return {
            "failure_class": failure_class,
            "failure_counts": counts,
            "retryable": bool(retryable),
            "retry_after_seconds": retry_after_seconds,
            "blocked_by": sorted(set(blocked_by)),
            "next_action": next_action,
        }

    def _execute_freqtrade_fee_sensitivity(self, task_id, params):
        gate = params.get("pre_emit_gate")
        lineage_id = str(params.get("baseline_lineage_id") or "")
        artifact_id = str(params.get("strategy_artifact_id") or "")
        if not isinstance(gate, dict) or gate.get("status") != "PASS":
            raise RuntimeError("fee_sensitivity requires pre_emit_gate.status=PASS")
        if not lineage_id or not artifact_id:
            raise RuntimeError("fee_sensitivity requires strategy_artifact_id and baseline_lineage_id")

        samples = self._normalize_fee_sensitivity_samples(params)
        expected_trades = int(params.get("baseline_total_trades") or 0)
        tolerance = float(params.get("baseline_trade_count_tolerance_ratio") or 0.10)
        results = []
        invariant = {
            "strategy": params.get("strategy") or params.get("strategy_class"),
            "pair": params.get("pair"),
            "timeframe": params.get("timeframe"),
            "timerange": params.get("timerange"),
        }

        for sample in samples:
            sample_params = dict(params)
            sample_params.pop("samples", None)
            sample_params.pop("fee_sensitivity", None)
            sample_params["fee"] = sample["fee"]
            sample_params.setdefault(
                "backtest_cache_policy",
                str(
                    params.get("fee_sensitivity_backtest_cache_policy")
                    or params.get("backtest_cache_policy")
                    or params.get("cache_policy")
                    or "none"
                ).lower(),
            )
            try:
                sample_params["timeout_seconds"] = int(
                    params.get("per_sample_timeout_seconds")
                    or params.get("timeout_seconds")
                    or 2700
                )
            except (TypeError, ValueError):
                sample_params["timeout_seconds"] = 2700
            sample_params["parameter_set_id"] = sample["sample_id"]
            sample_params["parameter_set"] = {
                "parameter_set_id": sample["sample_id"],
                "fee": sample["fee"],
                "single_variable": "fee",
            }
            sub = self._run_structured_backtest(
                f"{task_id}_{sample['sample_id']}",
                sample_params,
                strategy_name=invariant["strategy"],
                parameter_set=sample_params["parameter_set"],
            )
            structured = sub.get("structured_backtest_result") or {}
            command = (sub.get("backtest_command") or {}).get("command") or ""
            command_text = (
                command
                if isinstance(command, str)
                else " ".join(str(value) for value in command)
            )
            total_trades = int(structured.get("total_trades") or 0)
            stderr_tail = (sub.get("backtest_command") or {}).get("stderr_tail") or str((sub.get("backtest_command") or {}).get("stderr") or "")[-4000:]
            stdout_tail = (sub.get("backtest_command") or {}).get("stdout_tail") or str((sub.get("backtest_command") or {}).get("stdout") or "")[-4000:]
            classified_failure = self._classify_process_failure_text(
                stdout_tail,
                stderr_tail,
                (sub.get("backtest_command") or {}).get("returncode"),
            )
            if not classified_failure:
                classified_failure = sub.get("failure_reason") or ""
            required_fields = {
                "total_trades": structured.get("total_trades") is not None,
                "profit_total_abs": structured.get("profit_total_abs") is not None,
                "profit_factor": structured.get("profit_factor") is not None,
                "exit_reason_counts": isinstance(structured.get("exit_reason_counts"), dict),
                "fees": structured.get("fee_estimate") is not None
                or structured.get("total_fee") is not None,
            }
            trade_count_match = (
                expected_trades <= 0
                or abs(total_trades - expected_trades)
                <= max(1, int(round(expected_trades * tolerance)))
            )
            baseline_trade_count_drift = bool(expected_trades > 0 and not trade_count_match)
            export_ok = bool(
                sub.get("backtest_result_file")
                and (sub.get("export_diagnostics") or {}).get("parser_stage")
                not in {"glob_empty", "export_missing"}
            )
            fee_injected = "--fee" in command_text and str(sample["fee"]) in command_text
            command_returncode = (sub.get("backtest_command") or {}).get("returncode")
            structured_complete = bool(structured) and all(required_fields.values())
            safety_checks_ok = bool(
                sub.get("no_exchange_key_confirmed", True)
                and sub.get("no_live_process", True)
                and sub.get("no_trade_process", True)
            )
            handler_status_ok = bool(sub.get("status_ok"))
            completion_salvage_reason = ""
            if not handler_status_ok and export_ok and structured_complete and command_returncode == 0:
                completion_salvage_reason = "structured_export_complete_returncode0"
            elif not handler_status_ok and export_ok and structured_complete and command_returncode == 124:
                completion_salvage_reason = "structured_export_complete_timeout_salvaged"
            sample_ok = bool(
                (handler_status_ok or completion_salvage_reason)
                and safety_checks_ok
                and export_ok
                and fee_injected
                and structured_complete
            )
            sample_failure_reason = ""
            if not sample_ok:
                sample_failure_reason = classified_failure or "fee_sensitivity_sample_incomplete"
                if not export_ok:
                    sample_failure_reason = sample_failure_reason or "export_missing"
                elif not structured_complete:
                    sample_failure_reason = sample_failure_reason or "structured_fields_incomplete"
                elif not fee_injected:
                    sample_failure_reason = sample_failure_reason or "fee_argument_missing"
            results.append({
                "sample_id": sample["sample_id"],
                "label": sample["label"],
                "fee": sample["fee"],
                "status_ok": sample_ok,
                "handler_status_ok": handler_status_ok,
                "completion_salvage_reason": completion_salvage_reason,
                "safety_checks_ok": safety_checks_ok,
                "fee_argument_injected": fee_injected,
                "export_trades_requested": "--export trades" in command_text,
                "export_ok": export_ok,
                "backtest_result_file": sub.get("backtest_result_file") or "",
                "structured_backtest_result": structured,
                "field_completeness": required_fields,
                "baseline_trade_count_match": trade_count_match,
                "baseline_trade_count_drift": baseline_trade_count_drift,
                "failure_reason": sample_failure_reason,
                "raw_failure_reason": sub.get("failure_reason") or "",
                "parse_error": sub.get("parse_error") or "",
                "returncode": command_returncode,
                "backtest_command_timeout": bool((sub.get("backtest_command") or {}).get("timeout")),
                "cache_policy": sub.get("cache_policy") or "",
                "cache_control": sub.get("cache_control") or {},
                "command": command,
                "stdout_tail": stdout_tail,
                "stderr_tail": stderr_tail,
            })

        ranked = sorted(
            results,
            key=lambda row: (
                float((row.get("structured_backtest_result") or {}).get("profit_factor") or 0),
                float((row.get("structured_backtest_result") or {}).get("profit_total_abs") or -999999),
            ),
            reverse=True,
        )
        sample_trade_counts = [
            int((row.get("structured_backtest_result") or {}).get("total_trades") or 0)
            for row in results
            if (row.get("structured_backtest_result") or {}).get("total_trades") is not None
        ]
        cross_sample_trade_counts_match = bool(sample_trade_counts) and len(set(sample_trade_counts)) == 1
        all_baseline_trade_counts_match = (
            bool(results) and all(row.get("baseline_trade_count_match") for row in results)
        )
        fee_sensitivity_comparable = bool(results) and all(
            row.get("status_ok") for row in results
        ) and cross_sample_trade_counts_match
        non_ok_rows = [row for row in results if not row.get("status_ok")]
        failure_summary = self._fee_sensitivity_failure_summary(non_ok_rows)
        if results and all(row.get("status_ok") for row in results) and not cross_sample_trade_counts_match:
            failure_summary = {
                "failure_class": "cross_sample_trade_count_mismatch",
                "failure_counts": {"cross_sample_trade_count_mismatch": 1},
                "retryable": False,
                "retry_after_seconds": 0,
                "blocked_by": [],
                "next_action": "inspect_fee_sensitivity_sample_lineage",
            }
        result_status = (
            "success"
            if fee_sensitivity_comparable
            else "partial"
            if any((row.get("structured_backtest_result") or {}) for row in results)
            else "failed"
        )
        evidence = {
            "status_ok": fee_sensitivity_comparable,
            "result_status": result_status,
            "overall_status": result_status,
            "failure_reason": "" if result_status == "success" else failure_summary.get("failure_class", "fee_sensitivity_failed"),
            "failure_class": failure_summary.get("failure_class", ""),
            "failure_counts": failure_summary.get("failure_counts", {}),
            "retryable": failure_summary.get("retryable", False),
            "retry_after_seconds": failure_summary.get("retry_after_seconds", 0),
            "blocked_by": failure_summary.get("blocked_by", []),
            "next_action": "" if result_status == "success" else failure_summary.get("next_action", ""),
            "capability": "freqtrade_fee_sensitivity_v1123_30",
            "capability_version": "freqtrade_fee_sensitivity_v1123_30",
            "strategy_artifact_id": artifact_id,
            "baseline_lineage_id": lineage_id,
            "pre_emit_gate": gate,
            "single_variable": "fee",
            "handler_schema": "freqtrade_fee_sensitivity_v1123_29",
            "wall_clock_success_decoupled": True,
            "false_process_timeout_guard": True,
            "sample_trade_counts": sample_trade_counts,
            "cross_sample_trade_counts_match": cross_sample_trade_counts_match,
            "all_cross_sample_trade_counts_match": cross_sample_trade_counts_match,
            "all_baseline_trade_counts_match": all_baseline_trade_counts_match,
            "baseline_trade_count_warning": "" if all_baseline_trade_counts_match else "baseline_trade_count_drift_not_fee_sample_failure",
            "fee_sensitivity_comparable": fee_sensitivity_comparable,
            "cache_control_policy": "default_none_for_fee_sensitivity_correctness; task may request day/week/month explicitly",
            "invariant": invariant,
            "samples": results,
            "best_sample": ranked[0] if ranked else {},
            "sample_count": len(results),
            "all_exports_ok": all(row.get("export_ok") for row in results),
            "all_fields_complete": all(
                all((row.get("field_completeness") or {}).values()) for row in results
            ),
            "all_trade_counts_match": cross_sample_trade_counts_match,
            "all_baseline_trade_counts_match": all_baseline_trade_counts_match,
            "research_only": True,
            "live_forbidden": True,
            "deploy_forbidden": True,
            "dry_run_forbidden": True,
            "no_trading_started": True,
        }
        return self._finalize_light_evidence(
            task_id, "freqtrade_fee_sensitivity", evidence
        )

    def _execute_freqtrade_parameter_matrix(self, task_id, params):
        layout = self._freqtrade_layout(params)
        self._ensure_freqtrade_dirs(layout)
        pair = params.get("pair") or "BTC/USDT"
        base_timeframe = params.get("timeframe") or "5m"
        timerange = params.get("timerange") or self._recent_timerange(int(params.get("days", 14)))
        parameter_sets = params.get("parameter_sets") or [
            {"parameter_set_id": "baseline", "roi": {"0": 0.01}, "stoploss": -0.05, "sell_rsi": 65, "buy_rsi": 35, "timeframe": base_timeframe, "stake_amount": 100, "max_open_trades": 1, "fee": 0.001, "slippage_assumption": 0.0},
            {"parameter_set_id": "tight_roi", "roi": {"0": 0.003}, "stoploss": -0.02, "sell_rsi": 60, "buy_rsi": 40, "timeframe": base_timeframe, "stake_amount": 100, "max_open_trades": 1, "fee": 0.001, "slippage_assumption": 0.0005},
            {"parameter_set_id": "wide_hold", "roi": {"0": 0.02}, "stoploss": -0.08, "sell_rsi": 72, "buy_rsi": 35, "timeframe": base_timeframe, "stake_amount": 100, "max_open_trades": 2, "fee": 0.001, "slippage_assumption": 0.001},
        ]
        results = []
        for idx, pset in enumerate(parameter_sets):
            pset = dict(pset)
            parameter_set_id = pset.get("parameter_set_id") or f"pset_{idx:02d}"
            class_name = self._safe_identifier(f"QFMatrix_{parameter_set_id}_{pair}_{base_timeframe}", "QFMatrixStrategy")
            strategy_path, parameter_consumption_proof = self._write_parameter_strategy(
                layout, class_name, pset
            )
            sub_params = dict(params)
            sub_params.update(pset)
            sub_params.update({
                "pair": pair,
                "pairs": [pair],
                "timeframe": pset.get("timeframe", base_timeframe),
                "timerange": timerange,
                "strategy": class_name,
                "strategy_family_label": pset.get("strategy_family")
                or pset.get("entry_signal_mode", "ema_and_rsi"),
                "parameter_set": pset,
                "strategy_parameter_consumption_proof": parameter_consumption_proof,
                "timeout_seconds": int(params.get("per_backtest_timeout_seconds", 1800)),
            })
            sub_evidence = self._run_structured_backtest(f"{task_id}_{parameter_set_id}", sub_params, strategy_name=class_name, strategy_path=strategy_path, parameter_set=pset)
            results.append({
                "experiment_id": params.get("experiment_id") or task_id,
                "parameter_set_id": parameter_set_id,
                "pair": pair,
                "timeframe": sub_params["timeframe"],
                "strategy": class_name,
                "parameter_set": pset,
                "entry_filter_mode": pset.get(
                    "entry_signal_mode", "ema_and_rsi"
                ),
                "adx_threshold": pset.get("adx_threshold"),
                "informative_timeframes": pset.get(
                    "informative_timeframes"
                )
                or [],
                "regime_consensus": pset.get("regime_consensus"),
                "expected_evidence": ["structured_backtest_result", "promotion_decision", "no_trade_process"],
                "structured_backtest_result": sub_evidence.get("structured_backtest_result", {}),
                "data_prepare": sub_evidence.get("data_prepare", {}),
                "strategy_parameter_consumption_proof": parameter_consumption_proof,
                "promotion_decision": sub_evidence.get("promotion_decision", {}),
                "next_action": sub_evidence.get("promotion_decision", {}).get("next_experiment", ""),
                "status_ok": sub_evidence.get("status_ok", False),
                "result_status": sub_evidence.get("result_status", "failed"),
                "parse_error": sub_evidence.get("parse_error", ""),
                "failure_reason": sub_evidence.get("failure_reason", ""),
                "parser_stage": sub_evidence.get("parser_stage", ""),
                "backtest_command": sub_evidence.get("backtest_command", {}),
                "export_diagnostics": sub_evidence.get(
                    "export_diagnostics", {}
                ),
                "available_files": sub_evidence.get("available_files", []),
                "backtest_results_dir": sub_evidence.get(
                    "backtest_results_dir", ""
                ),
                "backtest_result_file": sub_evidence.get(
                    "backtest_result_file", ""
                ),
            })
        best = None
        for item in results:
            metric = item.get("structured_backtest_result", {}).get("profit_total_abs", -999999)
            if best is None or metric > best.get("structured_backtest_result", {}).get("profit_total_abs", -999999):
                best = item
        regime_probe_requested = bool(
            params.get("regime_adx_probe")
            or params.get("regime_fee_aware_probe")
        )
        successful_results = [
            item for item in results if item.get("structured_backtest_result")
        ]
        status_ok = bool(results) and (
            len(successful_results) == len(results)
            if regime_probe_requested
            else bool(successful_results)
        )
        signal_exit_by_variant = {}
        signal_exit_sources_by_variant = {}
        sell_rsi_by_variant = {}
        exit_mode_by_variant = {}
        entry_count_by_variant = {}
        entry_count_by_timeframe = {}
        buy_rsi_by_variant = {}
        entry_mode_by_variant = {}
        adx_threshold_by_variant = {}
        informative_timeframes_by_variant = {}
        regime_consensus_by_variant = {}
        data_ready_by_variant = {}
        for item in results:
            variant_id = str(item.get("parameter_set_id") or "")
            structured = item.get("structured_backtest_result") or {}
            reasons = structured.get("exit_reason_counts") or {}
            pset = item.get("parameter_set") or {}
            exit_mode = str(pset.get("exit_signal_mode", "rsi_only"))
            signal_sources = {}
            for reason, count in reasons.items():
                normalized = str(reason or "").strip().lower()
                if (
                    normalized in {"signal_exit", "exit_signal"}
                    or normalized.startswith(f"{exit_mode.lower()}_sell_rsi_")
                ):
                    signal_sources[str(reason)] = int(count or 0)
            signal_exit_by_variant[variant_id] = sum(signal_sources.values())
            signal_exit_sources_by_variant[variant_id] = signal_sources
            sell_rsi_by_variant[variant_id] = pset.get("sell_rsi")
            exit_mode_by_variant[variant_id] = exit_mode
            entry_count = (
                int(
                    structured.get("entry_count")
                    or structured.get("total_trades")
                    or 0
                )
                if structured
                else None
            )
            timeframe = str(item.get("timeframe") or base_timeframe)
            entry_count_by_variant[variant_id] = entry_count
            entry_count_by_timeframe.setdefault(timeframe, {})[variant_id] = entry_count
            buy_rsi_by_variant[variant_id] = pset.get("buy_rsi")
            entry_mode_by_variant[variant_id] = pset.get(
                "entry_signal_mode", "ema_and_rsi"
            )
            adx_threshold_by_variant[variant_id] = pset.get("adx_threshold")
            informative_timeframes_by_variant[variant_id] = pset.get(
                "informative_timeframes"
            ) or []
            regime_consensus_by_variant[variant_id] = pset.get(
                "regime_consensus"
            )
            data_ready_by_variant[variant_id] = bool(
                (item.get("data_prepare") or {}).get("all_ready")
            )
        signal_values = list(signal_exit_by_variant.values())
        signal_exit_variance = (
            max(signal_values) - min(signal_values) if signal_values else None
        )
        sell_values = {
            value for value in sell_rsi_by_variant.values() if value is not None
        }
        exit_modes = set(exit_mode_by_variant.values())
        parameter_effective = bool(
            signal_exit_variance is not None
            and signal_exit_variance > 0
            and (len(sell_values) > 1 or len(exit_modes) > 1)
        )
        parameter_effectiveness = {
            "probe_version": "strategy_parameter_effectiveness_v1",
            "parameter_effective": parameter_effective,
            "signal_exit_variance": signal_exit_variance,
            "signal_exit_by_variant": signal_exit_by_variant,
            "signal_exit_sources_by_variant": signal_exit_sources_by_variant,
            "sell_rsi_by_variant": sell_rsi_by_variant,
            "exit_signal_mode_by_variant": exit_mode_by_variant,
            "strategy_parameter_consumption_proof_count": sum(
                bool(item.get("strategy_parameter_consumption_proof"))
                for item in results
            ),
            "classification": (
                "PARAMETER_EFFECTIVE"
                if parameter_effective
                else "EXIT_SIGNAL_INVARIANT_REQUIRES_ESCALATION"
            ),
        }
        entry_variance_by_timeframe = {}
        for timeframe, values in entry_count_by_timeframe.items():
            valid_values = [
                value for value in values.values()
                if value is not None
            ]
            entry_variance_by_timeframe[timeframe] = (
                max(valid_values) - min(valid_values)
                if valid_values
                else None
            )
        entry_probe_present = len(
            {value for value in buy_rsi_by_variant.values() if value is not None}
        ) > 1 or len(set(entry_mode_by_variant.values())) > 1
        entry_parameter_effective = bool(
            entry_probe_present
            and any(
                value is not None and value > 0
                for value in entry_variance_by_timeframe.values()
            )
        )
        valid_entry_counts = [
            value for value in entry_count_by_variant.values()
            if value is not None
        ]
        entry_effectiveness = {
            "probe_version": "entry_signal_parameter_effectiveness_v1",
            "entry_probe_present": entry_probe_present,
            "entry_parameter_effective": entry_parameter_effective,
            "entry_count_by_variant": entry_count_by_variant,
            "entry_count_by_timeframe": entry_count_by_timeframe,
            "entry_count_variance": (
                max(valid_entry_counts) - min(valid_entry_counts)
                if valid_entry_counts
                else None
            ),
            "entry_count_variance_by_timeframe": entry_variance_by_timeframe,
            "buy_rsi_by_variant": buy_rsi_by_variant,
            "entry_signal_mode_by_variant": entry_mode_by_variant,
            "strategy_parameter_consumption_proof_count": sum(
                bool(item.get("strategy_parameter_consumption_proof"))
                for item in results
            ),
            "classification": (
                "ENTRY_PARAMETER_EFFECTIVE"
                if entry_parameter_effective
                else "ENTRY_PARAMETER_INVARIANT_REQUIRES_ESCALATION"
                if entry_probe_present
                else "ENTRY_PARAMETER_NOT_PROBED"
            ),
        }
        regime_probe_present = any(
            "adx" in str(mode) and "1h" in str(mode)
            for mode in entry_mode_by_variant.values()
        )
        control_variant_id = str(
            params.get("regime_control_variant")
            or "15m_control_buy_rsi_65"
        )
        control_entry_count = entry_count_by_variant.get(
            control_variant_id
        )
        control_result = next(
            (
                item for item in results
                if item.get("parameter_set_id")
                == control_variant_id
            ),
            {},
        )
        control_valid = bool(control_result.get("structured_backtest_result"))
        all_regime_variants_valid = bool(results) and all(
            item.get("structured_backtest_result") for item in results
        )
        regime_changed_variants = [
            variant
            for variant, count in entry_count_by_variant.items()
            if variant != control_variant_id
            and control_valid
            and count is not None
            and count != control_entry_count
        ]
        regime_effectiveness = {
            "probe_version": "entry_regime_adx_mtf_effectiveness_v1",
            "probe_present": regime_probe_present,
            "regime_filter_effective": bool(
                regime_probe_present
                and control_valid
                and all_regime_variants_valid
                and regime_changed_variants
            ),
            "executed_entry_count_by_variant": entry_count_by_variant,
            "control_variant": control_variant_id,
            "control_executed_entry_count": control_entry_count,
            "control_valid": control_valid,
            "control_result_status": control_result.get("result_status"),
            "all_variants_valid": all_regime_variants_valid,
            "changed_variants": regime_changed_variants,
            "entry_filter_mode_by_variant": entry_mode_by_variant,
            "adx_threshold_by_variant": adx_threshold_by_variant,
            "informative_timeframes_by_variant": informative_timeframes_by_variant,
            "regime_consensus_by_variant": regime_consensus_by_variant,
            "data_ready_by_variant": data_ready_by_variant,
            "strategy_parameter_consumption_proof_count": sum(
                bool(item.get("strategy_parameter_consumption_proof"))
                for item in results
            ),
            "classification": (
                "REGIME_FILTER_EFFECTIVE"
                if (
                    regime_probe_present
                    and control_valid
                    and all_regime_variants_valid
                    and regime_changed_variants
                )
                else "REGIME_FILTER_INCONCLUSIVE_CONTROL_FAILED"
                if regime_probe_present and not control_valid
                else "REGIME_FILTER_INCONCLUSIVE_VARIANT_FAILED"
                if regime_probe_present and not all_regime_variants_valid
                else "REGIME_FILTER_INVARIANT_REQUIRES_ESCALATION"
                if regime_probe_present
                else "REGIME_FILTER_NOT_PROBED"
            ),
        }
        fee_aware_probe = bool(params.get("regime_fee_aware_probe"))
        fee_aware_rows = [
            item for item in results
            if item.get("structured_backtest_result")
        ]
        fee_aware_best = (
            max(
                fee_aware_rows,
                key=lambda item: (
                    float(
                        (item.get("structured_backtest_result") or {}).get(
                            "profit_factor"
                        )
                        or 0
                    ),
                    float(
                        (item.get("structured_backtest_result") or {}).get(
                            "profit_total_abs"
                        )
                        or -999999
                    ),
                ),
            )
            if fee_aware_rows
            else {}
        )
        fee_aware_best_result = (
            fee_aware_best.get("structured_backtest_result") or {}
        )
        fee_aware_target_met = bool(
            fee_aware_best_result
            and float(fee_aware_best_result.get("profit_factor") or 0) >= 1.0
            and float(fee_aware_best_result.get("profit_total_abs") or 0) > 0
        )
        fee_aware_effectiveness = {
            "probe_version": "entry_regime_fee_aware_effectiveness_v1",
            "probe_present": fee_aware_probe,
            "control_variant": control_variant_id,
            "all_variants_valid": bool(results)
            and len(fee_aware_rows) == len(results),
            "best_variant": fee_aware_best.get("parameter_set_id"),
            "best_net_pnl": fee_aware_best_result.get("profit_total_abs"),
            "best_profit_factor": fee_aware_best_result.get("profit_factor"),
            "best_total_trades": fee_aware_best_result.get("total_trades"),
            "profit_factor_target": 1.0,
            "net_pnl_target": 0.0,
            "target_met": fee_aware_target_met,
            "classification": (
                "FEE_AWARE_TARGET_MET"
                if fee_aware_target_met
                else "FEE_AWARE_IMPROVED_STILL_NEGATIVE"
                if fee_aware_best_result
                else "FEE_AWARE_INCONCLUSIVE"
            ),
        }
        radar_probe = bool(params.get("strategy_family_radar_probe"))
        radar_stage = str(params.get("radar_stage") or "")
        radar_gates = params.get("success_gates") or {}
        radar_min_trades = int(
            radar_gates.get("minimum_trades_per_variant") or 20
        )
        radar_pf_target = float(
            radar_gates.get("profit_factor_target") or 1.05
        )
        radar_net_target = float(radar_gates.get("net_pnl_target") or 0)
        radar_drawdown_limit = float(
            radar_gates.get("max_drawdown_limit") or 0.15
        )
        radar_candidates = []
        radar_rows = []
        for item in results:
            structured = item.get("structured_backtest_result") or {}
            if not structured:
                continue
            trades = int(structured.get("total_trades") or 0)
            net_pnl = float(structured.get("profit_total_abs") or 0)
            profit_factor = float(structured.get("profit_factor") or 0)
            max_drawdown = abs(float(structured.get("max_drawdown") or 0))
            unknown_ratio = float(
                structured.get("exit_reason_unknown_ratio") or 0
            )
            risk = structured.get("futures_risk") or {}
            slippage_cost = float(
                risk.get("slippage_cost_estimate")
                or structured.get("slippage_cost_estimate")
                or 0
            )
            funding_cost = float(
                risk.get("funding_cost_estimate")
                or structured.get("funding_cost_estimate")
                or 0
            )
            cost_adjusted_net = round(
                net_pnl - slippage_cost - funding_cost, 8
            )
            eligible = bool(
                trades >= radar_min_trades
                and profit_factor >= radar_pf_target
                and net_pnl > radar_net_target
                and cost_adjusted_net > 0
                and max_drawdown <= radar_drawdown_limit
                and unknown_ratio <= 0.05
            )
            row = {
                "parameter_set_id": item.get("parameter_set_id"),
                "strategy_family": item.get("strategy_family_label")
                or (item.get("parameter_set") or {}).get(
                    "strategy_family"
                ),
                "timeframe": item.get("timeframe"),
                "total_trades": trades,
                "net_pnl": net_pnl,
                "profit_factor": profit_factor,
                "max_drawdown": max_drawdown,
                "slippage_cost_estimate": slippage_cost,
                "funding_cost_estimate": funding_cost,
                "cost_adjusted_net": cost_adjusted_net,
                "exit_reason_unknown_ratio": unknown_ratio,
                "eligible": eligible,
            }
            radar_rows.append(row)
            if eligible:
                radar_candidates.append(row)
        radar_candidates = sorted(
            radar_candidates,
            key=lambda row: (
                float(row.get("profit_factor") or 0),
                float(row.get("cost_adjusted_net") or 0),
            ),
            reverse=True,
        )
        radar_effectiveness = {
            "probe_version": "bnb_strategy_family_radar_v1",
            "probe_present": radar_probe,
            "stage": radar_stage,
            "window_id": params.get("radar_window_id"),
            "minimum_trades_per_variant": radar_min_trades,
            "profit_factor_target": radar_pf_target,
            "net_pnl_target": radar_net_target,
            "max_drawdown_limit": radar_drawdown_limit,
            "rows": radar_rows,
            "candidate_count": len(radar_candidates),
            "candidates": radar_candidates[:2],
            "target_met": bool(radar_candidates),
            "classification": (
                "RADAR_DISCOVERY_CANDIDATE_REQUIRES_OOS"
                if radar_candidates and radar_stage == "discovery"
                else "RADAR_SAMPLE_EXPANSION_CANDIDATE_REQUIRES_OOS"
                if radar_candidates and radar_stage == "sample_expansion"
                else "RADAR_FULL_COVERAGE_CANDIDATE_REQUIRES_OOS"
                if radar_candidates and radar_stage == "full_coverage_recheck"
                else "RADAR_OOS_CANDIDATE_REQUIRES_WALK_FORWARD"
                if radar_candidates and radar_stage == "oos_validation"
                else "RADAR_NO_ELIGIBLE_PARENT"
                if radar_probe
                else "RADAR_NOT_PROBED"
            ),
        }
        if radar_probe and radar_rows:
            preferred_id = (
                radar_candidates[0].get("parameter_set_id")
                if radar_candidates
                else max(
                    radar_rows,
                    key=lambda row: (
                        int(row.get("total_trades") or 0)
                        >= radar_min_trades,
                        float(row.get("profit_factor") or 0),
                        float(row.get("cost_adjusted_net") or 0),
                    ),
                ).get("parameter_set_id")
            )
            best = next(
                (
                    item for item in results
                    if item.get("parameter_set_id") == preferred_id
                ),
                best,
            )
        evidence = {
            "status_ok": status_ok,
            "result_status": (
                "success"
                if status_ok
                else "partial"
                if successful_results
                else "failed"
            ),
            "experiment_id": params.get("experiment_id") or task_id,
            "pair": pair,
            "timeframe": base_timeframe,
            "timerange": timerange,
            "strategy_family": "parameter_matrix",
            "research_axis": params.get("research_axis"),
            "task_family": params.get("task_family"),
            "evidence_gate": params.get("evidence_gate") or {},
            "success_gates": params.get("success_gates") or {},
            "matrix_results": results,
            "parameter_effectiveness": parameter_effectiveness,
            "parameter_effective": parameter_effective,
            "exit_signal_variance": signal_exit_variance,
            "entry_effectiveness": entry_effectiveness,
            "entry_parameter_effective": entry_parameter_effective,
            "entry_count_variance": entry_effectiveness.get(
                "entry_count_variance"
            ),
            "regime_effectiveness": regime_effectiveness,
            "regime_filter_effective": regime_effectiveness.get(
                "regime_filter_effective"
            ),
            "fee_aware_effectiveness": fee_aware_effectiveness,
            "radar_effectiveness": radar_effectiveness,
            "radar_stage": radar_stage,
            "radar_window_id": params.get("radar_window_id"),
            "strategy_parameter_consumption_proof": [
                item.get("strategy_parameter_consumption_proof")
                for item in results
                if item.get("strategy_parameter_consumption_proof")
            ],
            "best_parameter_set": best or {},
            "next_action": "promote best parameter set to larger sample" if best else "repair parameter matrix",
            "no_trading_started": True,
            "research_only": bool(params.get("research_only")),
            "live_forbidden": True,
            "deploy_forbidden": True,
            "dry_run_forbidden": True,
        }
        return self._finalize_light_evidence(task_id, "freqtrade_parameter_matrix", evidence)

    def _execute_freqai_capability_check(self, task_id, params):
        layout = self._freqtrade_layout(params)
        self._ensure_freqtrade_dirs(layout)
        py = str(layout["python_exe"])
        probes = {
            "freqai_module": [py, "-c", "import freqtrade.freqai; print('freqai_module_ok')"],
            "lightgbm_model": [py, "-c", "from freqtrade.freqai.prediction_models.LightGBMRegressor import LightGBMRegressor; print('lightgbm_model_ok')"],
        }
        results = {name: self._run_process(cmd, cwd=layout["repo_dir"], timeout=60) for name, cmd in probes.items()}
        config_examples = [
            layout["repo_dir"] / "config_examples" / "config_freqai.example.json",
            layout["repo_dir"] / "freqtrade" / "templates" / "FreqaiExampleStrategy.py",
        ]
        data_files = list(layout["data_path"].glob("**/*"))
        data_files = [p for p in data_files if p.is_file()]
        module_ok = results["freqai_module"].get("returncode") == 0
        model_ok = results["lightgbm_model"].get("returncode") == 0
        generated_config = layout["user_data_path"] / "config_freqai_capability_quant_fabric.json"
        generated_strategy = layout["strategies_path"] / "FreqaiCapabilityProbeStrategy.py"
        generated_config.write_text(json.dumps({
            "freqai": {
                "enabled": True,
                "purge_old_models": 2,
                "train_period_days": 7,
                "backtest_period_days": 1,
                "identifier": "quant-fabric-freqai-capability",
                "feature_parameters": {
                    "include_timeframes": ["5m"],
                    "include_corr_pairlist": [],
                    "label_period_candles": 12,
                    "include_shifted_candles": 1,
                    "indicator_periods_candles": [10, 20],
                },
                "data_split_parameters": {"test_size": 0.25},
            },
            "note": "Capability probe config only; not used for live trading."
        }, ensure_ascii=False, indent=2), encoding="utf-8")
        generated_strategy.write_text("""from freqtrade.templates.FreqaiExampleStrategy import FreqaiExampleStrategy\n\n\nclass FreqaiCapabilityProbeStrategy(FreqaiExampleStrategy):\n    pass\n""", encoding="utf-8")
        classification = "可自补齐" if module_ok and model_ok and data_files else ("可替代实验" if data_files else "需工程器官")
        status_ok = module_ok
        evidence = {
            "status_ok": status_ok,
            "result_status": "success" if status_ok else "partial",
            "freqai_import_ok": module_ok,
            "freqai_model_import_ok": model_ok,
            "probes": results,
            "example_config_exists": config_examples[0].exists(),
            "example_strategy_exists": config_examples[1].exists(),
            "generated_test_config": str(generated_config),
            "generated_test_strategy": str(generated_strategy),
            "data_file_count": len(data_files),
            "minimal_capability_check": "import_and_example_mapping_only",
            "classification": classification,
            "missing": {
                "dependencies": [] if module_ok and model_ok else ["freqai optional model dependency/import failed"],
                "data": [] if data_files else ["historical data sample"],
                "handler": [],
            },
            "alternative_flow": "RSI / BB / MA variants x BTC/ETH/BNB/SOL x 5m/15m/1h/4h x small parameter matrix",
            "next_action": "run minimal FreqAI backtest only after config/strategy/data and resource gate are ready" if module_ok else "keep alternative experiment flow and add FreqAI dependency task",
            "no_trading_started": True,
        }
        return self._finalize_light_evidence(task_id, "freqai_capability_check", evidence)

    def _dryrun_default_config_name(self, params):
        strategy = str(params.get("strategy") or "QuantFabricSampleStrategy")
        pair = str(params.get("pair") or "BTC/USDT")
        timeframe = str(params.get("timeframe") or "5m")
        if strategy == "QuantFabricSampleStrategy" and pair == "BTC/USDT" and timeframe == "5m":
            return "config_dryrun_tech_verify.json"
        raw = f"{strategy}_{pair}_{timeframe}"
        stem = re.sub(r"[^A-Za-z0-9_.-]+", "_", raw).strip("_") or "tech_verify"
        return f"config_dryrun_{stem}.json"

    def _dryrun_paths(self, layout, params):
        config_name = params.get("config") or params.get("config_file") or self._dryrun_default_config_name(params)
        config_path = Path(config_name)
        if not config_path.is_absolute():
            config_path = layout["user_data_path"] / config_name
        raw_stem = Path(config_name).stem
        run_name = re.sub(r"[^A-Za-z0-9_.-]+", "_", raw_stem)
        if run_name.startswith("config_dryrun_"):
            run_name = run_name[len("config_dryrun_"):]
        elif run_name.startswith("config_"):
            run_name = run_name[len("config_"):]
        run_name = run_name or "tech_verify"
        db_path = layout["user_data_path"] / f"tradesv3.dryrun.{run_name}.sqlite"
        log_path = layout["logs_path"] / f"freqtrade_dryrun_{run_name}.log"
        pid_path = layout["logs_path"] / f"freqtrade_dryrun_{run_name}.pid"
        return {
            "config_path": config_path,
            "db_path": db_path,
            "log_path": log_path,
            "pid_path": pid_path,
        }

    def _sqlite_url(self, path):
        return "sqlite:///" + Path(path).as_posix()

    def _write_dryrun_config(self, layout, params):
        paths = self._dryrun_paths(layout, params)
        pair = params.get("pair") or "BTC/USDT"
        timeframe = params.get("timeframe") or "5m"
        strategy = params.get("strategy") or "QuantFabricSampleStrategy"
        exchange_name = params.get("exchange", "binance")
        dry_run_wallet = float(params.get("dry_run_wallet", 10000))
        stake_amount = params.get("stake_amount", 100)
        max_open_trades = int(params.get("max_open_trades", 1))
        stoploss = float(params.get("stoploss", -0.05))
        minimal_roi = params.get("minimal_roi") or {"0": 0.01}
        ccxt_config, ccxt_async_config = self._freqtrade_proxy_block(params)
        api_port = int(params.get("api_server_port", 8081))
        config = {
            "max_open_trades": max_open_trades,
            "stake_currency": "USDT",
            "stake_amount": stake_amount,
            "tradable_balance_ratio": 0.99,
            "fiat_display_currency": "USD",
            "dry_run": True,
            "dry_run_wallet": dry_run_wallet,
            "cancel_open_orders_on_exit": True,
            "trading_mode": "spot",
            "timeframe": timeframe,
            "strategy": strategy,
            "db_url": self._sqlite_url(paths["db_path"]),
            "exchange": {
                "name": exchange_name,
                "key": "",
                "secret": "",
                "ccxt_config": ccxt_config or {"enableRateLimit": True},
                "ccxt_async_config": ccxt_async_config or {"enableRateLimit": True},
                "pair_whitelist": [pair],
                "pair_blacklist": [],
            },
            "pairlists": [{"method": "StaticPairList"}],
            "api_server": self._freqtrade_api_server_block(enabled=bool(params.get("api_server_enabled", True)), listen_port=api_port),
            "bot_name": "quant_fabric_dryrun_tech_verify",
            "initial_state": "running",
            "force_entry_enable": False,
            "internals": {"process_throttle_secs": 5},
            "quant_fabric": {
                "purpose": "dry-run technical verification only; live trading forbidden",
                "strategy": strategy,
                "pair": pair,
                "timeframe": timeframe,
                "dry_run_wallet": dry_run_wallet,
                "stake_amount": stake_amount,
                "max_open_trades": max_open_trades,
                "stoploss": stoploss,
                "minimal_roi": minimal_roi,
                "exchange": exchange_name,
                "data_source": "public exchange feed via ccxt proxy if configured and existing Binance Vision historical data",
                "proxy_mode": "ccxt socksProxy + aiohttp_socks" if ccxt_async_config.get("socksProxy") else "disabled",
                "log_path": str(paths["log_path"]),
                "db_path": str(paths["db_path"]),
                "evidence_path": str(self.evidence_dir),
                "stop_rule": "manual stop task, process exit, API/connectivity failure, or live-risk guard",
            },
        }
        self._apply_freqtrade_2026_required_config_defaults(config)
        _, existed, merged = self._write_json_config_preserve(paths["config_path"], config)
        # Preserve manually tuned values, but always patch the fields that make
        # the lifecycle safe and auditable.
        merged["dry_run"] = True
        merged["db_url"] = self._sqlite_url(paths["db_path"])
        merged["timeframe"] = timeframe
        merged["strategy"] = strategy
        merged.setdefault("exchange", {})
        merged["exchange"]["name"] = exchange_name
        merged["exchange"]["key"] = ""
        merged["exchange"]["secret"] = ""
        merged["exchange"]["pair_whitelist"] = [pair]
        merged["exchange"].setdefault("pair_blacklist", [])
        merged["exchange"].setdefault("ccxt_config", {})
        merged["exchange"].setdefault("ccxt_async_config", {})
        for key, value in (ccxt_config or {}).items():
            merged["exchange"]["ccxt_config"].setdefault(key, value)
        for key, value in (ccxt_async_config or {}).items():
            merged["exchange"]["ccxt_async_config"].setdefault(key, value)
        merged["api_server"] = self._deep_merge_preserve(merged.get("api_server", {}), self._freqtrade_api_server_block(enabled=bool(params.get("api_server_enabled", True)), listen_port=api_port))
        merged["api_server"]["enabled"] = bool(params.get("api_server_enabled", True))
        merged["api_server"]["listen_ip_address"] = "127.0.0.1"
        merged["api_server"]["listen_port"] = api_port
        self._apply_freqtrade_2026_required_config_defaults(merged)
        merged.setdefault("quant_fabric", {})
        merged["quant_fabric"].update(config["quant_fabric"])
        merged["quant_fabric"]["config_preserve_merge"] = True
        merged["quant_fabric"]["config_existed_before"] = existed
        paths["config_path"].write_text(json.dumps(merged, ensure_ascii=False, indent=2), encoding="utf-8")
        return paths["config_path"]

    def _parse_process_snapshot_rows(self, snapshot):
        raw = (snapshot.get("raw") or "").strip()
        if not raw or raw in {"null", "[]"}:
            return []
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, dict):
                return [parsed]
            if isinstance(parsed, list):
                return [p for p in parsed if isinstance(p, dict)]
        except Exception:
            rows = []
            for pid in re.findall(r'"?ProcessId"?\s*[:=]\s*(\d+)', raw):
                rows.append({"ProcessId": int(pid), "CommandLine": raw})
            return rows
        return []

    def _dryrun_process_match_hints(self, layout, params, paths):
        hints = []

        def add(value, label, weight=1):
            text = str(value or "").strip()
            if not text:
                return
            lowered = text.lower().replace("\\", "/")
            if len(lowered) < 3:
                return
            hints.append({"value": lowered, "label": label, "weight": int(weight)})

        for label, path in (
            ("expected_config_path", paths["config_path"]),
            ("expected_log_path", paths["log_path"]),
            ("expected_db_path", paths["db_path"]),
        ):
            add(path, label, 5)
            add(Path(path).name, label + "_name", 4)

        for key in ("config_path", "config", "config_file", "log_path", "db_path"):
            value = params.get(key)
            if value:
                add(value, f"payload_{key}", 5 if "path" in key else 4)
                add(Path(str(value)).name, f"payload_{key}_name", 4)

        strategy = params.get("strategy") or ""
        add(strategy, "strategy", 3)
        freqai_model = params.get("freqai_model") or params.get("freqaimodel") or params.get("freqai_model_name")
        add(freqai_model, "freqai_model", 2)
        freqai_identifier = params.get("freqai_identifier") or params.get("identifier")
        add(freqai_identifier, "freqai_identifier", 2)

        pair = str(params.get("pair") or "").strip()
        if pair:
            add(pair, "pair", 1)
            add(pair.replace("/", "_"), "pair_slug", 1)
            add(pair.replace("/", ""), "pair_compact", 1)

        port = params.get("api_server_port") or params.get("port")
        add(port, "api_server_port", 1)

        raw = " ".join(str(x or "") for x in (strategy, freqai_model, freqai_identifier, params.get("config") or params.get("config_file")))
        if "freqai" in raw.lower():
            add("freqai", "freqai_marker", 2)
            add("config_freqai", "freqai_config_marker", 3)

        return hints

    def _dryrun_processes(self, layout, params):
        paths = self._dryrun_paths(layout, params)
        config_name = paths["config_path"].name.lower()
        config_full = str(paths["config_path"]).lower().replace("\\", "/")
        log_name = paths["log_path"].name.lower()
        db_name = paths["db_path"].name.lower()
        snapshot = self._freqtrade_process_snapshot()
        hints = self._dryrun_process_match_hints(layout, params, paths)
        exact_rows = []
        candidate_rows = []
        freqtrade_trade_seen = 0
        for row in self._parse_process_snapshot_rows(snapshot):
            command_line = str(row.get("CommandLine") or row.get("commandline") or "")
            lowered = command_line.lower()
            lowered_norm = lowered.replace("\\", "/")
            if "freqtrade" not in lowered:
                continue
            if " trade" not in lowered and "trade " not in lowered:
                continue
            freqtrade_trade_seen += 1
            matched_labels = []
            score = 0
            for hint in hints:
                if hint["value"] in lowered_norm:
                    matched_labels.append(hint["label"])
                    score += hint["weight"]
            enriched = dict(row)
            enriched["_quant_fabric_match_score"] = score
            enriched["_quant_fabric_match_reason"] = ",".join(sorted(set(matched_labels))) if matched_labels else ""
            if config_name in lowered or config_full in lowered_norm or log_name in lowered or db_name in lowered:
                enriched["_quant_fabric_match_mode"] = "exact_expected_path"
                exact_rows.append(enriched)
            elif score >= 2:
                enriched["_quant_fabric_match_mode"] = "manual_hint_match"
                candidate_rows.append(enriched)
        rows = exact_rows if exact_rows else sorted(candidate_rows, key=lambda r: int(r.get("_quant_fabric_match_score") or 0), reverse=True)
        detection = {
            "mode": "exact_expected_path" if exact_rows else "manual_hint_match" if rows else "no_match",
            "freqtrade_trade_processes_seen": freqtrade_trade_seen,
            "exact_matches": len(exact_rows),
            "manual_hint_matches": len(candidate_rows),
            "hint_labels": [h["label"] for h in hints],
            "reason": "matched expected config/log/db path" if exact_rows else "matched manual/nonstandard config hints" if rows else "no freqtrade trade process matched expected paths or payload hints",
        }
        return {"running": bool(rows), "processes": rows, "snapshot": snapshot, "manual_detection": detection}

    def _read_text_tail(self, path, limit=12000):
        try:
            p = Path(path)
            if not p.exists():
                return ""
            text = p.read_text(encoding="utf-8", errors="replace")
            return text[-limit:]
        except Exception as exc:
            return f"READ_LOG_FAILED: {exc}"

    def _dryrun_db_summary(self, db_path):
        db_path = Path(db_path)
        summary = {
            "db_exists": db_path.exists(),
            "db_path": str(db_path),
            "simulated_orders_count": 0,
            "open_trades_count": 0,
            "closed_trades_count": 0,
            "profit_abs": 0.0,
            "profit_pct": 0.0,
            "first_order_time": "",
            "last_order_time": "",
            "tables": [],
        }
        if not db_path.exists():
            return summary
        try:
            with sqlite3.connect(str(db_path), timeout=10) as conn:
                cur = conn.cursor()
                tables = [row[0] for row in cur.execute("select name from sqlite_master where type='table'").fetchall()]
                summary["tables"] = tables
                if "orders" in tables:
                    summary["simulated_orders_count"] = int(cur.execute("select count(*) from orders").fetchone()[0])
                if "trades" in tables:
                    cols = [row[1] for row in cur.execute("pragma table_info(trades)").fetchall()]
                    total_trades = int(cur.execute("select count(*) from trades").fetchone()[0])
                    if "is_open" in cols:
                        open_count = int(cur.execute("select count(*) from trades where is_open = 1").fetchone()[0])
                    else:
                        open_count = 0
                    closed_count = max(total_trades - open_count, 0)
                    summary["open_trades_count"] = open_count
                    summary["closed_trades_count"] = closed_count
                    profit_cols = [c for c in ["close_profit_abs", "realized_profit", "profit_abs"] if c in cols]
                    if profit_cols:
                        val = cur.execute(f"select coalesce(sum({profit_cols[0]}), 0) from trades").fetchone()[0]
                        summary["profit_abs"] = float(val or 0)
                    pct_cols = [c for c in ["close_profit", "profit_ratio", "close_profit_pct"] if c in cols]
                    if pct_cols:
                        val = cur.execute(f"select coalesce(avg({pct_cols[0]}), 0) from trades").fetchone()[0]
                        summary["profit_pct"] = float(val or 0) * (100.0 if abs(float(val or 0)) < 2 else 1.0)
                    time_cols = [c for c in ["open_date", "open_date_utc", "open_timestamp"] if c in cols]
                    close_cols = [c for c in ["close_date", "close_date_utc", "close_timestamp"] if c in cols]
                    if time_cols:
                        first = cur.execute(f"select min({time_cols[0]}) from trades").fetchone()[0]
                        summary["first_order_time"] = "" if first is None else str(first)
                    if close_cols:
                        last = cur.execute(f"select max({close_cols[0]}) from trades").fetchone()[0]
                    elif time_cols:
                        last = cur.execute(f"select max({time_cols[0]}) from trades").fetchone()[0]
                    else:
                        last = ""
                    summary["last_order_time"] = "" if last is None else str(last)
        except Exception as exc:
            summary["db_error"] = str(exc)
        return summary

    def _dryrun_status_snapshot(self, layout, params):
        paths = self._dryrun_paths(layout, params)
        processes = self._dryrun_processes(layout, params)
        db_summary = self._dryrun_db_summary(paths["db_path"])
        process_id = ""
        if processes["processes"]:
            first = processes["processes"][0]
            process_id = str(first.get("ProcessId") or first.get("processid") or "")
        log_tail = self._read_text_tail(paths["log_path"])
        pid_file_pid = ""
        pid_file_readable = False
        pid_file_matches_running = False
        try:
            if paths["pid_path"].exists():
                pid_file_readable = True
                pid_file_pid = paths["pid_path"].read_text(encoding="utf-8", errors="ignore").strip()
                pid_file_matches_running = bool(pid_file_pid and process_id and str(pid_file_pid) == str(process_id))
        except Exception:
            pid_file_readable = False
        return {
            "process_id": process_id,
            "dry_run_status": "running" if processes.get("running") else "stopped",
            "dry_run_processes": processes,
            "manual_bot_detection": processes.get("manual_detection", {}),
            "process_detection_reason": (processes.get("manual_detection") or {}).get("reason", ""),
            "config_path": str(paths["config_path"]),
            "log_path": str(paths["log_path"]),
            "db_path": str(paths["db_path"]),
            "pid_path": str(paths["pid_path"]),
            "pid_file_readable": pid_file_readable,
            "pid_file_pid": pid_file_pid,
            "pid_file_matches_running": pid_file_matches_running,
            "log_tail": log_tail,
            **db_summary,
        }

    def _dryrun_fatal_log_reason(self, log_tail):
        text = (log_tail or "").lower()
        fatal_markers = [
            "could not load markets",
            "therefore cannot start",
            "cannot start",
            "exchangenotavailable",
            "temporaryerror",
        ]
        for marker in fatal_markers:
            if marker in text:
                return f"dry_run_start_log_error:{marker}"
        return ""

    def _start_dryrun_process(self, layout, params):
        paths = self._dryrun_paths(layout, params)
        strategy = params.get("strategy") or "QuantFabricSampleStrategy"
        strategy_path = params.get("strategy_path") or str(layout["strategies_path"])
        command = self._freqtrade_command(
            layout,
            "trade",
            "--config", str(paths["config_path"]),
            "--userdir", str(layout["user_data_path"]),
            "--strategy-path", str(strategy_path),
            "--strategy", strategy,
            "--logfile", str(paths["log_path"]),
        )
        env = os.environ.copy()
        env.setdefault("PYTHONIOENCODING", "utf-8")
        flags = 0
        popen_kwargs = {}
        if platform.system() == "Windows":
            flags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
            flags |= getattr(subprocess, "DETACHED_PROCESS", 0)
            flags |= getattr(subprocess, "CREATE_NO_WINDOW", 0)
        else:
            popen_kwargs["start_new_session"] = True
        paths["log_path"].parent.mkdir(parents=True, exist_ok=True)
        with open(paths["log_path"], "ab") as stdout, open(str(paths["log_path"]) + ".stderr", "ab") as stderr:
            proc = subprocess.Popen(
                command,
                cwd=str(layout["repo_dir"]),
                env=env,
                stdout=stdout,
                stderr=stderr,
                creationflags=flags,
                **popen_kwargs,
            )
        paths["pid_path"].write_text(str(proc.pid), encoding="utf-8")
        return {"pid": proc.pid, "command": " ".join(command), "pid_path": str(paths["pid_path"])}

    def _stop_dryrun_processes(self, layout, params):
        processes = self._dryrun_processes(layout, params)
        stopped = []
        errors = []
        for row in processes.get("processes", []):
            pid = row.get("ProcessId") or row.get("processid")
            if not pid:
                continue
            try:
                if platform.system() == "Windows":
                    result = self._run_process(["taskkill", "/F", "/T", "/PID", str(int(pid))], timeout=30)
                    stopped.append({"pid": int(pid), "result": result})
                else:
                    os.kill(int(pid), signal.SIGTERM)
                    stopped.append({"pid": int(pid), "result": "SIGTERM"})
            except Exception as exc:
                errors.append({"pid": pid, "error": str(exc)})
        time.sleep(3)
        return {"before": processes, "stopped": stopped, "errors": errors, "after": self._dryrun_processes(layout, params)}

    def _execute_freqtrade_dry_run_lifecycle(self, task_id, params):
        layout = self._freqtrade_layout(params)
        self._ensure_freqtrade_dirs(layout)
        requested_action = str(params.get("action") or "status").lower().strip()
        action_aliases = {
            "tech_verify": "snapshot",
            "db_evidence": "collect_evidence",
            "safe_stop": "stop",
        }
        action = action_aliases.get(requested_action, requested_action)
        if action not in {"prepare_config", "start", "start_and_monitor", "status", "snapshot", "stop", "collect_evidence"}:
            action = "status"
        strategy = params.get("strategy") or "QuantFabricSampleStrategy"
        pair = params.get("pair") or "BTC/USDT"
        timeframe = params.get("timeframe") or "5m"
        exchange_name = params.get("exchange", "binance")
        dry_run_wallet = float(params.get("dry_run_wallet", 10000))
        checks_before = self._base_freqtrade_checks(layout)
        strategy_path, strategy_existed = self._write_sample_strategy(layout)
        dependency_check = self._ensure_dryrun_proxy_dependency(layout, params)
        config_path = self._write_dryrun_config(layout, params)
        paths = self._dryrun_paths(layout, params)
        lifecycle_action = {}
        failure_reason = ""
        result_status = "success"
        stop_rule_status = "not_triggered"

        try:
            if checks_before.get("process_flags", {}).get("live_process"):
                raise RuntimeError("live_process_detected_before_dry_run_start")
            dependency_ok = bool(dependency_check.get("skipped") or dependency_check.get("after_ok"))
            if not dependency_ok and action in {"start", "start_and_monitor", "prepare_config"}:
                lifecycle_action = {"action": action, "dependency_blocked": "aiohttp_socks_unavailable"}
                dryrun_status = self._dryrun_status_snapshot(layout, params)
                result_status = "partial"
                failure_reason = "aiohttp_socks_dependency_unavailable"
            elif action == "prepare_config":
                lifecycle_action = {"action": action, "config_written": True}
                dryrun_status = self._dryrun_status_snapshot(layout, params)
            elif action in {"start", "start_and_monitor"}:
                current = self._dryrun_processes(layout, params)
                if current.get("running"):
                    lifecycle_action = {"action": action, "already_running": True}
                else:
                    lifecycle_action = {"action": action, "started": self._start_dryrun_process(layout, params)}
                    time.sleep(int(params.get("startup_wait_seconds", 20)))
                dryrun_status = self._dryrun_status_snapshot(layout, params)
                if action == "start_and_monitor" and dryrun_status.get("dry_run_status") == "running":
                    time.sleep(int(params.get("monitor_wait_seconds", 5)))
                    dryrun_status = self._dryrun_status_snapshot(layout, params)
                fatal_reason = self._dryrun_fatal_log_reason(dryrun_status.get("log_tail", ""))
                if fatal_reason:
                    result_status = "partial"
                    failure_reason = fatal_reason
                elif dryrun_status.get("dry_run_status") != "running":
                    result_status = "partial"
                    failure_reason = "dry_run_process_not_running_after_start"
            elif action in {"status", "snapshot", "collect_evidence"}:
                dryrun_status = self._dryrun_status_snapshot(layout, params)
                lifecycle_action = {"action": action, "collected": True}
                if action != "status" and dryrun_status.get("dry_run_status") != "running":
                    result_status = "partial"
                    failure_reason = "dry_run_not_running_during_snapshot"
            elif action == "stop":
                lifecycle_action = {"action": action, "stop": self._stop_dryrun_processes(layout, params)}
                dryrun_status = self._dryrun_status_snapshot(layout, params)
                stop_rule_status = "stopped" if dryrun_status.get("dry_run_status") == "stopped" else "stop_attempted"
                if dryrun_status.get("dry_run_status") != "stopped":
                    result_status = "partial"
                    failure_reason = "dry_run_process_still_running_after_stop"
        except Exception as exc:
            result_status = "failed"
            failure_reason = str(exc)
            dryrun_status = self._dryrun_status_snapshot(layout, params)
            lifecycle_action = {"action": action, "error": str(exc)}

        log_tail = dryrun_status.get("log_tail", "")
        simulated_orders = int(dryrun_status.get("simulated_orders_count", 0) or 0)
        open_trades = int(dryrun_status.get("open_trades_count", 0) or 0)
        closed_trades = int(dryrun_status.get("closed_trades_count", 0) or 0)
        fatal_reason = self._dryrun_fatal_log_reason(log_tail)
        db_exists = bool(dryrun_status.get("db_exists", False))
        dryrun_reached_runtime = dryrun_status.get("dry_run_status") in {"running", "stopped"}
        no_orders_observed = simulated_orders == 0 and open_trades == 0 and closed_trades == 0
        effective_no_signal_proof = bool(
            action in {"snapshot", "collect_evidence", "stop"}
            and dryrun_reached_runtime
            and db_exists
            and no_orders_observed
            and not failure_reason
            and not fatal_reason
        )
        if simulated_orders or open_trades or closed_trades:
            order_lifecycle_status = "orders_observed"
        elif effective_no_signal_proof:
            order_lifecycle_status = "effective_no_signal_proof"
        else:
            order_lifecycle_status = "not_proven"
        status_ok = result_status == "success"
        if action in {"start", "start_and_monitor"}:
            status_ok = dryrun_status.get("dry_run_status") == "running" and not checks_before.get("process_flags", {}).get("live_process")
        evidence = {
            "status_ok": status_ok,
            "result_status": result_status,
            "task_id": task_id,
            "node_id": self.node_id,
            "requested_action": requested_action,
            "action": action,
            "action_aliases": action_aliases,
            "dryrun_process_start_capability": "l01_dry_run_process_start_capability_v1123_5",
            "mode": params.get("mode") or "tech_verify",
            "strategy": strategy,
            "strategy_path": str(strategy_path),
            "strategy_existed_before": strategy_existed,
            "pair": pair,
            "timeframe": timeframe,
            "config_path": str(config_path),
            "log_path": str(paths["log_path"]),
            "db_path": str(paths["db_path"]),
            "pid_path": str(paths["pid_path"]),
            "pid_file_readable": dryrun_status.get("pid_file_readable", False),
            "pid_file_pid": dryrun_status.get("pid_file_pid", ""),
            "pid_file_matches_running": dryrun_status.get("pid_file_matches_running", False),
            "process_id": dryrun_status.get("process_id", ""),
            "dry_run_status": dryrun_status.get("dry_run_status", "unknown"),
            "no_dry_run_process": dryrun_status.get("dry_run_status") != "running",
            "simulated_orders_count": simulated_orders,
            "open_trades_count": open_trades,
            "closed_trades_count": closed_trades,
            "profit_abs": dryrun_status.get("profit_abs", 0.0),
            "profit_pct": dryrun_status.get("profit_pct", 0.0),
            "first_order_time": dryrun_status.get("first_order_time", ""),
            "last_order_time": dryrun_status.get("last_order_time", ""),
            "order_lifecycle_status": order_lifecycle_status,
            "effective_no_signal_proof": effective_no_signal_proof,
            "dry_run_wallet": dry_run_wallet,
            "stake_amount": params.get("stake_amount", 100),
            "max_open_trades": int(params.get("max_open_trades", 1)),
            "stoploss": float(params.get("stoploss", -0.05)),
            "minimal_roi": params.get("minimal_roi") or {"0": 0.01},
            "exchange": exchange_name,
            "aiohttp_socks_dependency": dependency_check,
            "async_socks_dependency_ok": bool(dependency_check.get("skipped") or dependency_check.get("after_ok")),
            "data_source": "dry-run public exchange feed; no real exchange key",
            "stdout_path": str(paths["log_path"]),
            "stderr_path": str(paths["log_path"]) + ".stderr",
            "stop_rule_status": stop_rule_status,
            "failure_reason": failure_reason,
            "next_action": "collect_snapshot_or_stop_after_technical_window" if result_status == "success" else "inspect_log_tail_and_retry_or_stop",
            "lesson_learned": "Dry-run lifecycle is now task-governed: config, process, log, DB, status, stop and evidence are auditable through Hub.",
            "self_improvement": "Keep dry-run isolated on local-01, use explicit stop tasks, and avoid live mode until dry-run evidence and risk gates pass.",
            "resource_request": "",
            "can_continue_without_human": result_status in {"success", "partial"},
            "needs_codex": result_status == "failed",
            "needs_master_resource": False,
            "five_dimension_score": {
                "profit_relevance": 4 if result_status == "success" else 3,
                "efficiency": 4 if action in {"start", "start_and_monitor", "status", "snapshot", "stop", "collect_evidence"} else 3,
                "stability": 4 if dryrun_status.get("dry_run_status") in {"running", "stopped"} else 3,
                "evidence_quality": 4 if str(paths["log_path"]) and str(paths["db_path"]) else 3,
                "evolution_gain": 5 if action in {"start", "start_and_monitor"} and result_status == "success" else 4,
            },
            "lifecycle_action": lifecycle_action,
            "dryrun_status_snapshot": dryrun_status,
            "checks_before": checks_before,
            "log_tail": log_tail,
            "db_tables": dryrun_status.get("tables", []),
            "db_exists": db_exists,
            "config_generated": config_path.exists(),
            "no_live_started": not checks_before.get("process_flags", {}).get("live_process"),
            "dry_run_only_confirmed": True,
            "live_gate_forbidden": True,
            "real_exchange_keys_configured": False,
        }
        return self._finalize_light_evidence(task_id, "freqtrade_dry_run_lifecycle", evidence)



    def _execute_worker_state_reset(self, task_id, params):
        timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        evidence_file = self.evidence_dir / f"worker_state_reset_{self.node_id}_{timestamp}.json"
        expected_stale_task = params.get("stale_current_task", "")
        stale_event_id = params.get("stale_event_id", "")
        reset_generation_id = params.get("reset_generation_id", "")
        removed_files = []
        lock_candidates = []
        lock_patterns = (".lock", ".pid")
        lock_names = {"current_task", "current_task.json", "task_state.json", "worker_task.lock", "stale_task.json"}
        for base in [self.work_dir]:
            try:
                for item in base.rglob("*"):
                    if not item.is_file():
                        continue
                    name_lower = item.name.lower()
                    if name_lower in lock_names or name_lower.endswith(lock_patterns) or "task_lock" in name_lower or "stale_task" in name_lower:
                        lock_candidates.append(item)
            except Exception as exc:
                removed_files.append(f"scan_failed:{base}:{exc}")
        reset_action = "not_needed" if not expected_stale_task and not lock_candidates else "cleaned"
        if reset_action == "cleaned":
            for item in lock_candidates:
                try:
                    item.unlink()
                    removed_files.append(str(item))
                except Exception as exc:
                    removed_files.append(f"failed:{item}:{exc}")
            self.config["current_task"] = ""
            self.load_valve.start_round(LoadMode.LIGHT)
        re_registered = False
        heartbeat_sent = False
        if reset_action == "cleaned":
            try:
                self.register()
                re_registered = True
            except Exception as exc:
                self.logger.warning(f"state_reset register failed: {exc}")
            try:
                self.heartbeat()
                heartbeat_sent = True
            except Exception as exc:
                self.logger.warning(f"state_reset heartbeat failed: {exc}")
        data = {
            "task_id": task_id,
            "task_type": "worker_state_reset",
            "node_id": self.node_id,
            "worker_version": VERSION,
            "stale_event_id": stale_event_id,
            "reset_generation_id": reset_generation_id,
            "expected_stale_task": expected_stale_task,
            "reset_action": reset_action,
            "lock_candidates": [str(p) for p in lock_candidates],
            "removed_lock_files": removed_files,
            "current_task_after_reset": "",
            "config_preserved": True,
            "logs_preserved": True,
            "evidence_preserved": True,
            "freqtrade_preserved": True,
            "re_registered": re_registered,
            "heartbeat_sent": heartbeat_sent,
            "status_ok": True,
            "timestamp": now_iso(),
        }
        if reset_action == "cleaned":
            self.config["current_task"] = ""
        evidence_file.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        upload = self.upload_evidence(task_id, str(evidence_file), "worker_state_reset")
        evidence_id = upload.get("file_id") or upload.get("status")
        status = "success" if upload.get("status") in {"stored", "skipped_duplicate"} or upload.get("file_id") else "partial"
        if status != "success":
            data["status_ok"] = False
            data["upload_error"] = upload
            evidence_file.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        return {"status": status, "task_id": task_id, "node_id": self.node_id, "summary": f"worker_state_reset {status} — reset_action={reset_action}", "evidence_file": str(evidence_file), "evidence_id": evidence_id, "details": data, "upload": upload, "evidence_count": 1}

    def _execute_worker_self_update(self, task_id, params):
        timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        update_root = self.work_dir / "worker_updates" / timestamp
        update_root.mkdir(parents=True, exist_ok=True)
        manifest_url = params.get("manifest_url") or self._manifest_url()
        evidence_file = self.evidence_dir / f"worker_self_update_{self.node_id}_{timestamp}.json"
        evidence = {
            "schema_version": "worker_self_update_evidence_v2",
            "task_id": task_id,
            "task_type": "worker_self_update",
            "node_id": self.node_id,
            "started_at": now_iso(),
            "current_version": VERSION,
            "current_runtime_source_hash": self._runtime_source_hash,
            "current_runtime_instance_id": self._runtime_instance_id,
            "manifest_url": manifest_url,
            "status_ok": False,
            "config_preserved": True,
            "logs_preserved": True,
            "evidence_preserved": True,
            "update_state": "DOWNLOADING",
        }
        try:
            manifest = self._fetch_worker_manifest(manifest_url, timeout=30)
            download_url = params.get("download_url") or manifest.get("download_url")
            expected_hash = manifest.get("package_hash")
            target_version = manifest.get("worker_version") or manifest.get("current_worker_version")
            expected_source_hash = str(manifest.get("source_hash") or "").lower()
            task_package_hash = str(params.get("package_hash") or "").lower()
            task_source_hash = str(params.get("source_hash") or "").lower()
            task_manifest_identity = str(
                params.get("manifest_identity_hash") or ""
            ).lower()
            fetched_manifest_identity = self._manifest_identity_hash(manifest)
            if not task_package_hash or task_package_hash != str(expected_hash or "").lower():
                raise RuntimeError(
                    "task-pinned package hash missing or differs from fetched manifest"
                )
            if not task_source_hash or task_source_hash != expected_source_hash:
                raise RuntimeError(
                    "task-pinned source hash missing or differs from fetched manifest"
                )
            if (
                not task_manifest_identity
                or task_manifest_identity != fetched_manifest_identity
            ):
                raise RuntimeError(
                    "task-pinned manifest identity missing or differs from fetched manifest"
                )
            local_identity = self._local_package_identity(force=True)
            if (
                normalize_worker_version(target_version) == normalize_worker_version(VERSION)
                and expected_hash
                and local_identity.get("package_hash") == expected_hash
                and local_identity.get("disk_source_hash") == expected_source_hash
            ):
                evidence.update({
                    "status_ok": True,
                    "target_version": target_version,
                    "expected_package_hash": expected_hash,
                    "actual_package_hash": local_identity.get("package_hash"),
                    "actual_source_hash": local_identity.get("disk_source_hash"),
                    "update_already_satisfied": True,
                    "restart_after_result": False,
                    "activation_pending": False,
                    "update_state": "ACTIVE_VERIFIED",
                    "finished_at": now_iso(),
                })
                self._safe_write_json(evidence_file, evidence)
                upload = self.upload_evidence(task_id, str(evidence_file), "worker_self_update")
                upload_ok = upload.get("status") == "stored" or bool(upload.get("file_id"))
                status = "success" if upload_ok else "partial"
                evidence_id = upload.get("file_id") or ""
                evidence["evidence_upload"] = upload
                evidence["evidence_id"] = evidence_id
                self._safe_write_json(evidence_file, evidence)
                return {"status": status, "task_id": task_id, "node_id": self.node_id, "summary": f"worker_self_update {status} already_satisfied target={target_version}", "evidence_file": str(evidence_file), "evidence_id": evidence_id, "details": evidence, "upload": upload, "evidence_count": 1, "restart_after_result": False}
            zip_path = update_root / "local-worker-client_windows_v1.zip"
            self._download_url_to_file(download_url, zip_path, timeout=600)
            actual_hash = file_hash(str(zip_path))
            if expected_hash and actual_hash != expected_hash:
                raise RuntimeError(f"package hash mismatch expected={expected_hash} actual={actual_hash}")
            extract_dir = update_root / "extract"
            extract_dir.mkdir(parents=True, exist_ok=True)
            with zipfile.ZipFile(zip_path, "r") as archive:
                archive.extractall(extract_dir)
            extracted_source = extract_dir / "local_worker_client.py"
            if not extracted_source.is_file():
                raise RuntimeError("package missing local_worker_client.py")
            actual_source_hash = file_hash(str(extracted_source))
            if not expected_source_hash or actual_source_hash != expected_source_hash:
                raise RuntimeError(
                    f"source hash mismatch expected={expected_source_hash} actual={actual_source_hash}"
                )
            release_root = self.work_dir / "worker_releases"
            release_root.mkdir(parents=True, exist_ok=True)
            release_name = "V" + normalize_worker_version(target_version)
            release_dir = release_root / release_name
            if release_dir.exists():
                existing_source = release_dir / "local_worker_client.py"
                if not existing_source.exists() or file_hash(str(existing_source)) != expected_source_hash:
                    raise RuntimeError(f"release directory collision: {release_dir}")
            else:
                os.replace(str(extract_dir), str(release_dir))
            file_mismatches = []
            for item in manifest.get("files") or []:
                if not isinstance(item, dict):
                    continue
                relative = str(item.get("path") or "").replace("\\", "/")
                if not relative or relative.startswith("worker_config."):
                    continue
                path = release_dir / relative
                actual = file_hash(str(path)) if path.is_file() else ""
                if actual != str(item.get("sha256") or "").lower():
                    file_mismatches.append({"path": relative, "actual": actual, "expected": item.get("sha256")})
            if file_mismatches:
                raise RuntimeError(f"release tree hash mismatch: {file_mismatches[:3]}")
            atomic_write_json(release_dir / "worker_release_manifest.json", manifest)
            activation_nonce = uuid.uuid4().hex
            pending_release = {
                "schema_version": "worker_pending_release_v1",
                "status": "STAGED",
                "task_id": task_id,
                "node_id": self.node_id,
                "worker_version": normalize_worker_version(target_version),
                "package_hash": actual_hash,
                "source_hash": actual_source_hash,
                "manifest_identity_hash": self._manifest_identity_hash(manifest),
                "task_pinned_manifest_identity_hash": task_manifest_identity,
                "release_dir": str(release_dir),
                "activation_nonce": activation_nonce,
                "staged_at": now_iso(),
                "previous_runtime_instance_id": self._runtime_instance_id,
                "previous_source_hash": self._runtime_source_hash,
            }
            pending_path = self.work_dir / "pending_worker_release.json"
            atomic_write_json(pending_path, pending_release)
            supervisor = self._ensure_persistent_supervisor_contract(installer_dir=release_dir, verify_only=True)
            if supervisor.get("status") != "installed":
                raise RuntimeError(
                    "canonical SYSTEM WorkerHost supervisor is required before "
                    f"self-update handoff: {supervisor}"
                )
            evidence.update({
                "status_ok": True,
                "target_version": target_version,
                "download_url": download_url,
                "expected_package_hash": expected_hash,
                "actual_package_hash": actual_hash,
                "expected_source_hash": expected_source_hash,
                "actual_source_hash": actual_source_hash,
                "release_dir": str(release_dir),
                "pending_release_path": str(pending_path),
                "activation_nonce": activation_nonce,
                "file_mismatches": file_mismatches,
                "supervisor_contract": supervisor,
                "restart_after_result": True,
                "activation_pending": True,
                "update_state": "STAGED_WAITING_RESULT_ACK",
                "finished_at": now_iso(),
            })
        except Exception as exc:
            evidence.update({
                "status_ok": False,
                "error": str(exc),
                "update_state": "STAGE_FAILED",
                "restart_after_result": False,
                "activation_pending": False,
                "finished_at": now_iso(),
            })
        self._safe_write_json(evidence_file, evidence)
        upload = self.upload_evidence(task_id, str(evidence_file), "worker_self_update")
        upload_ok = upload.get("status") == "stored" or bool(upload.get("file_id"))
        status = "success" if evidence.get("status_ok") and upload_ok else ("partial" if evidence.get("status_ok") else "failed")
        evidence_id = upload.get("file_id") or ""
        evidence["evidence_upload"] = upload
        evidence["evidence_id"] = evidence_id
        self._safe_write_json(evidence_file, evidence)
        return {
            "status": status,
            "task_id": task_id,
            "node_id": self.node_id,
            "summary": f"worker_self_update {status} target={evidence.get('target_version', 'unknown')} state={evidence.get('update_state')}",
            "evidence_file": str(evidence_file),
            "evidence_id": evidence_id,
            "details": evidence,
            "upload": upload,
            "evidence_count": 1,
            "restart_after_result": bool(evidence.get("restart_after_result") and status == "success"),
            "activation_pending": bool(evidence.get("activation_pending")),
        }

    def _execute_worker_node_credential_activate(self, task_id, params):
        """Activate one random node credential without exposing it to Hub logs."""
        evidence = {
            "schema_version": "worker_node_credential_activation_evidence_v1",
            "task_id": task_id,
            "task_type": "worker_node_credential_activate",
            "node_id": self.node_id,
            "started_at": now_iso(),
            "status_ok": False,
            "transport": "tls_pinned_ca" if self.api_url.startswith("https://") else "insecure",
            "no_trading_started": True,
            "no_forward_dry_run_started": True,
            "no_live_small_started": True,
        }
        evidence_file = self.evidence_dir / f"worker_node_credential_{task_id}.json"
        ciphertext_path = self.work_dir / f".{task_id}.credential.bin"
        try:
            if not self.api_url.startswith("https://"):
                raise RuntimeError("random credential activation requires pinned TLS")
            payload = params.get("encrypted_payload")
            if not isinstance(payload, dict) or payload.get("node_id") != self.node_id:
                raise RuntimeError("encrypted credential payload is absent or node-mismatched")
            expected_ciphertext_sha = str(payload.get("ciphertext_sha256") or "").lower()
            expected_token_sha = str(params.get("credential_sha256") or "").lower()
            if len(expected_ciphertext_sha) != 64 or len(expected_token_sha) != 64:
                raise RuntimeError("credential activation hashes are incomplete")
            try:
                ciphertext = base64.b64decode(
                    str(payload.get("ciphertext") or ""), validate=True
                )
            except Exception as exc:
                raise RuntimeError(f"credential ciphertext is not valid base64: {exc}")
            if hashlib.sha256(ciphertext).hexdigest() != expected_ciphertext_sha:
                raise RuntimeError("credential ciphertext hash mismatch")
            key_root = (
                Path(f"C:/quant-fabric/workers/{self.node_id}/work/recovery_keys")
                .resolve()
            )
            requested_paths = params.get("private_key_paths") or [
                str(key_root / f"{self.node_id}_recovery_private.pem")
            ]
            private_key = None
            for value in requested_paths:
                candidate = Path(str(value)).resolve()
                try:
                    candidate.relative_to(key_root)
                except ValueError:
                    continue
                if candidate.is_file():
                    private_key = candidate
                    break
            if private_key is None:
                raise RuntimeError("node-local RSA recovery private key is unavailable")
            ciphertext_path.write_bytes(ciphertext)
            completed = subprocess.run(
                [
                    "openssl", "pkeyutl", "-decrypt",
                    "-inkey", str(private_key),
                    "-in", str(ciphertext_path),
                    "-pkeyopt", "rsa_padding_mode:oaep",
                    "-pkeyopt", "rsa_oaep_md:sha256",
                    "-pkeyopt", "rsa_mgf1_md:sha256",
                ],
                capture_output=True,
                timeout=30,
                check=False,
            )
            if completed.returncode != 0:
                raise RuntimeError(
                    "RSA-OAEP credential decrypt failed: "
                    + completed.stderr.decode("utf-8", "replace")[:240]
                )
            token = completed.stdout.decode("utf-8").strip()
            if len(token) < 48 or hashlib.sha256(token.encode()).hexdigest() != expected_token_sha:
                raise RuntimeError("decrypted credential proof mismatch")
            candidate_client = ApiClient(
                self.api_url,
                token,
                self.logger,
                default_timeout=int(self.config.get("api_timeout_sec", 15)),
                ca_file=self.ca_file,
            )
            proof = retry_request(
                lambda: candidate_client.post(
                    "/api/node/register", self._registration_payload()
                ),
                self.logger,
                max_retries=3,
            )
            if (
                proof.get("credential_scope") != "node_bound"
                or proof.get("credential_node_id") != self.node_id
                or not proof.get("credential_id")
            ):
                raise RuntimeError("Hub rejected random node credential proof")
            self._commit_node_bound_credential(
                token, str(proof["credential_id"]), "node_bound"
            )
            token = ""
            evidence.update({
                "status_ok": True,
                "credential_id": str(proof["credential_id"]),
                "credential_scope": "node_bound",
                "credential_sha256": expected_token_sha,
                "ciphertext_sha256": expected_ciphertext_sha,
                "private_key_found": True,
                "private_key_name": private_key.name,
                "finished_at": now_iso(),
            })
        except Exception as exc:
            evidence.update({
                "status_ok": False,
                "error": str(exc),
                "finished_at": now_iso(),
            })
        finally:
            try:
                ciphertext_path.unlink(missing_ok=True)
            except Exception:
                pass
        atomic_write_json(evidence_file, evidence)
        upload = self.upload_evidence(
            task_id, str(evidence_file), "worker_node_credential_activation"
        )
        upload_ok = upload.get("status") in {"stored", "skipped_duplicate"} or bool(
            upload.get("file_id")
        )
        status = "success" if evidence["status_ok"] and upload_ok else (
            "partial" if evidence["status_ok"] else "failed"
        )
        return {
            "status": status,
            "task_id": task_id,
            "node_id": self.node_id,
            "summary": f"worker node credential activation {status}",
            "evidence_file": str(evidence_file),
            "evidence_id": upload.get("file_id") or "",
            "upload": upload,
            "evidence_count": 1,
            "details": evidence,
        }

    def _execute_worker_lease_continuity_canary(self, task_id, params):
        duration = max(15, min(int(params.get("duration_seconds") or 90), 900))
        interval = max(2, min(int(params.get("checkpoint_interval_seconds") or 5), 30))
        started = datetime.now(timezone.utc)
        deadline = started + timedelta(seconds=duration)
        checkpoints = []
        task_snapshot = {
            "task_id": task_id,
            "task_type": "worker_lease_continuity_canary",
            "params": params,
        }
        checkpoint_path = self.work_dir / f"lease_continuity_{task_id}.json"
        while datetime.now(timezone.utc) < deadline:
            elapsed = (datetime.now(timezone.utc) - started).total_seconds()
            checkpoint = {
                "sequence": len(checkpoints) + 1,
                "timestamp": now_iso(),
                "elapsed_seconds": round(elapsed, 3),
                "runtime_instance_id": self._runtime_instance_id,
                "runtime_pid": os.getpid(),
                "runtime_source_hash": self._runtime_source_hash,
                "current_task": self.config.get("current_task", ""),
            }
            checkpoints.append(checkpoint)
            atomic_write_json(checkpoint_path, {
                "schema_version": "worker_lease_continuity_checkpoint_v1",
                "task_id": task_id,
                "node_id": self.node_id,
                "duration_seconds": duration,
                "checkpoints": checkpoints,
            })
            self._write_active_task_state(
                task_snapshot,
                "RUNNING_CHECKPOINT",
                checkpoint=checkpoint,
            )
            self._write_runtime_identity("long_task_running")
            remaining = (deadline - datetime.now(timezone.utc)).total_seconds()
            if remaining > 0:
                time.sleep(min(interval, remaining))
        evidence = {
            "schema_version": "worker_lease_continuity_evidence_v1",
            "task_id": task_id,
            "task_type": "worker_lease_continuity_canary",
            "node_id": self.node_id,
            "status_ok": True,
            "started_at": started.isoformat(),
            "finished_at": now_iso(),
            "requested_duration_seconds": duration,
            "checkpoint_interval_seconds": interval,
            "checkpoint_count": len(checkpoints),
            "runtime_instance_ids": sorted({row["runtime_instance_id"] for row in checkpoints}),
            "runtime_pids": sorted({row["runtime_pid"] for row in checkpoints}),
            "runtime_source_hashes": sorted({row["runtime_source_hash"] for row in checkpoints}),
            "current_task_consistent": all(row["current_task"] == task_id for row in checkpoints),
            "lease_state_path": str(self._active_task_state_path),
            "checkpoint_path": str(checkpoint_path),
            "no_trading_started": True,
            "no_forward_dry_run_started": True,
            "no_live_small_started": True,
            "params": params,
        }
        evidence["status_ok"] = bool(
            evidence["checkpoint_count"] >= 2
            and len(evidence["runtime_instance_ids"]) == 1
            and len(evidence["runtime_source_hashes"]) == 1
            and evidence["current_task_consistent"]
        )
        evidence_file = self.evidence_dir / f"worker_lease_continuity_{task_id}.json"
        atomic_write_json(evidence_file, evidence)
        upload = self.upload_evidence(task_id, str(evidence_file), "worker_lease_continuity")
        upload_ok = upload.get("status") in {"stored", "skipped_duplicate"} or bool(upload.get("file_id"))
        status = "success" if evidence["status_ok"] and upload_ok else "partial"
        return {
            "status": status,
            "task_id": task_id,
            "node_id": self.node_id,
            "summary": f"worker lease continuity {status}; checkpoints={len(checkpoints)} runtime={self._runtime_instance_id}",
            "evidence_file": str(evidence_file),
            "evidence_id": upload.get("file_id") or "",
            "upload": upload,
            "evidence_count": 1,
            "details": evidence,
        }

    def _execute_worker_supervisor_recovery_canary(self, task_id, params):
        if "host_handoff_intent" in params:
            from qf_host_handoff import claim_canary
            claim_canary(self, task_id, params)
        evidence = {
            "schema_version": "worker_supervisor_recovery_evidence_v1",
            "task_id": task_id,
            "task_type": "worker_supervisor_recovery_canary",
            "node_id": self.node_id,
            "timestamp": now_iso(),
            "runtime_instance_id_before": self._runtime_instance_id,
            "runtime_pid_before": os.getpid(),
            "runtime_source_hash": self._runtime_source_hash,
            "startup_owner": self._startup_owner,
            "restart_reason": "controlled_non_trading_foreground_child_exit",
            "expected_recovery_owner": "task_scheduler_worker_host",
            "status_ok": self._startup_owner == "task_scheduler_worker_host",
            "no_trading_started": True,
            "no_forward_dry_run_started": True,
            "no_live_small_started": True,
        }
        evidence_file = self.evidence_dir / f"worker_supervisor_recovery_{task_id}.json"
        atomic_write_json(evidence_file, evidence)
        upload = self.upload_evidence(
            task_id, str(evidence_file), "worker_supervisor_recovery"
        )
        upload_ok = upload.get("status") in {"stored", "skipped_duplicate"} or bool(
            upload.get("file_id")
        )
        status = "success" if evidence["status_ok"] and upload_ok else "failed"
        return {
            "status": status,
            "task_id": task_id,
            "node_id": self.node_id,
            "summary": f"worker supervisor recovery {status}; owner={self._startup_owner}",
            "evidence_file": str(evidence_file),
            "evidence_id": upload.get("file_id") or "",
            "upload": upload,
            "evidence_count": 1,
            "details": evidence,
            "supervisor_restart_after_result": status == "success",
        }

    def _execute_worker_startup_governance_check(self, task_id, params):
        timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        package_dir = Path(__file__).resolve().parent
        # The active topology is the contract boundary. Retired-node launchers
        # remain historical evidence, but must not make a live node fail its
        # own SYSTEM supervisor proof.
        active_nodes = params.get("active_worker_nodes") or [self.node_id]
        if isinstance(active_nodes, str):
            active_nodes = [active_nodes]
        active_nodes = {str(node) for node in active_nodes if str(node)}
        if self.node_id not in active_nodes:
            active_nodes.add(self.node_id)
        scripts = [
            "WorkerHost.ps1",
            "Install-WorkerHostScheduledTask.ps1",
            "Start-QuantFabricWorker.ps1",
        ]
        for node in sorted(active_nodes):
            # Release files use a filesystem-safe node token. Runtime node ids
            # retain their canonical hyphenated identity, so never use them
            # directly as package filenames.
            node_file_token = node.replace("-", "_")
            scripts.extend([
                f"start_{node_file_token}.ps1",
                f"start_{node_file_token}_background.ps1",
                f"install_scheduled_task_{node_file_token}.ps1",
            ])
        script_checks = {}
        combined_text = ""
        for name in scripts:
            path = package_dir / name
            text = ""
            if path.exists():
                try:
                    text = path.read_text(encoding="utf-8", errors="replace")
                except Exception as exc:
                    text = f"READ_ERROR: {exc}"
            combined_text += "\n" + text
            script_checks[name] = {
                "path": str(path),
                "exists": path.exists(),
                "size_bytes": path.stat().st_size if path.exists() else 0,
                "mentions_hidden": "Hidden" in text or "WindowStyle Hidden" in text,
                "mentions_logs": "logs" in text.lower() and ("stdout" in text.lower() or "stderr" in text.lower()),
                "mentions_scheduled_task": "Register-ScheduledTask" in text or "ScheduledTask" in text,
            }

        python_candidates = [
            r"C:\quant-fabric\freqtrade\freqtrade.venv\Scripts\python.exe",
            r"C:\quant-fabric\freqtrade\freqtrade\.venv\Scripts\python.exe",
        ]
        python_checks = []
        for candidate in python_candidates:
            p = Path(candidate)
            python_checks.append({"candidate": candidate, "type": "file", "exists": p.exists()})
        python_checks.append({"candidate": "python", "type": "command", "available": bool(shutil.which("python"))})
        python_checks.append({"candidate": "py -3", "type": "fallback", "available": bool(shutil.which("py")), "fallback_only": True})

        foreground_supported = "-Mode $Mode" in combined_text and "foreground" in combined_text
        background_supported = (
            "Install-WorkerHostScheduledTask.ps1" in combined_text
            and "WorkerHost.ps1" in combined_text
            and "MultipleInstances IgnoreNew" in combined_text
        )
        current_node_file_token = self.node_id.replace("-", "_")
        required_node_scripts = [
            f"install_scheduled_task_{current_node_file_token}.ps1",
            f"start_{current_node_file_token}.ps1",
            f"start_{current_node_file_token}_background.ps1",
        ]
        scheduled_supported = all(script_checks[name]["exists"] for name in required_node_scripts)
        hidden_supported = "New-ScheduledTaskSettingsSet -Hidden" in combined_text
        log_supported = "2>&1 | Tee-Object" in combined_text and "worker_process_" in combined_text
        py3_fallback_only = combined_text.find("python") < combined_text.find("py") if "py" in combined_text and "python" in combined_text else True
        no_py3_hard_dependency = "py -3 .\\local_worker_client.py" not in combined_text

        process_snapshot = self._freqtrade_process_snapshot()
        process_flags = self._freqtrade_process_flags(process_snapshot)
        no_trade_process = not process_flags.get("any_freqtrade_process")

        scheduler_truth = {"available": False, "canonical_task_ok": False}
        if platform.system() == "Windows":
            task_name = f"QuantFabric WorkerHost {self.node_id}"
            ps = f'''
$TaskName = "{task_name}"
$Task = Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
$Legacy = @(Get-ScheduledTask -ErrorAction SilentlyContinue | Where-Object {{ $_.TaskName -ne $TaskName -and $_.TaskName -match "QuantFabric" -and $_.TaskName -match "{self.node_id}" -and $_.TaskName -match "Worker|Restart|Watchdog" }} | Select-Object -ExpandProperty TaskName)
if (-not $Task) {{ [PSCustomObject]@{{available=$true; exists=$false; legacy=$Legacy}} | ConvertTo-Json -Compress; exit 0 }}
$Xml = Export-ScheduledTask -TaskName $TaskName
$Info = Get-ScheduledTaskInfo -TaskName $TaskName
$Hash = [BitConverter]::ToString([Security.Cryptography.SHA256]::Create().ComputeHash([Text.Encoding]::UTF8.GetBytes($Xml))).Replace("-", "").ToLowerInvariant()
[PSCustomObject]@{{available=$true; exists=$true; task_name=$TaskName; state=[string]$Task.State; last_result=$Info.LastTaskResult; xml_sha256=$Hash; xml=$Xml; legacy=$Legacy}} | ConvertTo-Json -Depth 4 -Compress
'''
            probe = self._run_process(["powershell", "-NoProfile", "-Command", ps], timeout=45)
            try:
                scheduler_truth = json.loads(probe.get("stdout") or "{}")
            except Exception:
                scheduler_truth = {"available": True, "canonical_task_ok": False, "probe": probe}
            xml = str(scheduler_truth.get("xml") or "")
            scheduler_truth["has_repetition_trigger"] = "<Repetition>" in xml
            scheduler_truth["action_is_worker_host"] = "WorkerHost.ps1" in xml
            scheduler_truth["execution_time_unlimited"] = "<ExecutionTimeLimit>PT0S</ExecutionTimeLimit>" in xml
            scheduler_truth["canonical_task_ok"] = bool(
                scheduler_truth.get("exists")
                and scheduler_truth["action_is_worker_host"]
                and scheduler_truth["execution_time_unlimited"]
                and not scheduler_truth["has_repetition_trigger"]
                and not (scheduler_truth.get("legacy") or [])
            )
            scheduler_truth.pop("xml", None)

        status_ok = (
            all(script_checks[name]["exists"] for name in scripts)
            and foreground_supported
            and background_supported
            and scheduled_supported
            and hidden_supported
            and log_supported
            and no_py3_hard_dependency
            and no_trade_process
            and (platform.system() != "Windows" or scheduler_truth.get("canonical_task_ok"))
        )
        evidence = {
            "status_ok": status_ok,
            "worker_version": VERSION,
            "package_dir": str(package_dir),
            "active_worker_nodes": sorted(active_nodes),
            "retired_node_scripts_excluded_from_gate": True,
            "script_checks": script_checks,
            "python_detection_order": python_checks,
            "selected_python_policy": "freqtrade venv python first, python command second, py -3 fallback only",
            "foreground_supported": foreground_supported,
            "background_supported": background_supported,
            "hidden_supported": hidden_supported,
            "scheduled_task_supported": scheduled_supported,
            "scheduler_runtime_truth": scheduler_truth,
            "stdout_stderr_log_supported": log_supported,
            "no_py3_hard_dependency": no_py3_hard_dependency,
            "py3_fallback_only": py3_fallback_only,
            "config_preserved": True,
            "logs_preserved": True,
            "evidence_preserved": True,
            "freqtrade_preserved": True,
            "process_snapshot": process_snapshot,
            "process_flags": process_flags,
            "no_dry_run_process": not process_flags.get("dry_run_process"),
            "no_live_process": not process_flags.get("live_process"),
            "no_trade_process": no_trade_process,
            "failure_reason": "" if status_ok else "startup governance script checks failed; inspect script_checks",
            "next_action": "install scheduled task if persistent background startup is desired" if status_ok else "repair package scripts before relying on background startup",
            "no_trading_started": True,
        }
        from qf_host_handoff import readonly_binding_diagnostic
        evidence["Host_binding_readonly_diagnostic"] = readonly_binding_diagnostic(self, task_id)
        try:
            from qf_d_temp_init import project_canary_receipt
            evidence["D_temp_initialization"] = project_canary_receipt(self, task_id, params)
        except Exception:
            evidence["D_temp_initialization"] = {
                "status": "UNKNOWN", "code": "RECEIPT_PROJECTION_UNAVAILABLE",
                "read_only": True, "initialization_attempted_by_reader": False,
                "retry_attempted_by_reader": False,
            }
        return self._finalize_light_evidence(task_id, "worker_startup_governance_check", evidence)

    def _execute_worker_system_observability(self, task_id, params):
        """Read-only SYSTEM runtime proof for clock, logs, and Gateway entrypoints.

        The probe deliberately reports evidence instead of attempting repairs.  A
        repair must arrive as a separate signed package/task so a diagnostic can
        never create a new process, change a scheduled task, or touch trading.
        """
        if "maintenance_contract" in params:
            contract = params["maintenance_contract"]
            if contract == 'qf-ft-adoption-handoff-observe-20261010-v1':
                from qf_ft_adoption_handoff import run_handoff
                evidence = run_handoff(task_id, params, worker=self)
            elif contract == "qf-factory-maintenance-snapshot-20261009-v3":
                from qf_factory_maintenance_snapshot import run_snapshot
                evidence = run_snapshot(task_id, params, worker=self)
            elif contract == "qf-windows-private-preflight-20261009-v10":
                from qf_windows_private_maintenance import run_preflight
                evidence = run_preflight(task_id, params, worker=self)
            else:
                evidence = {"status_ok": False, "phase": "MAINTENANCE_CONTRACT_HELD",
                            "first_cause": "unknown_maintenance_contract",
                            "legacy_fallthrough_allowed": False, "read_only": True,
                            "no_model_call": True, "trading_forbidden": True}
            evidence.update(runtime_instance_id=self._runtime_instance_id,
                            worker_version=VERSION, source_sha256=self._runtime_source_hash,
                            engine_started=False, economic_rerun=False)
            return self._finalize_light_evidence(task_id, "worker_system_observability", evidence)
        if "claim_custody" in params:
            from qf_worker_host_observability import collect_claim_custody
            custody = collect_claim_custody(
                params["claim_custody"], self.node_id, self.work_dir,
                self.log_dir, self.outbox_dir, self.evidence_dir,
                self._freqtrade_layout({})["backtest_results_path"],
            )
            custody.update(engine_started=False, economic_rerun=False,
                           runtime_instance_id=self._runtime_instance_id,
                           worker_version=VERSION, source_sha256=self._runtime_source_hash)
            return self._finalize_light_evidence(task_id, "worker_system_observability", custody)
        probe_started = datetime.now(timezone.utc)
        hub_clock = {
            "source": "unmeasured",
            "server_date": "",
            "local_before": probe_started.isoformat(),
            "local_after": "",
            "local_midpoint": "",
            "offset_seconds": None,
            "threshold_seconds": float(params.get("clock_offset_threshold_seconds", 5.0)),
            "classification": "unmeasured",
        }
        try:
            request = Request(
                f"{self.api_url}/health",
                headers={
                    "Authorization": f"Bearer {self.token}",
                    "Accept": "application/json",
                    "User-Agent": f"quant-fabric-worker/{VERSION}",
                },
            )
            response = self.client.open(request, timeout=15)
            local_after = datetime.now(timezone.utc)
            hub_clock["local_after"] = local_after.isoformat()
            server_date = str(response.headers.get("Date") or "").strip()
            hub_clock["server_date"] = server_date
            if server_date:
                server_dt = parsedate_to_datetime(server_date).astimezone(timezone.utc)
                midpoint = probe_started + (local_after - probe_started) / 2
                offset = (midpoint - server_dt).total_seconds()
                hub_clock.update({
                    "source": "Hub HTTP Date header over pinned transport",
                    "local_midpoint": midpoint.isoformat(),
                    "offset_seconds": round(offset, 3),
                    "classification": (
                        "within_threshold"
                        if abs(offset) <= hub_clock["threshold_seconds"]
                        else "outside_threshold"
                    ),
                })
            response.close()
        except Exception as exc:
            hub_clock["error"] = f"{type(exc).__name__}: {str(exc)[:400]}"

        powershell = r'''
$ErrorActionPreference = "SilentlyContinue"
function Redact([string]$Value) {
  if ($null -eq $Value) { return "" }
  return ($Value -replace '(?i)(token|secret|password|api[_-]?key|authorization)[^=; ]*[= ]+[^; ]+', '$1=[REDACTED]')
}
$time = @{}
$time.status = @(w32tm /query /status 2>&1 | ForEach-Object { [string]$_ })
$time.source = @(w32tm /query /source 2>&1 | ForEach-Object { [string]$_ })
$svc = Get-Service -Name W32Time -ErrorAction SilentlyContinue
$time.service_status = if ($svc) { [string]$svc.Status } else { "unavailable" }
$time.local_utc = [DateTime]::UtcNow.ToString("o")
$time.time_zone = (Get-TimeZone).Id
$task_rows = @(
  Get-ScheduledTask -ErrorAction SilentlyContinue |
    Where-Object { $_.TaskName -match 'QuantFabric|Hermes|Gateway|QQ|Worker|Watchdog|Restart' } |
    ForEach-Object {
      $xml = Export-ScheduledTask -TaskName $_.TaskName -TaskPath $_.TaskPath -ErrorAction SilentlyContinue
      $info = Get-ScheduledTaskInfo -TaskName $_.TaskName -TaskPath $_.TaskPath -ErrorAction SilentlyContinue
      $principal = $_.Principal
      $actions = @($_.Actions | ForEach-Object {
        [ordered]@{
          execute = [string]$_.Execute
          arguments = Redact([string]$_.Arguments)
          working_directory = [string]$_.WorkingDirectory
        }
      })
      $triggers = @($_.Triggers | ForEach-Object {
        [ordered]@{ type = $_.CimClass.CimClassName; enabled = [bool]$_.Enabled; repetition = [string]$_.Repetition.Interval }
      })
      [ordered]@{
        task_name = [string]$_.TaskName
        task_path = [string]$_.TaskPath
        state = [string]$_.State
        principal_user = [string]$principal.UserId
        logon_type = [string]$principal.LogonType
        run_level = [string]$principal.RunLevel
        actions = $actions
        triggers = $triggers
        last_run = if ($info) { [string]$info.LastRunTime } else { "" }
        last_result = if ($info) { [int]$info.LastTaskResult } else { $null }
        xml_sha256 = if ($xml) { [BitConverter]::ToString(([Security.Cryptography.SHA256]::Create()).ComputeHash([Text.Encoding]::UTF8.GetBytes([string]$xml))).Replace("-", "").ToLowerInvariant() } else { "" }
      }
    }
)
$process_rows = @(
  Get-CimInstance Win32_Process -ErrorAction SilentlyContinue |
    Where-Object { $_.Name -match '(?i)hermes|gateway|qq|worker|python' } |
    ForEach-Object {
      [ordered]@{
        pid = [int]$_.ProcessId
        parent_pid = [int]$_.ParentProcessId
        name = [string]$_.Name
        executable_path = [string]$_.ExecutablePath
        command_line = Redact([string]$_.CommandLine)
      }
    }
)
[ordered]@{
  time = $time
  scheduled_tasks = $task_rows
  processes = $process_rows
} | ConvertTo-Json -Depth 9 -Compress
'''
        ps_probe = self._run_process(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", powershell],
            timeout=60,
        )
        windows_truth = {}
        try:
            windows_truth = json.loads(ps_probe.get("stdout") or "{}")
        except Exception:
            windows_truth = {"parse_error": True, "raw_probe": ps_probe.get("stdout", "")[-4000:]}

        log_max_bytes = max(262144, int(self.config.get("log_max_bytes", 16 * 1024 * 1024)))
        log_backup_count = max(1, min(20, int(self.config.get("log_backup_count", 5))))
        log_files = []
        try:
            for path in sorted(self.log_dir.glob(f"worker_{self.node_id}.log*")):
                stat = path.stat()
                log_files.append({
                    "name": path.name,
                    "size_bytes": stat.st_size,
                    "modified_at": datetime.fromtimestamp(stat.st_mtime, timezone.utc).isoformat(),
                })
        except Exception as exc:
            log_files = [{"error": f"{type(exc).__name__}: {str(exc)[:300]}"}]
        try:
            disk = shutil.disk_usage(self.work_dir)
            disk_truth = {
                "free_bytes": disk.free,
                "free_gib": round(disk.free / (1024 ** 3), 3),
                "total_bytes": disk.total,
                "log_disk_floor_gib": float(self.config.get("log_disk_floor_gib", 2.0)),
            }
            disk_truth["floor_ok"] = disk_truth["free_gib"] >= disk_truth["log_disk_floor_gib"]
        except Exception as exc:
            disk_truth = {"error": f"{type(exc).__name__}: {str(exc)[:300]}", "floor_ok": False}

        tasks = windows_truth.get("scheduled_tasks") if isinstance(windows_truth, dict) else []
        tasks = tasks if isinstance(tasks, list) else [tasks]
        gateway_tasks = [
            row for row in tasks
            if re.search(r"(?i)gateway|hermes|qq", str(row.get("task_name", "")))
        ]
        worker_tasks = [
            row for row in tasks
            if re.search(r"(?i)worker|watchdog|restart", str(row.get("task_name", "")))
        ]
        processes = windows_truth.get("processes") if isinstance(windows_truth, dict) else []
        processes = processes if isinstance(processes, list) else [processes]
        trade_processes = [
            row for row in processes
            if re.search(r"(?i)(?:^|[\s\"/\\])freqtrade(?:\.exe)?\s+trade(?:\s|$)", str(row.get("command_line", "")))
        ]
        gateway_state = {
            "matching_scheduled_task_count": len(gateway_tasks),
            "matching_worker_task_count": len(worker_tasks),
            "gateway_tasks": gateway_tasks,
            "worker_tasks": worker_tasks,
            "processes": processes,
            "unique_entrypoint_candidate": len(gateway_tasks) <= 1,
            "read_only": True,
        }
        log_policy = {
            "implementation": "logging.handlers.RotatingFileHandler",
            "max_bytes": log_max_bytes,
            "backup_count": log_backup_count,
            "compression": "gzip_rotator; bounded retention is process-owned",
            "compressed_backup_suffix": ".gz",
            "external_truncate_required": False,
            "active_files": log_files,
            "disk_protection": disk_truth,
        }
        status_ok = bool(
            ps_probe.get("returncode") == 0
            and isinstance(windows_truth, dict)
            and not windows_truth.get("parse_error")
            and gateway_state["unique_entrypoint_candidate"]
            and not trade_processes
            and disk_truth.get("floor_ok", False)
        )
        evidence = {
            "status_ok": status_ok,
            "result_status": "success" if status_ok else "partial",
            "read_only": True,
            "bootstrap_regression_marker": BOOTSTRAP_REGRESSION_MARKER,
            "no_trading_started": True,
            "no_forward_dry_run_started": True,
            "no_live_small_started": True,
            "worker_version": VERSION,
            "runtime_instance_id": self._runtime_instance_id,
            "startup_owner": self._startup_owner,
            "clock": hub_clock,
            "windows_probe": ps_probe,
            "windows_truth": windows_truth,
            "gateway_persistence": gateway_state,
            "log_rotation": log_policy,
            "trade_processes": trade_processes,
            "failure_reason": "" if status_ok else "read_only_observability_requires_review",
            "next_action": "retain low-cost observation and reopen only on threshold breach" if status_ok else "review returned read-only observations; no automatic repair performed",
        }
        return self._finalize_light_evidence(task_id, "worker_system_observability", evidence)

    def _execute_placeholder(self, task_id, task_type, params):
        ef = self.evidence_dir / f"placeholder_{task_id}_{self.node_id}.json"
        data = {"task_id": task_id, "task_type": task_type, "params": params,
                "note": "Execution deferred — local Freqtrade env not yet installed",
                "node_id": self.node_id, "timestamp": now_iso(), "version": VERSION}
        ef.write_text(json.dumps(data, indent=2, ensure_ascii=False))
        self.upload_evidence(task_id, str(ef), "placeholder")
        return {"status": "success", "summary": f"{task_type} acknowledged — Freqtrade not wired",
                "details": {"params": params}, "evidence_count": 1}

    # ── System Metrics ───────────────────────────────────

    def _get_memory_total(self): return self._get_memory_full()[0]
    def _get_memory_full(self):
        total, avail, source = reliable_memory_gb()
        self._last_memory_probe_source = source
        return total, avail
    def _get_cpu(self):
        try: import psutil; return psutil.cpu_percent(interval=0.5)
        except ImportError: return 0.0
    def _get_disk_free(self):
        try: return round(shutil.disk_usage(self.work_dir).free / (1024**3), 1)
        except: return 0.0
    def _get_network_status(self):
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_STREAM); s.settimeout(3)
            s.connect(("47.239.19.85", 18080)); s.close(); return "connected"
        except: return "disconnected"
    def _get_power_status(self):
        try:
            if platform.system() == "Windows":
                import ctypes
                status = ctypes.c_byte()
                ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(status), None, None)
                return "ac" if status.value == 1 else "battery"
        except: pass
        return "unknown"

    # ── Main Loop ────────────────────────────────────────

    def _heartbeat_loop(self):
        while self._running:
            self.heartbeat()
            time.sleep(self.config.get("heartbeat_interval_sec", 60))

    def run(self):
        from qf_active_state_results import StateCustodyError
        self.logger.info(f"=== Local Worker Client V{VERSION} ===")
        self.logger.info(f"Node: {self.node_id} ({self.display_name})")
        self.logger.info(f"Hub: {self.api_url}")
        self.logger.info(f"IP: {self._system_info['local_ip']}")
        self.logger.info(f"Valves: load=active, model={self.model_valve.policy}, hub={self.hub_valve.push_policy}")

        if not self._acquire_instance_lock():
            self.logger.info("Healthy worker instance already owns the node lock; duplicate startup exits without replacement.")
            return
        if self.config.get("research_d_io_binding_ref") or self.config.get("research_d_io_required"):
            from qf_d_first_adopt import install_from_node_config
            install_from_node_config(self)
        try:
            restored = self._restore_durable_task_state()
        except StateCustodyError:
            self._active_state_recovery_held = True
            restored = {"restored": False, "reason": "ACTIVE_STATE_CUSTODY_HELD"}
        # Explicit manifest maintenance, never an observability task side effect.
        try:
            from qf_d_temp_init import run_startup as initialize_fixed_D_temp
            self._D_temp_lifecycle_receipt = initialize_fixed_D_temp(self)
        except Exception:
            self._D_temp_lifecycle_receipt = {
                "status": "HELD", "code": "D_TEMP_LIFECYCLE_UNAVAILABLE",
                "directory_ready": False, "research_admission": False,
                "automatic_retry": False,
            }
        self.logger.info("D temp lifecycle status=%s code=%s",
                         self._D_temp_lifecycle_receipt.get("status"),
                         self._D_temp_lifecycle_receipt.get("code"))
        self.logger.info(f"Durable task state restore: {restored}")
        supervisor = self._ensure_persistent_supervisor_contract()
        self.logger.info(f"Persistent supervisor contract: {supervisor.get('status')} owner={self._startup_owner}")
        dedupe = self._dedupe_legacy_worker_processes()
        if dedupe.get("status") != "skipped":
            self.logger.debug(f"Worker process dedupe result: {dedupe}")
        self.register()
        try:
            resumed_commit = self._resume_interrupted_commit()
        except StateCustodyError:
            self._active_state_recovery_held = True
            resumed_commit = {"resumed": False, "reason": "ACTIVE_RESULT_CUSTODY_HELD"}
        self.logger.info(f"Interrupted commit recovery: {resumed_commit}")
        self._running = True
        self._heartbeat_thread = threading.Thread(target=self._heartbeat_loop, daemon=True)
        self._heartbeat_thread.start()
        self.logger.info("Heartbeat loop started")

        mode = self.load_valve.evaluate()
        self.load_valve.start_round(mode)

        try:
            while self._running:
                if getattr(self, '_active_state_recovery_held', False):
                    time.sleep(self.config.get("task_poll_interval_sec", 30))
                    continue
                io = getattr(self, "_research_d_io", None)
                if io is not None:
                    io.tick_original_consumer()
                self.load_valve.tick()

                # Re-evaluate mode periodically
                new_mode = self.load_valve.evaluate()
                if new_mode != self.load_valve.current_mode or self.load_valve.round_exceeded():
                    self.load_valve.start_round(new_mode)
                    if new_mode == LoadMode.COOLDOWN:
                        self._last_cooldown_time = now_iso()
                        self.logger.info(f"Entering cooldown, rest={self.load_valve.rest_minutes()}min")
                        time.sleep(self.load_valve.rest_minutes() * 60)
                        continue

                # Cooldown: only heartbeat, no tasks
                if self.load_valve.current_mode == LoadMode.COOLDOWN:
                    time.sleep(self.config.get("task_poll_interval_sec", 30))
                    continue

                # Check immunity
                if not self.immunity.can_accept_task(self.load_valve):
                    time.sleep(self.config.get("task_poll_interval_sec", 30))
                    continue

                # Flush durable outbox before polling for new work
                self.flush_outbox()
                self._release_deferred_commit_if_ready()
                supervisor_restart = self._perform_supervisor_restart_if_ready()
                if supervisor_restart.get("ok"):
                    break
                handoff_state = self._perform_update_handoff_if_ready()
                if handoff_state.get("ok"):
                    break

                # Poll for task
                task = self.claim_task()
                if task:
                    task_id = task.get("task_id", "unknown")
                    result = self.execute_task(task)
                    result_details = result.get("details", {}) or {}
                    if result.get("evidence_file") and not result_details.get("evidence_file"):
                        result_details["evidence_file"] = result.get("evidence_file")
                    if result.get("evidence_id") and not result_details.get("evidence_id"):
                        result_details["evidence_id"] = result.get("evidence_id")
                    if result.get("upload") and not result_details.get("evidence_upload"):
                        result_details["evidence_upload"] = result.get("upload")
                    self._write_active_task_state(
                        task,
                        "COMMITTING",
                        result_status=result.get("status", "failed"),
                        result_record=result,
                    )
                    submit_resp = self.submit_result(task_id, result.get("status", "failed"),
                                                     result.get("summary", ""), result_details, task=task)
                    if submit_resp and submit_resp.get("status") == "queued_pending_result":
                        self.logger.warning(f"Result queued locally for retry: {task_id}")
                    self.flush_outbox()

                    if result.get("supervisor_restart_after_result"):
                        self._write_active_task_state(
                            task,
                            "WAITING_SUPERVISOR_RESTART",
                            result_response=submit_resp or {},
                        )
                        supervisor_restart = self._perform_supervisor_restart_if_ready()
                        if supervisor_restart.get("ok"):
                            break
                        self.logger.warning(
                            f"Supervisor restart deferred: {supervisor_restart}"
                        )
                        continue

                    if result.get("restart_after_result"):
                        self._write_active_task_state(
                            task,
                            "WAITING_HANDOFF",
                            activation_pending=bool(result.get("activation_pending")),
                            result_response=submit_resp or {},
                        )
                        handoff = self._perform_update_handoff_if_ready()
                        if handoff.get("ok"):
                            break
                        self.logger.warning(f"Update handoff deferred: {handoff}")
                        continue

                    if not self._release_local_task_after_commit(task):
                        self._write_active_task_state(task, "RESULT_QUEUED", result_response=submit_resp or {})

                    # Self-reflection
                    mem_t, mem_a = self._get_memory_full()
                    model_calls = self.model_valve.calls_for_task(task_id)
                    metrics = {
                        "cpu_pct": self._get_cpu(), "mem_avail_gb": mem_a,
                        "model_calls_this_task": model_calls,
                        "hub_push_failures": self.hub_valve.consecutive_push_failures,
                    }
                    reflection = self.reflection.reflect(task_id, result, metrics, self.model_valve)

                    # Act on reflection — 区分模型 cooldown 与 worker cooldown
                    if reflection["next_action"] == "model_cooldown":
                        # 仅冻结模型非必要调用，worker 继续运行
                        self.model_valve.enter_model_cooldown(
                            f"idle_loop_detected_task_{task_id}"
                        )
                        # 将空转原因写入 evidence
                        idle_evidence = self.evidence_dir / f"model_idle_{task_id}_{self.node_id}.json"
                        idle_data = {
                            "event": "model_cooldown",
                            "task_id": task_id,
                            "node_id": self.node_id,
                            "reason": "model_calls_without_evidence",
                            "model_calls": model_calls,
                            "timestamp": now_iso(),
                        }
                        idle_evidence.write_text(json.dumps(idle_data, indent=2, ensure_ascii=False))
                        self.upload_evidence(task_id, str(idle_evidence), "model_idle_report")
                        self.logger.info(f"Worker continues in {self.load_valve.current_mode.value} — model channel cooling")
                    elif reflection["next_action"] == "cooldown":
                        # 仅资源/中枢压力触发 worker 整体 cooldown
                        self.load_valve.start_round(LoadMode.COOLDOWN)
                        self._last_cooldown_time = now_iso()
                        time.sleep(self.load_valve.rest_minutes() * 60)
                        self.model_valve.exit_model_cooldown()
                    elif reflection["next_action"] == "degrade":
                        self.load_valve.start_round(LoadMode.LIGHT)
                else:
                    time.sleep(self.config.get("task_poll_interval_sec", 30))
        except StateCustodyError:
            self._active_state_recovery_held = True
            self.logger.error("Active result custody HELD; no task claim or automatic replay")
            while self._running:
                time.sleep(self.config.get("task_poll_interval_sec", 30))
        except KeyboardInterrupt:
            self.logger.info("Shutdown requested")
        finally:
            self.shutdown()

    def shutdown(self):
        from qf_resource_observer_custody_r6 import retire
        retire(self)
        self._running = False
        if self._heartbeat_thread and self._heartbeat_thread.is_alive():
            self._heartbeat_thread.join(timeout=5)
        self._write_runtime_identity("stopped")
        self._release_instance_lock()
        self.logger.info("Worker stopped")

    def _consume_versioned_cost_originals(self, capsule_raw, *, original_authority, stored_receipt,
                                         settlement_raw=None, settlement_receipt=None):
        """Trusted custody caller only, not a task-param or execution dispatch entry.

        Hub authenticates the same original authority/receipt and calls the same
        artifact consumer. Recovery never substitutes this Worker's new generation.
        """
        from qf_native_execution_artifact import recover_versioned_cost_capsule, settle_versioned_cost_originals
        if settlement_raw is not None or settlement_receipt is not None:
            return settle_versioned_cost_originals(capsule_raw, settlement_raw,
                original_authority=original_authority, capsule_receipt=stored_receipt,
                report_receipt=settlement_receipt)
        return recover_versioned_cost_capsule(capsule_raw, original_authority=original_authority,
                                             original_receipt=stored_receipt)

    def _execute_normal_run_source_recovery(self, task_id, params, task=None):
        from qf_normal_run_source_recovery import (
            CAPSULE_TYPE, recover_sources, require, validate_request,
        )
        context = getattr(self, "_current_claim_context", None)
        try:
            require(isinstance(task, dict) and isinstance(context, dict)
                    and task.get("task_type") == "freqtrade_original_export_recovery"
                    and task.get("task_id") == task_id == context.get("task_id")
                    and self.config.get("current_task") == task_id
                    and task.get("params") == params, "active_task_context")
            for key in ("claim_id", "lease_token", "worker_generation"):
                value = context.get(key)
                require(isinstance(value, str) and bool(value.strip())
                        and value == task.get(key), "active_claim_context")
            require(context["worker_generation"] == self._runtime_instance_id,
                    "current_generation")
            claim = {key: context[key] for key in
                     ("task_id", "claim_id", "worker_generation")}
            validate_request(params, self.node_id, claim)
        except (ValueError, KeyError, TypeError) as exc:
            code = str(exc) if str(exc).startswith("normal_source_recovery:") else "recovery_invalid_envelope"
            return {"status": "failed", "task_id": task_id, "node_id": self.node_id,
                    "summary": code, "evidence_count": 0,
                    "details": {"failure_reason": code, "engine_started": False,
                                "economic_rerun": False, "recovery_read_started": False}}
        try:
            evidence, capsule = recover_sources(
                params, node_id=self.node_id, maintenance_claim=claim,
                results_root=self._freqtrade_layout({})["backtest_results_path"],
                evidence_root=self.evidence_dir,
            )
            evidence.update(status_ok=True, result_status="success")
            if capsule is not None:
                path = self.evidence_dir / ("native_source_recovery_" + evidence["source_pins"]["capsule"] + ".zip")
                temporary = path.with_name(path.name + "." + uuid.uuid4().hex + ".partial")
                try:
                    with temporary.open("xb") as handle:
                        handle.write(capsule)
                        handle.flush()
                        os.fsync(handle.fileno())
                    os.replace(temporary, path)
                finally:
                    temporary.unlink(missing_ok=True)
                upload = self.upload_evidence(task_id, str(path), CAPSULE_TYPE)
                evidence["source_capsule_upload"] = upload
                if not self._original_export_recovery_upload_ok(upload):
                    evidence.update(status_ok=False, result_status="partial",
                                    failure_reason="source_capsule_current_claim_receipt_missing")
        except Exception as exc:
            # Bound errors to diagnostic classes, never arbitrary exception text.
            code = str(exc) if isinstance(exc, ValueError) and str(exc).startswith("normal_source_recovery:") else "source_recovery_" + type(exc).__name__
            evidence = {"schema_version": "normal_run_source_recovery_evidence_v2",
                        "status_ok": False, "result_status": "failed",
                        "failure_reason": code, "maintenance_claim": claim}
        evidence.update(engine_started=False, economic_rerun=False, model_called=False,
                        no_trading_started=True, external_fetch_allowed=False)
        result = self._finalize_light_evidence(task_id, "freqtrade_original_export_recovery", evidence)
        if not self._original_export_recovery_upload_ok(result.get("upload")):
            result["status"] = "partial" if result["status"] == "success" else result["status"]
            evidence.update(status_ok=False, result_status=result["status"],
                            failure_reason="source_receipt_current_claim_receipt_missing")
            self._safe_write_json(Path(result["evidence_file"]), evidence)
        return result


# ── CLI ──────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description=f"Local Worker Client V{VERSION}")
    parser.add_argument("-c", "--config", default="worker_config.json", help="Config file path")
    parser.add_argument("--once", action="store_true", help="Register + heartbeat once then exit")
    args = parser.parse_args()

    worker = LocalWorker(args.config)
    def _sig(sig, frame): worker.logger.info(f"Signal {sig}, shutting down..."); worker.shutdown(); sys.exit(0)
    signal.signal(signal.SIGINT, _sig); signal.signal(signal.SIGTERM, _sig)

    if args.once:
        worker.register(); worker.heartbeat(); worker.logger.info("Done."); return
    worker.run()

if __name__ == "__main__":
    main()
