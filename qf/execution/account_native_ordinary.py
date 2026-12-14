"""Ordinary strategy path on the original worker/EntryGuard, shared Root gate.

Wait before the old signal INSERT, not after execute_entry or create_order.
No second order client, loop, account database, signal mutation or trade tag.
"""
from contextlib import closing, contextmanager
from contextvars import ContextVar
from datetime import datetime,timedelta,timezone
from decimal import Decimal,InvalidOperation
import hashlib,json,os,re,sqlite3,threading
from math import isfinite
from pathlib import Path
from tempfile import TemporaryDirectory
from types import MappingProxyType,SimpleNamespace
from executor.account_native_client import WorkerPermit,atomic_bytes,check_entry_control,need,h,read_fixed,read_fixed_bytes
from executor.daily_probe_ctl import Blocked,encoded,utc,stamp
from executor.daily_native_bridge import WorkerLease,read_protected
from executor.position_policy import is_dynamic

# Filled only in Main's fixed, reviewed release after the real signed TEST
# package arrives. Not a request/control/config flag. None enables no incident.
INCIDENT_TARGET_PACKAGE_SHA256='7ef78b4d8f343bdf0ca0b4d2dfab7d28577f44cbc1c318bb1f3c63df62fd31fe'


class RuleWarmupUnavailable(Blocked):
    def __init__(self, rows, required, market_sha256):
        super().__init__('live_rule_candle_warmup')
        self.evidence = {'rows': rows, 'startup_candle_count': required, 'market_sha256': market_sha256}


def _timed_exit_matches(authority, pin, pair, trade_id, position, target, boundary, now):
    """Check only-reduce geometry against the protected timed observation."""
    return (type(authority) is dict and h(authority) == pin
            and authority['pair'] == pair and type(trade_id) is int and authority['trade_id'] == trade_id
            and Decimal(authority['holding']) == Decimal(position)
            and Decimal(authority['target_quantity']) == Decimal(target)
            and authority['boundary'] == boundary and utc(authority['due_at']) <= now
            and 0 <= Decimal(target) < Decimal(position)
            and Decimal(position)-Decimal(target) == Decimal(authority['quantity']))


def fixed_incident_target(binding):
    package=INCIDENT_TARGET_PACKAGE_SHA256
    if package is None:return False
    need(type(package) is str and re.fullmatch('[0-9a-f]{64}',package),'ordinary_incident_source_pin_invalid')
    # Same existing Consumer.prepare identity, no source_commit/hash cycle.
    run='dry-'+hashlib.sha256((package+':freqtrade2026.9:v1').encode()).hexdigest()[:32]
    package_match=binding['package_sha256']==package;run_match=binding['run_id']==run
    need(package_match==run_match,'ordinary_incident_fixed_target_binding_mismatch')
    return package_match


def merge_closed_candle_pages(older_raw, older_native, recent_raw, recent_native, boundary):
    """Bind overlapping venue pages to their SDK parses at one closed hour."""
    hour = 3_600_000
    need(type(boundary) is int and boundary > 0 and boundary % hour == 0,
         'live_rule_history_boundary')

    def page(raw, native):
        need(type(raw) is list and type(native) is list and len(raw) == len(native) and raw,
             'live_rule_history_page')
        selected = {}
        last = None
        for original, parsed in zip(raw, native):
            need(type(original) is list and len(original) >= 11 and type(parsed) is list and len(parsed) == 6
                 and type(original[0]) is int and original[0] <= boundary and original[0] % hour == 0
                 and parsed[0] == original[0]
                 and type(original[6]) is int and original[6] == original[0] + hour - 1
                 and (last is None or original[0] - last == hour), 'live_rule_history_grid')
            last = original[0]
            try:
                values = tuple(float(value) for value in original[1:6])
                parsed_values = tuple(float(value) for value in parsed[1:6])
                need(values == parsed_values and all(isfinite(value) for value in values)
                     and 0 < values[2] <= min(values[0], values[3]) <= max(values[0], values[3]) <= values[1]
                     and values[4] >= 0, 'live_rule_history_values')
            except (TypeError, ValueError, OverflowError) as error:
                raise Blocked('live_rule_history_values') from error
            if original[0] < boundary:
                selected[original[0]] = (tuple(original[:11]), (original[0], *values))
        return selected

    older, recent = page(older_raw, older_native), page(recent_raw, recent_native)
    overlap = older.keys() & recent.keys()
    need(boundary-hour in recent and overlap and all(older[key] == recent[key] for key in overlap),
         'live_rule_history_overlap')
    combined = {**older, **recent}
    ordered = sorted(combined)
    need(0 < len(ordered) <= 1500 and ordered[-1] == boundary - hour
         and all(right-left == hour for left,right in zip(ordered,ordered[1:])), 'live_rule_history_grid')
    return tuple(combined[key][1] for key in ordered)

def closed_flow_rows(raw, native, boundary):
    hour = 3_600_000
    begin = boundary - 96 * hour
    rows = [row for row in raw if isinstance(row, list) and len(row) >= 11
            and type(row[0]) is int and begin <= row[0] < boundary]
    if [row[0] for row in rows] != list(range(begin, boundary, hour)):
        return None
    if not isinstance(native, list):
        return None
    closes = {row[0]: row[4] for row in native if isinstance(row, list) and len(row) == 6
              and type(row[0]) is int}
    if len(closes) != len(native):
        return None
    result = []
    for row in rows:
        opened = row[0]
        values = row[4], row[7], row[10]
        if any(type(value) not in (int, float, str) for value in values):
            return None
        try:
            close, quote, taker_buy = map(float, values)
        except (TypeError, ValueError, OverflowError):
            return None
        if (type(row[6]) is not int or row[6] != opened + hour - 1
                or not all(map(isfinite, (close, quote, taker_buy)))
                or close <= 0 or not 0 <= taker_buy <= quote or closes.get(opened) != close):
            return None
        result.append((opened, close, quote, taker_buy))
    return tuple(result)


def closed_panel_rows(raw, native, boundary):
    """Prove the extra fields of the same selected native hourly candles."""
    hour = 3_600_000
    if not isinstance(native, list):
        return None
    closed = [row for row in raw if type(row) is list and row and type(row[0]) is int and row[0] < boundary]
    selected = [row for row in native if type(row) is list and row and type(row[0]) is int and row[0] < boundary]
    if not closed or len(closed) != len(selected) or len(closed) > 1500:
        return None
    timeline = range(boundary-hour*len(closed),boundary,hour)
    result = []
    for opened, original, candle in zip(timeline,closed,selected):
        if (len(original) < 11 or len(candle) != 6 or original[0] != opened or candle[0] != opened
                or type(original[6]) is not int or original[6] != opened+hour-1):
            return None
        try:
            prices = tuple(float(raw_value) for raw_value in original[1:6])
            quote, count, taker = (Decimal(str(original[index])) for index in (7,8,10))
            if (prices != tuple(candle[1:]) or not all(isfinite(value) for value in prices)
                    or min(prices[:4]) <= 0 or prices[2] > prices[1] or prices[4] < 0
                    or not all(value.is_finite() and 0 <= value < 10**24 for value in (quote,count,taker))
                    or count != count.to_integral_value() or taker > quote or (not count and quote)):
                return None
            # Preserve exchange decimal precision through hashing and producer replay.
            result.append((opened,str(quote),int(count),str(taker)))
        except (TypeError,ValueError,ArithmeticError):
            return None
    return tuple(result)


class ClosedPanelWitness:
    """Keep original feature data per hour and quarantine differing overlap."""

    def __init__(self):
        self.hour = None
        self.rows = {}
        self.conflicts = set()

    def capture(self, pair, boundary, raw, native):
        if self.hour != boundary:
            self.hour = boundary
            self.rows.clear()
            self.conflicts.clear()
        if pair in self.conflicts:
            return
        rows = closed_panel_rows(raw,native,boundary)
        old = self.rows.get(pair)
        if rows is None and old is None:
            return
        overlap = min(len(old or ()),len(rows or ()))
        if rows is None or (overlap and old[-overlap:] != rows[-overlap:]):
            self.rows.pop(pair,None)
            self.conflicts.add(pair)
        elif old is None or len(rows) > len(old):
            self.rows[pair] = rows


def _strict_chunk_error_body(response):
    """Read one bounded HTTP/1.1 chunked body; reject unprovable framing."""
    from http.client import HTTPResponse
    import time
    if not isinstance(response, HTTPResponse) or response.version != 11 or response.chunked is not True:
        raise ValueError('chunk_transport')
    raw = response.fp
    if raw is None or not hasattr(raw, 'read1') or not hasattr(raw, 'raw') or not hasattr(raw.raw, '_sock'):
        raise ValueError('chunk_transport')
    sock = raw.raw._sock
    previous_timeout = sock.gettimeout()
    deadline = time.monotonic() + 3.0
    total = 0
    def read(n):
        nonlocal total
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError('chunk_deadline')
        if total >= 131_072:
            raise ValueError('chunk_wire_limit')
        sock.settimeout(remaining)
        part = raw.read1(min(n, 131_072-total))
        if not part:
            raise EOFError('chunk_truncated')
        total += len(part)
        return part
    def exact(n):
        result = bytearray()
        while len(result) < n:
            result.extend(read(n-len(result)))
        return bytes(result)
    def line():
        result = bytearray()
        while len(result) <= 8192:
            result.extend(read(1))
            if result.endswith(b'\r\n'):
                return bytes(result[:-2])
            if result[-1:] == b'\n':
                raise ValueError('chunk_line')
        raise ValueError('chunk_line_limit')
    body = bytearray()
    try:
        while True:
            header = line()
            if len(header) > 8 or not re.fullmatch(b'[0-9A-Fa-f]+', header):
                raise ValueError('chunk_size')
            size = int(header, 16)
            if size > 65_536-len(body):
                raise ValueError('chunk_body_limit')
            if size == 0:
                while True:
                    trailer = line()
                    if not trailer:
                        return bytes(body)
                    name, separator, value = trailer.partition(b':')
                    if (not separator or not re.fullmatch(rb"[!#$%&'*+.^_`|~0-9A-Za-z-]+", name)
                            or any((byte < 32 and byte != 9) or byte == 127 for byte in value)):
                        raise ValueError('chunk_trailer')
            body.extend(exact(size))
            if exact(2) != b'\r\n':
                raise ValueError('chunk_separator')
    finally:
        sock.settimeout(previous_timeout)


import http.client,io,socket,ssl,time

class _HistoryResolver:
    def __init__(self,lookup=None,ttl=60,negative_ttl=1):
        self.lookup=lookup or socket.getaddrinfo;self.ttl=ttl;self.negative_ttl=negative_ttl
        self.lock=threading.Lock();self.records={};self.calls={};self.active=0
    def resolve(self,host,port,deadline):
        key=(host,port)
        with self.lock:
            rec=self.records.get(key)
            stale = rec is not None and not rec['event'].is_set() and time.monotonic()-rec['started'] >= 5
            expired = rec is not None and rec['event'].is_set() and time.monotonic()-rec['at'] >= (self.negative_ttl if rec['error'] else self.ttl)
            if (rec is None or stale or expired) and self.active < 2:
                rec={'event':threading.Event(),'value':None,'error':None,'at':0,'started':time.monotonic()}
                self.records[key]=rec;self.calls[key]=self.calls.get(key,0)+1
                self.active += 1
                def work(target=rec):
                    try:target['value']=self.lookup(host,port,type=socket.SOCK_STREAM)
                    except Exception as exc:target['error']=type(exc).__name__
                    finally:
                        target['at']=time.monotonic();target['event'].set()
                        with self.lock:self.active -= 1
                try:threading.Thread(target=work,daemon=True).start()
                except Exception as exc:
                    self.active -= 1
                    rec['error']=type(exc).__name__;rec['at']=time.monotonic();rec['event'].set()
            if rec is None:return None,'DNS_BUSY'
        wait=max(0,min(.75,deadline-time.monotonic()))
        if not rec['event'].wait(wait):return None,'DNS_PENDING'
        if rec['error']:return None,'DNS_FAILED'
        if time.monotonic()-rec['at']>=self.ttl:return None,'DNS_EXPIRED'
        return rec['value'],None

class _HistoryDeadlineReader(io.RawIOBase):
    def __init__(self,sock,deadline):self.sock=sock;self.deadline=deadline
    def readable(self):return True
    def readinto(self,buf):
        remaining=self.deadline-time.monotonic()
        if remaining<=0:raise TimeoutError('deadline')
        self.sock.settimeout(min(2,remaining));return self.sock.recv_into(buf)

class _HistorySocketAdapter:
    def __init__(self,sock,deadline):self.sock=sock;self.deadline=deadline
    def makefile(self,mode):return io.BufferedReader(_HistoryDeadlineReader(self.sock,self.deadline))

def _history_strict_chunks(raw,limit):
    wire_limit=4_100_000 if limit==2_000_000 else 131_072
    total=0;body=bytearray()
    def read(n):
        nonlocal total
        if total>=wire_limit:raise ValueError('wire_limit')
        part=raw.read1(min(n,wire_limit-total))
        if not part:raise EOFError('truncated')
        total+=len(part);return part
    def exact(n):
        out=bytearray()
        while len(out)<n:out.extend(read(n-len(out)))
        return bytes(out)
    def line():
        out=bytearray()
        while len(out)<=8192:
            out.extend(read(1))
            if out.endswith(b'\r\n'):return bytes(out[:-2])
            if out[-1:]==b'\n':raise ValueError('line')
        raise ValueError('line_limit')
    while True:
        header=line()
        if len(header)>8 or not re.fullmatch(b'[0-9A-Fa-f]+',header):raise ValueError('size')
        size=int(header,16)
        if size>limit-len(body):raise ValueError('body_limit')
        if size==0:
            while True:
                trailer=line()
                if not trailer:return bytes(body)
                name,sep,value=trailer.partition(b':')
                if not sep or not re.fullmatch(rb"[!#$%&'*+.^_`|~0-9A-Za-z-]+",name) or any((b<32 and b!=9) or b==127 for b in value):
                    raise ValueError('trailer')
        body.extend(exact(size))
        if exact(2)!=b'\r\n':raise ValueError('separator')


_HISTORY_HOST = 'fapi.binance.com'
_HISTORY_RESOLVER = _HistoryResolver(ttl=60)


class _HistoryNotIssued(Exception):
    """The protected history request was stopped before its first HTTP write."""


def _history_connect(addresses, deadline):
    """Establish verified TLS without sending any HTTP application bytes."""
    sock = None
    try:
        for family, kind, proto, _, address in addresses:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError('history_connect_deadline')
            candidate = None
            try:
                candidate = socket.socket(family, kind, proto)
                candidate.settimeout(min(2, remaining))
                candidate.connect(address)
                sock = candidate
                break
            except OSError:
                if candidate is not None:
                    candidate.close()
        if sock is None:
            raise ConnectionError('history_connect_failed')
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError('history_tls_deadline')
        sock.settimeout(min(2, remaining))
        sock = ssl.create_default_context().wrap_socket(sock, server_hostname=_HISTORY_HOST)
        return sock
    except BaseException:
        if sock is not None:
            sock.close()
        raise

class ClosedHistoryPrefetch:
    """Fetch only old public candles before the next native decision window."""

    lead_ms = 120_000
    _instance_lock = threading.Lock()
    _instance = None

    def __init__(self, markets, candle_limit, clock_ms, plan, *, fetch=None, state_dir=None):
        self.markets = dict(markets)
        self.limit = candle_limit
        self.clock_ms, self.plan = clock_ms, plan
        self._uses_default_fetch = fetch is None
        self.fetch = fetch or self._public_fetch
        self.state_dir = Path(state_dir) if state_dir is not None else None
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread = None
        self._entries, self._attempted = {}, {}
        self._rate_blocked = set()
        self._claim_priors = {}

    def _path(self, pair):
        return self.state_dir / ('closed_history_prefetch_' + h(pair) + '.json')

    def _claim_already_unavailable(self, pair, boundary):
        """Skip an obviously unavailable claim; the later locked claim decides."""
        if self.state_dir is None:
            return False
        try:
            prior = read_fixed(self.state_dir / ('closed_history_attempt_' + h(pair) + '.json'),
                               os.geteuid(), 4096)
            return (type(prior) is not dict or set(prior) != {'pair','boundary'}
                    or prior['pair'] != pair or type(prior['boundary']) is not int
                    or prior['boundary'] <= 0 or prior['boundary'] % 3_600_000
                    or prior['boundary'] >= boundary)
        except FileNotFoundError:
            return False
        except Exception:
            return True

    def _claim_request(self, pair, boundary):
        """Persist a bounded per-pair attempt before a public request leaves."""
        if type(boundary) is not int or boundary <= 0 or boundary % 3_600_000:
            return False
        if self.state_dir is None:
            return True  # Isolated injection; live binding provides a state directory.
        import fcntl, stat
        fd = None
        try:
            if not self.state_dir.is_absolute() or self.state_dir.resolve() != self.state_dir:
                return False
            lock = self.state_dir / 'closed_history_attempt.lock'
            fd = os.open(lock, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
            meta = os.fstat(fd)
            if (not stat.S_ISREG(meta.st_mode) or meta.st_uid != os.geteuid()
                    or meta.st_nlink != 1 or meta.st_mode & 0o022):
                return False
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            path = self.state_dir / ('closed_history_attempt_' + h(pair) + '.json')
            prior = None
            try:
                prior = read_fixed(path, os.geteuid(), 4096)
                if (type(prior) is not dict or set(prior) != {'pair', 'boundary'}
                        or prior['pair'] != pair or type(prior['boundary']) is not int
                        or prior['boundary'] <= 0 or prior['boundary'] % 3_600_000):
                    return False
                if prior['boundary'] >= boundary:
                    return False
            except FileNotFoundError:
                pass
            atomic_bytes(path, encoded({'pair': pair, 'boundary': boundary}).encode(), maximum=4096)
            self._claim_priors[(pair, boundary)] = prior
            return True
        except Exception:
            return False  # An unknown or unwritable attempt never authorizes another fetch.
        finally:
            if fd is not None:
                os.close(fd)

    def _release_unissued_claim(self, pair, boundary):
        """Release only when this lease knows the request was not issued."""
        if self.state_dir is None:
            return
        try:
            key = (pair, boundary)
            if key not in self._claim_priors:
                return
            prior = self._claim_priors.pop(key)
            path = self.state_dir / ('closed_history_attempt_' + h(pair) + '.json')
            if read_fixed(path, os.geteuid(), 4096) != {'pair': pair, 'boundary': boundary}:
                return
            if prior is not None:
                atomic_bytes(path, encoded(prior).encode(), maximum=4096)
            else:
                path.unlink()
                fd = os.open(self.state_dir, os.O_RDONLY | getattr(os, 'O_DIRECTORY', 0))
                try:
                    os.fsync(fd)
                finally:
                    os.close(fd)
        except Exception:
            pass  # An uncertain release cannot authorize a repeat.

    @contextmanager
    def _request_lease(self):
        """Serialize optional public prefetch, including rate-limit persistence."""
        if self.state_dir is None:
            yield True  # Test injection; live binding supplies the state directory.
            return
        import fcntl, stat
        fd = None
        acquired = False
        try:
            if self.state_dir.is_absolute() and self.state_dir.resolve() == self.state_dir:
                fd = os.open(self.state_dir / 'closed_history_io.lock',
                             os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
                meta = os.fstat(fd)
                if (stat.S_ISREG(meta.st_mode) and meta.st_uid == os.geteuid()
                        and meta.st_nlink == 1 and not meta.st_mode & 0o022):
                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    acquired = True
        except Exception:
            acquired = False
        try:
            yield acquired
        finally:
            if fd is not None:
                os.close(fd)

    def _persist(self, record):
        if self.state_dir is None:
            return
        body = dict(record, raw=[list(row) for row in record['raw']])
        atomic_bytes(self._path(record['pair']), encoded(dict(body, record_sha256=h(body))).encode(),
                     maximum=2_100_000)

    def _rate_guard(self):
        if self.state_dir is None:
            return False
        if os.path.lexists(self.state_dir / 'closed_history_uncertain.json'):
            return True  # An unresolved public request cannot be assumed unthrottled.
        try:
            value = read_fixed(self.state_dir / 'closed_history_rate_guard.json', os.geteuid(), 4096)
            return (type(value) is not dict or type(value.get('until_ms')) is not int
                    or self.clock_ms() < value['until_ms'])
        except FileNotFoundError:
            return False
        except Exception:
            return True  # A damaged guard cannot grant new public requests.

    def status(self):
        """Report guards only; CLEAR does not certify source or page availability."""
        if self.state_dir is None:
            return {'state':'UNCONFIGURED'}
        try:
            if (not self.state_dir.is_absolute() or self.state_dir.resolve() != self.state_dir
                    or not self.state_dir.is_dir()):
                return {'state':'STATUS_UNAVAILABLE'}
            path = self.state_dir / 'closed_history_uncertain.json'
            if os.path.lexists(path):
                intent = read_fixed(path, os.geteuid(), 4096)
                if (type(intent) is not dict or set(intent) != {'pair','boundary','revision_sha256',
                        'required','since','request_id'} or type(intent.get('pair')) is not str
                        or intent['pair'] not in self.markets or type(intent.get('boundary')) is not int
                        or intent['boundary'] <= 0 or intent['boundary'] % 3_600_000
                        or type(intent.get('revision_sha256')) is not str
                        or not re.fullmatch('[0-9a-f]{64}', intent['revision_sha256'])
                        or type(intent.get('required')) is not int or intent['required'] <= self.limit-1
                        or type(intent.get('since')) is not int
                        or intent['since'] != intent['boundary']-(intent['required']+1)*3_600_000
                        or type(intent.get('request_id')) is not str
                        or not re.fullmatch('[0-9a-f]{32}', intent['request_id'])):
                    return {'state':'STATUS_UNAVAILABLE'}
                return {'state':'UNKNOWN_PENDING', 'pair':intent['pair'],
                        'boundary':intent['boundary'], 'request_id':intent['request_id']}
            try:
                guard = read_fixed(self.state_dir / 'closed_history_rate_guard.json', os.geteuid(), 4096)
                guard_present = True
            except FileNotFoundError:
                guard = None
                guard_present = False
            if guard_present:
                if (type(guard) is not dict or type(guard.get('until_ms')) is not int
                        or type(guard.get('status')) is not int or guard['status'] not in (403,418,429,503)):
                    return {'state':'STATUS_UNAVAILABLE'}
                if self.clock_ms() < guard['until_ms']:
                    return {'state':'RATE_LIMITED', 'until_ms':guard['until_ms'], 'status':guard['status']}
            # Recheck the marker after reading the guard; this is an observation,
            # not a synchronization or permission decision.
            if os.path.lexists(path):
                return {'state':'STATUS_UNAVAILABLE'}
            return {'state':'CLEAR'}
        except Exception:
            return {'state':'STATUS_UNAVAILABLE'}

    def _persist_rate_guard(self, boundary, error, intent=None):
        if self.state_dir is None:
            return True
        retry = error.headers.get('Retry-After') if error.headers else None
        until = boundary
        if type(retry) is str and len(retry) <= 10 and retry.isdecimal():
            until = max(until, self.clock_ms()+int(retry)*1000)
        elif error.code == 418:
            # Without a ban expiry, no later automated request is justified.
            until = 2**63-1
        path = self.state_dir / 'closed_history_rate_guard.json'
        with self._instance_lock:
            try:
                prior = read_fixed(path, os.geteuid(), 4096)
                if type(prior.get('until_ms')) is not int:
                    return False  # A damaged guard remains closed.
                until = max(until, prior['until_ms'])
            except FileNotFoundError:
                pass
            except Exception:
                return False
            record = {'until_ms':until, 'status':error.code}
            if intent is not None:
                record.update({'intent_sha256':h(intent), 'boundary':boundary})
            atomic_bytes(path, encoded(record).encode(), maximum=4096)
            return True

    def _begin_uncertain(self, pair, boundary, pin, required, since):
        intent = {'pair':pair, 'boundary':boundary, 'revision_sha256':pin,
                  'required':required, 'since':since, 'request_id':os.urandom(16).hex()}
        if self.state_dir is None:
            return intent
        path = self.state_dir / 'closed_history_uncertain.json'
        try:
            if os.path.lexists(path):
                return None
            atomic_bytes(path, encoded(intent).encode(), maximum=4096)
            return intent
        except Exception:
            return None

    def _finish_uncertain(self, intent):
        if self.state_dir is None:
            return True
        path = self.state_dir / 'closed_history_uncertain.json'
        try:
            if read_fixed(path, os.geteuid(), 4096) != intent:
                return False
            path.unlink()
            fd = os.open(self.state_dir, os.O_RDONLY | getattr(os, 'O_DIRECTORY', 0))
            try:
                os.fsync(fd)
            finally:
                os.close(fd)
            return True
        except Exception:
            return False

    def _recover_uncertain_page(self):
        """Resolve a completed request only from its exact protected page."""
        if self.state_dir is None:
            return
        try:
            intent = read_fixed(self.state_dir / 'closed_history_uncertain.json', os.geteuid(), 4096)
            if (type(intent) is not dict or set(intent) != {'pair','boundary','revision_sha256',
                    'required','since','request_id'} or type(intent['request_id']) is not str
                    or not re.fullmatch('[0-9a-f]{32}', intent['request_id'])
                    or type(intent['pair']) is not str or not intent['pair']
                    or type(intent['revision_sha256']) is not str
                    or not re.fullmatch('[0-9a-f]{64}', intent['revision_sha256'])
                    or type(intent['boundary']) is not int or intent['boundary'] <= 0
                    or intent['boundary'] % 3_600_000 or type(intent['required']) is not int
                    or type(intent['since']) is not int):
                return
            pair, boundary = intent['pair'], intent['boundary']
            value = read_fixed(self._path(pair), os.geteuid(), 2_100_000)
            proof = value.pop('record_sha256')
            raw = value['raw']
            if (h(value) != proof or any(value.get(k) != intent[k] for k in intent)
                    or type(value.get('market_id')) is not str
                    or not re.fullmatch('[A-Z0-9]{3,30}', value['market_id'])
                    or intent['required'] <= self.limit-1 or intent['required'] > min(1499, 2*self.limit-3)
                    or intent['since'] != boundary-(intent['required']+1)*3_600_000
                    or type(value.get('observed_ms')) is not int
                    or not boundary-self.lead_ms <= value['observed_ms'] < boundary
                    or self.clock_ms() < value['observed_ms']
                    or type(raw) is not list or not raw or any(type(row) is not list for row in raw)):
                return
            if not self._finish_uncertain(intent):
                return
            # The original receipt resolves the old request independently of
            # today's plan. Only the matching current plan may consume its page.
            initial = self.plan()
            if (type(initial) is tuple and len(initial) == 2 and type(initial[1]) is dict
                    and initial[0] == intent['revision_sha256'] and pair in initial[1]
                    and type(initial[1][pair]) is int and initial[1][pair] > self.limit-1
                    and self.markets.get(pair) == value['market_id'] and self.plan() == initial
                    and boundary-self.lead_ms <= self.clock_ms() < boundary+3_600_000):
                value['raw'] = tuple(tuple(row) for row in raw)
                with self._lock:
                    self._entries[(boundary,pair,intent['revision_sha256'],intent['required'])] = value
        except Exception:
            return  # Missing or inconsistent original remains UNKNOWN.

    def _recover_uncertain_guard(self):
        """Clear only a rate-limit receipt bound to the exact interrupted request."""
        if self.state_dir is None:
            return
        try:
            intent = read_fixed(self.state_dir / 'closed_history_uncertain.json', os.geteuid(), 4096)
            guard = read_fixed(self.state_dir / 'closed_history_rate_guard.json', os.geteuid(), 4096)
            if (type(intent) is not dict or set(intent) != {'pair','boundary','revision_sha256',
                    'required','since','request_id'} or type(intent['boundary']) is not int
                    or type(intent['request_id']) is not str
                    or not re.fullmatch('[0-9a-f]{32}', intent['request_id'])
                    or type(guard) is not dict or guard.get('intent_sha256') != h(intent)
                    or guard.get('boundary') != intent['boundary']
                    or type(guard.get('status')) is not int or guard['status'] not in (403,418,429,503)
                    or type(guard.get('until_ms')) is not int or guard['until_ms'] < intent['boundary']):
                return
            self._finish_uncertain(intent)
        except Exception:
            return  # An absent, stale or inconsistent receipt remains UNKNOWN.

    def restore(self, boundary):
        """Restore only the current signed plan and exact pre-boundary public page."""
        if (self.state_dir is None or type(boundary) is not int
                or not boundary-self.lead_ms <= self.clock_ms() < boundary+3_600_000):
            return
        try:
            excluded = set()
            uncertain = self.state_dir / 'closed_history_uncertain.json'
            if os.path.lexists(uncertain):
                intent = read_fixed(uncertain, os.geteuid(), 4096)
                if (type(intent) is not dict or set(intent) != {'pair','boundary','revision_sha256',
                        'required','since','request_id'} or type(intent['pair']) is not str
                        or intent['pair'] not in self.markets or type(intent['request_id']) is not str
                        or not re.fullmatch('[0-9a-f]{32}', intent['request_id'])
                        or type(intent['revision_sha256']) is not str
                        or not re.fullmatch('[0-9a-f]{64}', intent['revision_sha256'])
                        or type(intent['boundary']) is not int or intent['boundary'] <= 0
                        or intent['boundary'] % 3_600_000 or type(intent['required']) is not int
                        or intent['required'] <= self.limit-1 or type(intent['since']) is not int
                        or intent['since'] != intent['boundary']-(intent['required']+1)*3_600_000):
                    return
                excluded.add(intent['pair'])
            initial = self.plan()
            pin, requirements = initial
            if type(pin) is not str or not re.fullmatch('[0-9a-f]{64}', pin) or type(requirements) is not dict:
                return
            for pair, required in sorted(requirements.items()):
                if (pair in excluded or type(required) is not int
                        or required <= self.limit-1 or pair not in self.markets):
                    continue
                try:
                    value = read_fixed(self._path(pair), os.geteuid(), 2_100_000)
                    proof = value.pop('record_sha256')
                    raw = value['raw']
                    recorded_required = value['required']
                    # The current maximum may have grown after the original
                    # decision. Restore the same page; each rule checks its own window.
                    if (h(value) != proof or value['pair'] != pair or value['market_id'] != self.markets[pair]
                            or value['boundary'] != boundary or value['revision_sha256'] != pin
                            or type(recorded_required) is not int or recorded_required <= self.limit-1
                            or value['since'] != boundary-(recorded_required+1)*3_600_000
                            or type(value['observed_ms']) is not int
                            or not boundary-self.lead_ms <= value['observed_ms'] < boundary
                            or self.clock_ms() < value['observed_ms']
                            or type(raw) is not list or not raw or any(type(row) is not list for row in raw)
                            or self.plan() != initial):
                        continue
                    value['raw'] = tuple(tuple(row) for row in raw)
                    with self._lock:
                        self._entries[(boundary,pair,pin,recorded_required)] = value
                except (OSError, ValueError, KeyError, TypeError, AttributeError, Blocked):
                    continue
        except Exception:
            # Optional recovery must never stop the native worker from starting.
            return

    @staticmethod
    def _public_fetch(symbol, since, limit, *, addresses=None, prepared=None, send_guard=None):
        """One bounded HTTPS fetch; any uncertain failure remains guarded."""
        import urllib.parse
        from email.message import Message
        from urllib.error import HTTPError

        host = _HISTORY_HOST
        query = urllib.parse.urlencode({'symbol':symbol, 'interval':'1h', 'startTime':since, 'limit':limit})
        path = '/fapi/v1/klines?' + query
        if prepared is None:
            deadline = time.monotonic() + 3
            if addresses is None:
                addresses, problem = _HISTORY_RESOLVER.resolve(host, 443, deadline)
                if problem:
                    raise RuntimeError('history_dns_' + problem)
            sock = _history_connect(addresses, deadline)
        else:
            sock, _ = prepared
            # The connection budget is separate from durable claim/marker I/O.
            # Give the already-protected send and response their own deadline.
            deadline = time.monotonic() + 3
        try:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError('history_send_deadline')
            sock.settimeout(min(2, remaining))
            request = ('GET ' + path + ' HTTP/1.1\r\nHost: ' + host
                       + '\r\nAccept: application/json\r\nAccept-Encoding: identity'
                       + '\r\nUser-Agent: quant-fabric-history/1\r\nConnection: close\r\n\r\n').encode('ascii')
            if send_guard is not None and not send_guard():
                raise _HistoryNotIssued('history_send_window_closed')
            sock.sendall(request)
            response = http.client.HTTPResponse(_HistorySocketAdapter(sock, deadline))
            response.begin()
            status, headers = response.status, response.headers
            url = 'https://' + host + path
            if status in (403, 418, 429):
                # The original bank persists these guards directly from headers.
                raise HTTPError(url, status, 'history HTTP status', headers, io.BytesIO())
            content_encodings = headers.get_all('Content-Encoding', [])
            if status == 200 and content_encodings and (len(content_encodings) != 1 or content_encodings[0].strip().lower() != 'identity'):
                raise ValueError('history_content_encoding')
            limit_bytes = 2_000_000 if status == 200 else 65_536
            lengths = headers.get_all('Content-Length', [])
            encodings = headers.get_all('Transfer-Encoding', [])
            if encodings:
                if (lengths or len(encodings) != 1 or encodings[0].strip().lower() != 'chunked'
                        or response.version != 11 or not response.chunked):
                    raise ValueError('history_framing')
                body = _history_strict_chunks(response.fp, limit_bytes)
            else:
                if (len(lengths) != 1 or not lengths[0].isascii() or not lengths[0].isdecimal()
                        or len(lengths[0]) > 8):
                    raise ValueError('history_framing')
                expected = int(lengths[0])
                if expected > limit_bytes:
                    raise ValueError('history_body_limit')
                body = response.read(limit_bytes + 1)
                if len(body) != expected or response.length != 0:
                    raise ValueError('history_truncated')
            if status != 200:
                normalized = Message()
                normalized['Content-Length'] = str(len(body))
                for retry in headers.get_all('Retry-After', []):
                    normalized['Retry-After'] = retry
                raise HTTPError(url, status, 'history HTTP status', normalized, io.BytesIO(body))
            return json.loads(body, parse_constant=lambda _: (_ for _ in ()).throw(ValueError('nonfinite')))
        finally:
            if sock is not None:
                sock.close()

    def collect(self, boundary):
        """Called off the trading loop; each result stays bound to its plan."""
        with self._request_lease() as acquired:
            if acquired:
                self._collect_locked(boundary)

    def _collect_locked(self, boundary):
        hour = 3_600_000
        now = self.clock_ms()
        if (type(boundary) is not int or boundary % hour or not boundary-self.lead_ms <= now < boundary
                or type(self.limit) is not int or self.limit < 3):
            return
        self._recover_uncertain_guard()
        self._recover_uncertain_page()
        self.restore(boundary)  # Read completed peers even while a request/guard blocks new fetches.
        if self._rate_guard():
            return
        try:
            initial = self.plan()
        except Exception:
            return
        if type(initial) is not tuple or len(initial) != 2:
            return
        pin, requirements = initial
        if type(pin) is not str or not re.fullmatch('[0-9a-f]{64}',pin) or type(requirements) is not dict:
            return
        with self._lock:
            self._entries = {key:value for key,value in self._entries.items() if key[0] >= boundary}
            self._attempted = {key:value for key,value in self._attempted.items() if key[0] >= boundary}
            self._rate_blocked = {at for at in self._rate_blocked if at >= boundary}
        for pair, required in sorted(requirements.items()):
            if self._stop.is_set():
                break
            symbol = self.markets.get(pair)
            if (type(symbol) is not str or not re.fullmatch('[A-Z0-9]{3,30}',symbol)
                    or type(required) is not int or required <= self.limit-1
                    or required > min(1499, 2*self.limit-3)):
                continue
            since = boundary - (required+1)*hour
            if since < 0:
                continue
            key = (boundary,pair,pin,required)
            with self._lock:
                if boundary in self._rate_blocked:
                    break
                if key in self._entries or key in self._attempted:
                    continue
                if self._stop.is_set() or self.clock_ms() >= boundary:
                    break
            addresses = None
            prepared = None
            if self._uses_default_fetch:
                if self._claim_already_unavailable(pair, boundary):
                    continue
                # A DNS miss cannot issue an HTTP request. Resolve before the
                # durable claim/unknown marker so a slow resolver does not
                # freeze all pairs as an ambiguous completed request.
                addresses, problem = _HISTORY_RESOLVER.resolve(_HISTORY_HOST, 443, time.monotonic()+0.8)
                if problem or not addresses:
                    break
                deadline = time.monotonic()+3
                try:
                    prepared = (_history_connect(addresses, deadline), deadline)
                except Exception:
                    break  # No HTTP request or durable claim exists yet.
            now = self.clock_ms()
            with self._lock:
                if boundary in self._rate_blocked:
                    if prepared is not None: prepared[0].close()
                    break
                if key in self._entries or key in self._attempted:
                    if prepared is not None: prepared[0].close()
                    continue
                if self._stop.is_set() or self.clock_ms() >= boundary:
                    if prepared is not None: prepared[0].close()
                    break
                if not self._claim_request(pair, boundary):
                    if prepared is not None: prepared[0].close()
                    continue
                self._attempted[key] = now
            if (self._stop.is_set() or self.clock_ms() >= boundary
                    or (prepared is not None and time.monotonic() >= prepared[1])):
                self._release_unissued_claim(pair, boundary)
                if prepared is not None: prepared[0].close()
                break
            try:
                if self._stop.is_set():
                    self._release_unissued_claim(pair, boundary)
                    break
                intent = self._begin_uncertain(pair, boundary, pin, required, since)
                if intent is None:
                    self._release_unissued_claim(pair, boundary)
                    break
                raw = (self.fetch(symbol,since,self.limit,addresses=addresses,prepared=prepared,
                                  send_guard=lambda:not self._stop.is_set() and self.clock_ms() < boundary)
                       if self._uses_default_fetch else self.fetch(symbol,since,self.limit))
                self._claim_priors.pop((pair, boundary), None)
                observed = self.clock_ms()
                if (self._stop.is_set() or not boundary-self.lead_ms <= observed < boundary or type(raw) is not list
                        or not raw or self.plan() != initial or self.clock_ms() >= boundary):
                    self._finish_uncertain(intent)  # The HTTP response is known, but not usable.
                    continue
                frozen = tuple(tuple(row) for row in raw if type(row) is list)
                if len(frozen) != len(raw):
                    self._finish_uncertain(intent)
                    continue
                record = {'pair':pair,'market_id':symbol,'boundary':boundary,'revision_sha256':pin,
                          'required':required,'since':since,'request_id':intent['request_id'],
                          'observed_ms':observed,'raw':frozen}
                self._persist(record)
                if not self._finish_uncertain(intent):
                    break
                with self._lock:
                    self._entries[key] = record
            except _HistoryNotIssued:
                if self._uses_default_fetch and self._finish_uncertain(intent):
                    self._release_unissued_claim(pair, boundary)
                else:
                    self._claim_priors.pop((pair, boundary), None)
                break
            except Exception as exc:
                self._claim_priors.pop((pair, boundary), None)
                from urllib.error import HTTPError
                if isinstance(exc, HTTPError) and exc.code in (403, 418, 429):
                    with self._lock:
                        self._rate_blocked.add(boundary)
                    try:
                        if self._persist_rate_guard(boundary, exc, intent):
                            self._finish_uncertain(intent)
                    except Exception:
                        pass
                    break
                if isinstance(exc, HTTPError) and type(exc.code) is int and 400 <= exc.code <= 599:
                    try:
                        headers = list(exc.headers.items()) if exc.headers else []
                        retries = [str(value).strip() for name, value in headers
                                   if str(name).lower() == 'retry-after']
                        lengths = [str(value).strip() for name, value in headers
                                   if str(name).lower() == 'content-length']
                        encodings = [str(value).strip().lower() for name, value in headers
                                     if str(name).lower() == 'transfer-encoding']
                        if exc.fp is None:
                            break
                        retry = None
                        if retries:
                            if (exc.code != 503 or len(retries) != 1
                                    or not retries[0].isascii() or not retries[0].isdecimal()
                                    or len(retries[0]) > 10 or int(retries[0]) < 1):
                                break
                            retry = retries[0]
                        # The standard chunk decoder tolerates malformed
                        # termination; validate its raw stream before clearing.
                        if encodings:
                            if lengths or encodings != ['chunked']:
                                break
                            body = _strict_chunk_error_body(exc.fp)
                        else:
                            if (len(lengths) != 1 or not lengths[0].isascii()
                                    or not lengths[0].isdecimal() or len(lengths[0]) > 5
                                    or int(lengths[0]) > 65_536):
                                break
                            expected = int(lengths[0])
                            body = exc.read(65_537)
                            if type(body) is not bytes or len(body) != expected:
                                break
                        if retry is not None:
                            with self._lock:
                                self._rate_blocked.add(boundary)
                            guard_error = SimpleNamespace(code=503,headers={'Retry-After':retry})
                            if self._persist_rate_guard(boundary, guard_error, intent):
                                self._finish_uncertain(intent)
                            break
                    except Exception:
                        break
                    if self._finish_uncertain(intent):
                        continue  # A complete non-limit HTTP response, with no retry instruction.
                break  # Unknown response stays unresolved; do not touch other pairs.
            finally:
                if prepared is not None:
                    prepared[0].close()

    def get(self, pair, boundary):
        with self._lock:
            matches = [value for (at,p,_,_),value in self._entries.items() if at == boundary and p == pair]
            return dict(matches[-1]) if matches else None

    def start(self):
        def run():
            while not self._stop.is_set():
                now = self.clock_ms()
                boundary = (now//3_600_000+1)*3_600_000
                if now % 3_600_000 < 60_000:
                    self.restore(boundary-3_600_000)
                    delay = 2
                elif boundary-self.lead_ms <= now < boundary:
                    try:
                        self.collect(boundary)
                    except Exception:
                        pass
                    delay = 10
                else:
                    delay = min(30, max(0.1,(boundary-self.lead_ms-now)/1000))
                self._stop.wait(delay)
        with self._instance_lock:
            if self._thread is not None:
                return self._thread
            previous = type(self)._instance
            if previous is not None and previous is not self:
                previous.stop()
            type(self)._instance = self
            with self._request_lease() as acquired:
                if acquired:
                    self._recover_uncertain_guard()
                    self._recover_uncertain_page()
            self.restore(self.clock_ms() // 3_600_000 * 3_600_000)
            self._thread = threading.Thread(target=run, name='qf-closed-history-prefetch', daemon=True)
            self._thread.start()
            return self._thread

    def stop(self):
        self._stop.set()


def _observe_closed_flow(exchange, pairs, ttl_seconds, clock_ms, *, capture_candles=False, history_prefetch=None,
                         legacy_limit=None):
    """Expose the raw fields of the selected CCXT candle response, within its own hour."""
    from freqtrade.enums import CandleType

    if type(ttl_seconds) is not int or not 1 <= ttl_seconds <= 120:
        raise RuntimeError("closed_flow_ttl")
    if legacy_limit is not None and (not capture_candles or type(legacy_limit) is not int
                                     or not 2 <= legacy_limit <= 1500):
        raise RuntimeError("closed_flow_legacy_limit")
    api = exchange._api_async
    markets = {}
    for pair in pairs:
        market = api.markets.get(pair) or {}
        if (market.get("symbol") != pair or type(market.get("id")) is not str
                or market.get("linear") is not True or market.get("swap") is not True
                or market.get("settle") != "USDT"):
            raise RuntimeError("closed_flow_market")
        markets[pair] = market["id"]
    if not markets or len(set(markets.values())) != len(pairs):
        raise RuntimeError("closed_flow_pairs")

    parse = api.parse_ohlcvs
    history = exchange._async_get_candle_history
    request = ContextVar("qf_closed_flow_request", default=None)
    views, conflicts = {}, set()
    candles, candle_conflicts = {}, set()
    extended, extended_conflicts = {}, set()
    native_pages = {}
    panel = ClosedPanelWitness() if capture_candles else None
    legacy_panel = ClosedPanelWitness() if legacy_limit is not None else None
    legacy_candles, legacy_conflicts = {}, set()
    pending_candles = {}
    process = exchange._process_ohlcv_df if capture_candles else None
    active_hour = -1

    def parse_with_flow(ohlcvs, market=None, timeframe="1m", since=None, limit=None, tail=False):
        native = parse(ohlcvs, market, timeframe, since, limit, tail)
        pending = request.get()
        if (pending is not None and timeframe == "1h" and since == pending["since"] and isinstance(market, dict)
                and market.get("symbol") == pending["pair"] and market.get("id") == markets[pending["pair"]]):
            pending["raw"] = ohlcvs
            pending["limit"] = limit
            pending["parsed"] = native
        return native

    async def history_with_flow(pair, timeframe, candle_type, since_ms=None):
        nonlocal active_hour
        now = clock_ms()
        hour = now - now % 3_600_000
        if hour > active_hour:
            views.clear()
            conflicts.clear()
            candles.clear()
            candle_conflicts.clear()
            extended.clear()
            extended_conflicts.clear()
            native_pages.clear()
            legacy_candles.clear()
            legacy_conflicts.clear()
            pending_candles.clear()
            active_hour = hour
        deadline = hour + ttl_seconds * 1000
        if (pair not in markets or timeframe != "1h" or candle_type != CandleType.FUTURES
                or since_ms is not None or hour != active_hour or now >= deadline):
            return await history(pair, timeframe, candle_type, since_ms)
        pending = {"pair": pair, "since": None}
        token = request.set(pending)
        try:
            native = await history(pair, timeframe, candle_type, since_ms)
        finally:
            request.reset(token)

        raw = pending.get("raw")
        if (native[:3] == (pair, timeframe, candle_type)
                and hour == active_hour and hour <= clock_ms() < deadline):
            if not isinstance(raw, list) or pending.get("parsed") is not native[3]:
                # A missing or later matching parse cannot prove this response.
                # Quarantine earlier witnesses while returning the SDK data unchanged.
                views.pop(pair, None); conflicts.add(pair)
                candles.pop(pair, None); candle_conflicts.add(pair)
                extended.pop(pair, None); extended_conflicts.add(pair)
                native_pages.pop(pair, None); pending_candles.pop(pair, None)
                legacy_candles.pop(pair, None); legacy_conflicts.add(pair)
                for witness in (panel, legacy_panel):
                    if witness is not None:
                        if witness.hour != hour:
                            witness.hour = hour
                            witness.rows.clear(); witness.conflicts.clear()
                        witness.rows.pop(pair, None); witness.conflicts.add(pair)
                return native
            if capture_candles:
                older = None
                if history_prefetch is not None:
                    try:
                        item = history_prefetch.get(pair,hour)
                        if (item is not None and item['pair'] == pair and item['market_id'] == markets[pair]
                                and item['boundary'] == hour and type(item['required']) is int
                                and item['since'] == hour-(item['required']+1)*3_600_000
                                and hour-history_prefetch.lead_ms <= item['observed_ms'] < hour):
                            old_raw = [list(row) for row in item['raw']]
                            old_native = parse(old_raw, api.markets[pair], timeframe, item['since'], None, False)
                            older = (old_raw, old_native, item['revision_sha256'])
                        elif item is not None:
                            extended_conflicts.add(pair)
                    except Exception:
                        extended_conflicts.add(pair)
                        older = None  # Optional prefetched data cannot replace the native feed.
                # Bind the native response to the SDK cache call for that list.
                pending_candles[pair] = (native[3], raw, older, pending.get("limit"), pending.get("parsed"))
            else:
                record_flow(pair, raw, native[3], hour)
        return native

    def record_flow(pair, raw, ticks, hour):
        rows = closed_flow_rows(raw, ticks, hour)
        if pair in views and views[pair] != rows:
            conflicts.add(pair)
            del views[pair]
        elif rows is not None and pair not in conflicts:
            views[pair] = rows

    def process_with_witness(pair, timeframe, c_type, ticks, cache, drop_incomplete, fetch_start_ms):
        frame = process(pair, timeframe, c_type, ticks, cache, drop_incomplete, fetch_start_ms)
        if not cache or timeframe != "1h" or c_type != CandleType.FUTURES:
            return frame
        witnessed = pending_candles.get(pair)
        if witnessed is None or witnessed[0] is not ticks:
            return frame
        del pending_candles[pair]
        hour = fetch_start_ms - fetch_start_ms % 3_600_000
        if not (hour == active_hour and hour <= clock_ms() < hour + ttl_seconds * 1000 and ticks):
            return frame
        try:
            # The SDK can drop the newest completed interval if the request
            # started before the venue's grace period. Never retain that provisional
            # close as evidence that could conflict with the later final response.
            tail = ticks[-1][0]
            if tail != hour and not (tail == hour - 3_600_000
                    and exchange._candle_is_final(tail, timeframe, hour, fetch_start_ms)):
                return frame
            selected = tuple(tuple(row[:6]) for row in ticks if row[0] < hour)
            if not selected or selected[-1][0] != hour - 3_600_000:
                return frame
            record_flow(pair, witnessed[1], ticks, hour)
            panel.capture(pair, hour, witnessed[1], ticks)
            if legacy_panel is not None:
                try:
                    actual_limit = exchange.ohlcv_candle_limit(timeframe, c_type)
                    if (witnessed[4] is not ticks
                            or type(actual_limit) is not int or type(witnessed[3]) is not int
                            or witnessed[3] != actual_limit or actual_limit < legacy_limit
                            or len(ticks) < legacy_limit or len(ticks) > actual_limit
                            or len(witnessed[1]) != len(ticks)):
                        raise ValueError('legacy_window_unprovable')
                    # The last closed candle needs its own finality check even
                    # when the response also contains a currently forming bar.
                    if exchange._candle_is_final(hour-3_600_000, timeframe, hour, fetch_start_ms):
                        short_raw = witnessed[1][-legacy_limit:]
                        short_ticks = ticks[-legacy_limit:]
                        short = tuple(tuple(row[:6]) for row in short_ticks if row[0] < hour)
                        prior = legacy_candles.get(pair)
                        if pair not in legacy_conflicts and short:
                            seen = {row[0]:row for row in prior or ()}
                            if any(row[0] in seen and seen[row[0]] != row for row in short):
                                legacy_candles.pop(pair,None)
                                legacy_conflicts.add(pair)
                            elif prior is None or len(short) >= len(prior):
                                legacy_candles[pair] = short
                        legacy_panel.capture(pair, hour, short_raw, short_ticks)
                except Exception:
                    legacy_candles.pop(pair,None)
                    legacy_conflicts.add(pair)  # Optional proof never blocks the native feed.
            # Preserve the witnessed response; the SDK owns and may mutate its lists.
            native_pages[pair] = ([list(row) for row in witnessed[1]], [list(row) for row in ticks])
            if witnessed[2] is not None:
                try:
                    extra = merge_closed_candle_pages(witnessed[2][0], witnessed[2][1], witnessed[1], ticks, hour)
                except Blocked:
                    extended.pop(pair, None)
                    extended_conflicts.add(pair)
                else:
                    record = (witnessed[2][2],extra)
                    previous_extra = extended.get(pair)
                    if previous_extra is not None and previous_extra != record:
                        extended.pop(pair, None)
                        extended_conflicts.add(pair)
                    elif pair not in extended_conflicts:
                        extended[pair] = record
            previous = candles.get(pair)
            if pair not in candle_conflicts and previous != selected:
                seen = {row[0]: row for row in previous or ()}
                if any(row[0] in seen and seen[row[0]] != row for row in selected):
                    candles.pop(pair, None)
                    candle_conflicts.add(pair)
                elif previous is None or len(selected) >= len(previous):
                    candles[pair] = selected
        except (TypeError, IndexError, ValueError):
            candles.pop(pair, None)
            candle_conflicts.add(pair)
        return frame

    def candle_snapshot(boundary):
        if (boundary == active_hour and boundary <= clock_ms() < boundary + ttl_seconds * 1000
                and candles.keys() == markets.keys()):
            return MappingProxyType(dict(candles))
        return None

    def legacy_snapshot(boundary, requested_pairs):
        if (legacy_panel is None or boundary != active_hour
                or not boundary <= clock_ms() < boundary + ttl_seconds * 1000
                or type(requested_pairs) not in (list, tuple) or not requested_pairs
                or any(type(pair) is not str for pair in requested_pairs)
                or len(set(requested_pairs)) != len(requested_pairs)
                or not set(requested_pairs) <= markets.keys() or legacy_panel.hour != boundary):
            return None
        if any(pair in legacy_conflicts or pair in candle_conflicts or pair in legacy_panel.conflicts
               or pair not in legacy_candles or pair not in legacy_panel.rows for pair in requested_pairs):
            return None
        prices = {pair:legacy_candles[pair] for pair in requested_pairs}
        panels = {pair:legacy_panel.rows[pair] for pair in requested_pairs}
        if any([row[0] for row in prices[pair]] != [row[0] for row in panels[pair]]
               for pair in requested_pairs):
            return None
        if boundary != active_hour or not boundary <= clock_ms() < boundary + ttl_seconds * 1000:
            return None
        return MappingProxyType({'prices':MappingProxyType(prices), 'panels':MappingProxyType(panels)})

    candle_snapshot.legacy = legacy_snapshot

    def snapshot(boundary):
        deadline = boundary + ttl_seconds * 1000
        if (boundary != active_hour or not boundary <= clock_ms() < deadline or views.keys() != markets.keys()):
            return None
        for pair, rows in views.items():
            # Freqtrade may have dropped or retained an older candle after parsing.
            frame = exchange.klines((pair, "1h", CandleType.FUTURES), copy=False)
            if frame.empty:
                return None
            latest = frame.iloc[-1]
            opened, close, _, _ = rows[-1]
            if int(latest["date"].timestamp() * 1000) != opened or latest["close"] != close:
                return None
        snapshot = MappingProxyType(dict(views))
        if boundary != active_hour or not boundary <= clock_ms() < deadline:
            return None
        return snapshot

    def panel_snapshot(boundary):
        if panel is not None and panel.hour == boundary and candle_snapshot(boundary) is not None:
            return MappingProxyType(dict(panel.rows))
        return None

    def history_snapshot(boundary, revision_sha256):
        if boundary == active_hour and boundary <= clock_ms() < boundary + ttl_seconds * 1000:
            if history_prefetch is not None:
                for pair, (fresh_raw, fresh_ticks) in tuple(native_pages.items()):
                    if pair in extended or pair in extended_conflicts or pair in candle_conflicts:
                        continue
                    try:
                        item = history_prefetch.get(pair, boundary)
                        if item is None:
                            continue
                        if (item['pair'] != pair or item['market_id'] != markets[pair]
                                or item['boundary'] != boundary or item['revision_sha256'] != revision_sha256
                                or type(item['required']) is not int
                                or item['since'] != boundary-(item['required']+1)*3_600_000
                                or not boundary-history_prefetch.lead_ms <= item['observed_ms'] < boundary):
                            extended_conflicts.add(pair)
                            continue
                        old_raw = [list(row) for row in item['raw']]
                        old_native = parse(old_raw, api.markets[pair], '1h', item['since'], None, False)
                        extra = merge_closed_candle_pages(old_raw, old_native, fresh_raw, fresh_ticks, boundary)
                        extended[pair] = (revision_sha256, extra)
                    except Exception:
                        extended_conflicts.add(pair)
                        continue
            return MappingProxyType({pair:rows for pair,(pin,rows) in extended.items() if pin == revision_sha256})
        return None

    def history_conflicts(boundary, revision_sha256):
        if boundary != active_hour or not boundary <= clock_ms() < boundary + ttl_seconds * 1000:
            return None
        return frozenset(extended_conflicts | candle_conflicts |
                         {pair for pair, (pin, _) in extended.items() if pin != revision_sha256})

    history_snapshot.conflicts = history_conflicts
    api.parse_ohlcvs = parse_with_flow
    exchange._async_get_candle_history = history_with_flow
    if process is not None:
        exchange._process_ohlcv_df = process_with_witness
    return snapshot, candle_snapshot, panel_snapshot, history_snapshot


class ClosedRuleMarket:
    """Snapshot of the original Worker's public candles at one common close."""

    columns = ('date', 'open', 'high', 'low', 'close', 'volume')

    def __init__(self, provider, witnessed, pairs, timeframe, boundary, interval, candle_type, *,
                 window_rows=None, extended=None):
        import numpy as np
        import pandas as pd

        frames, original = {}, {}
        self.extended_pairs = set()
        for pair in pairs:
            raw = provider.ohlcv(pair, timeframe, candle_type=candle_type)
            frame = raw.loc[raw['date'] < boundary, list(self.columns)].reset_index(drop=True)
            need(not frame.empty and frame['date'].iloc[-1] == boundary - interval,
                 'live_rule_candle_missing')
            frames[pair] = frame
            need(pair in witnessed and witnessed[pair], 'live_rule_candle_provenance_unavailable')
            rows = pd.DataFrame(witnessed[pair], columns=self.columns)
            rows['date'] = pd.to_datetime(rows['date'], unit='ms', utc=True)
            history = (extended or {}).get(pair)
            if history is not None:
                need(type(history) is tuple and 0 < len(history) <= 1500,
                     'live_rule_history_extension_invalid')
                extra = pd.DataFrame(history, columns=self.columns)
                extra['date'] = pd.to_datetime(extra['date'], unit='ms', utc=True)
                timeline = pd.date_range(extra['date'].iloc[0], boundary-interval, freq=interval, tz=timezone.utc)
                extra_values = extra[list(self.columns[1:])].to_numpy(dtype='<f8')
                need(pd.DatetimeIndex(extra['date']).as_unit('ns').equals(timeline.as_unit('ns'))
                     and np.isfinite(extra_values).all()
                     and (extra_values[:,2] > 0).all() and (extra_values[:,4] >= 0).all()
                     and (extra_values[:,2] <= np.minimum(extra_values[:,0],extra_values[:,3])).all()
                     and (np.maximum(extra_values[:,0],extra_values[:,3]) <= extra_values[:,1]).all(),
                     'live_rule_history_extension_grid')
                # Every fresh witnessed candle must match the supplemental
                # page, and its overlap with the actual SDK cache must match.
                fresh = extra.loc[extra['date'] >= rows['date'].iloc[0]].reset_index(drop=True)
                need(pd.DatetimeIndex(fresh['date']).as_unit('ns').equals(
                     pd.DatetimeIndex(rows['date']).as_unit('ns'))
                     and np.array_equal(fresh[list(self.columns[1:])].to_numpy(dtype='<f8'),
                                        rows[list(self.columns[1:])].to_numpy(dtype='<f8')),
                     'live_rule_history_witness_changed')
                start = max(frame['date'].iloc[0], extra['date'].iloc[0])
                cached = frame.loc[frame['date'] >= start].reset_index(drop=True)
                selected = extra.loc[extra['date'] >= start].reset_index(drop=True)
                need(not cached.empty and pd.DatetimeIndex(cached['date']).as_unit('ns').equals(
                     pd.DatetimeIndex(selected['date']).as_unit('ns'))
                     and np.array_equal(cached[list(self.columns[1:])].to_numpy(dtype='<f8'),
                                        selected[list(self.columns[1:])].to_numpy(dtype='<f8')),
                     'live_rule_history_cache_changed')
                frames[pair] = extra
                rows = extra
                self.extended_pairs.add(pair)
            original[pair] = rows
        first = max(frame['date'].iloc[0] for cohort in (frames, original) for frame in cohort.values())
        if window_rows is not None:
            need(type(window_rows) is int and window_rows > 0, 'live_rule_candle_window_changed')
            frozen_first = boundary - window_rows * interval
            need(first <= frozen_first, 'live_rule_candle_window_changed')
            first = frozen_first
        timeline = pd.date_range(first, boundary - interval, freq=interval, tz=timezone.utc)
        pins = {}
        self.frames = {}
        for pair, frame in frames.items():
            frame = frame.loc[frame['date'] >= first].reset_index(drop=True)
            values = frame[list(self.columns[1:])].to_numpy(dtype='<f8')
            need(pd.DatetimeIndex(frame['date']).as_unit('ns').equals(timeline.as_unit('ns'))
                 and np.isfinite(values).all(),
                 'live_rule_candle_grid')
            witness = original[pair].loc[original[pair]['date'] >= first]
            need(pd.DatetimeIndex(witness['date']).as_unit('ns').equals(timeline.as_unit('ns'))
                 and np.array_equal(witness[list(self.columns[1:])].to_numpy(dtype='<f8'), values),
                 'live_rule_candle_provenance_changed')
            pins[pair] = hashlib.sha256(values.tobytes()).hexdigest()
            self.frames[pair] = frame
        self.sha256 = h({'timeframe': timeframe, 'first': stamp(first), 'boundary': stamp(boundary),
                         'rows': len(timeline), 'pairs': pins})
        self.rows = len(timeline)
        self.timeframe = timeframe
        self.candle_type = candle_type


class RuleDataProvider:
    """The SDK's analysis cache and copies of public data for one rule."""

    def __init__(self, market, pairs, runmode, *, reuse_closed_panel=False):
        self.market, self.pairs, self.runmode = market, tuple(pairs), runmode
        self.analyzed = {}
        self._panel_rows = {}
        self._panel_frames = {}
        self._reuse_closed_panel = reuse_closed_panel

    def bind_closed_panel(self, rows):
        self._panel_rows = {pair: tuple(tuple(row) for row in records) for pair, records in rows.items()}
        self._panel_frames.clear()

    def current_whitelist(self):
        return list(self.pairs)

    def ohlcv(self, pair, timeframe=None, copy=True, candle_type=None):
        need(pair in self.pairs and timeframe in (None, self.market.timeframe)
             and candle_type in (None, '', self.market.candle_type), 'live_rule_public_market_scope')
        rows = self._panel_rows.get(pair)
        if not rows:
            return self.market.frames[pair].copy(deep=True)
        if pair in self._panel_frames:
            return self._panel_frames[pair].copy(deep=True)

        import pandas as pd

        fields = pd.DataFrame(rows, columns=('date', 'quote_volume', 'count', 'taker_quote'))
        fields['date'] = pd.to_datetime(fields['date'], unit='ms', utc=True)
        frame = self.market.frames[pair].join(fields.set_index('date'), on='date')
        if self._reuse_closed_panel:
            self._panel_frames[pair] = frame
        return frame.copy(deep=True)

    get_pair_dataframe = ohlcv

    def _set_cached_df(self, pair, timeframe, dataframe, candle_type):
        need(pair in self.pairs and timeframe == self.market.timeframe
             and candle_type == self.market.candle_type, 'live_rule_public_market_scope')
        self.analyzed[pair] = dataframe

    def _emit_df(self, key, dataframe, new_candle):
        pass


def closed_panel_snapshot(capture, pairs, boundary_ms):
    original = capture(boundary_ms) if callable(capture) else None
    need(original is not None and set(pairs) <= original.keys(),'live_rule_closed_panel_unavailable')
    return {pair:original[pair] for pair in pairs}


# These signed adapters read the whole witnessed panel once for each peer
# and only read the result. Other signed code keeps its own evaluation path.
_FROZEN_PANEL_REUSE_SOURCES = frozenset({
    '1778413d3e9df09f7bf6a0bc60a0269257ffc35083c349e647e54a79793ff462',
    '1175fab38d2179eca37dbabd18f5b890ec577c52f20205f6e4bc6e97aa0f289c',
    'cfe9d20563eb89e1ab8496b21e977a98174714314caf198bd8dbb6df621c6f37',
    '005b37595b0b60a23ff9857b1c18c4fa190e21899ff981dc2be046f8bca59cf1',
})

# These verified adapters read unmodified copies of the same closed
# panel, in provider order. Keep this list independent of future join users.
_FORWARD_PANEL_SOURCES = frozenset({
    '22d4a1168e245e9cfdd64e0a364ee27dd29b428bc15bd66e622b7ae3c834ed7a',
    'f19da7f682639853674478cc6a7051515758b138a10327d9b1c78aa5cf9e905c',
    'c1c1203606d87490c8518564e9dbe771de4ae38139bf2720024f47bc8016cfff',
    '1ca54293207507d5baaefb3b9cdf5d72d5be06ad9a369c0eaf44050b6da658df',
    'f7c608f9fef1e32e8a69eb0453845df109ec40c219ea722bc617a746ed399610',
    'c4e89d7794f8997ff92008a39e2e7bd6d25aa18fb017142c44ba49800ff32b77',
    '6ddb2a979b93b3caeda4890a9ddf840d0cad3fa91219b6b1856169294c83ed19',
    '8ff257592eefdc00d90f0e5bc89a66dadfacc6cf3490b11f24e408b940290659',
})
_FROZEN_PANEL_JOIN_REUSE_SOURCES = _FROZEN_PANEL_REUSE_SOURCES | _FORWARD_PANEL_SOURCES


def _readonly_panel_result(value):
    if isinstance(value, dict):
        return MappingProxyType({key: _readonly_panel_result(item) for key, item in value.items()})
    if isinstance(value, list):
        return tuple(_readonly_panel_result(item) for item in value)
    return value


@contextmanager
def _reuse_forward_panel(strategy, provider):
    """Reuse the signed adapter's first cacheable result within one analyze call."""
    spec = strategy.panel_spec
    if (type(provider) is not RuleDataProvider or not provider._reuse_closed_panel
            or tuple(spec.pairs) != provider.pairs or 'funding_rate_last' in spec.expression
            or '_evaluate_panel' in vars(strategy)):
        yield
        return

    original = strategy._evaluate_panel
    generation = provider._panel_rows
    cached = None
    frozen = None

    def evaluate(peers, clocks, funding):
        nonlocal cached, frozen
        if (funding is not None or strategy.panel_spec is not spec or strategy.dp is not provider
                or provider._panel_rows is not generation or tuple(peers) != provider.pairs):
            cached = None
            return original(peers, clocks, funding)

        # The adapter admits only immutable scalar frames. Check against its
        # owned snapshots even when another observation has the same clock.
        if (cached is not None and cached is strategy._panel_evaluation_cache
                and cached[1] == tuple(clocks) and len(cached[2]) == len(peers)
                and all(frame.equals(prior) for frame, prior in zip(peers.values(), cached[2]))):
            return frozen

        result = original(peers, clocks, funding)
        cached = strategy._panel_evaluation_cache
        if cached is not None and cached[3] is result:
            frozen = _readonly_panel_result(result)
        else:
            cached = None
        return result

    strategy._evaluate_panel = evaluate
    try:
        yield
    finally:
        del strategy._evaluate_panel


@contextmanager
def _reuse_frozen_panel(source, strategy, provider):
    if (source['strategy_sha256'] in _FORWARD_PANEL_SOURCES
            and all(provider._panel_rows.get(pair) for pair in provider.pairs)):
        with _reuse_forward_panel(strategy, provider):
            yield
        return
    if (source['strategy_sha256'] not in _FROZEN_PANEL_REUSE_SOURCES
            or not all(provider._panel_rows.get(pair) for pair in provider.pairs)):
        yield
        return

    namespace = strategy.populate_indicators.__func__.__globals__
    original = namespace['evaluate_panel']
    original_spec = strategy.panel_spec
    cached_clocks = None
    cached_rows = None

    def evaluate(spec, peers, clocks, *, funding=None):
        nonlocal cached_clocks, cached_rows
        if funding is not None or spec is not original_spec or tuple(peers) != provider.pairs:
            return original(spec, peers, clocks, funding=funding)
        current_clocks = tuple(clocks)
        if cached_clocks is None:
            cached_rows = _readonly_panel_result(original(spec, peers, clocks, funding=funding))
            cached_clocks = current_clocks
        if current_clocks == cached_clocks:
            return cached_rows
        return original(spec, peers, clocks, funding=funding)

    namespace['evaluate_panel'] = evaluate
    try:
        yield
    finally:
        namespace['evaluate_panel'] = original


class LiveRuleEvaluator:
    """Run the official strategy signal hooks over a coherent, closed public snapshot."""

    receipt_limit = 4_000_000

    def __init__(self, ordinary, source_check, *, process_ticks=None):
        self.account = ordinary.account
        self.source_check = source_check
        self.process_ticks = process_ticks

    def evaluate(self, bot, revision, pin, sources):
        from freqtrade.enums import CandleType
        from freqtrade.exchange import timeframe_to_prev_date, timeframe_to_seconds

        account = self.account
        binding = account.binding
        timeframe = bot.strategy.timeframe
        now = utc(account.clock())
        boundary = timeframe_to_prev_date(timeframe, now)
        interval = timedelta(seconds=timeframe_to_seconds(timeframe))
        deadline = boundary + min(interval, timedelta(seconds=account.cfg['signal_ttl_seconds']))
        deadline = min([deadline, *(utc(source['expires_at']) for source in sources)])
        need(boundary <= now < deadline, 'live_rule_outside_decision_window')
        members, exit_only = self._evaluation_sources(revision, pin, sources, now)
        decision_path = Path(account.guard.state) / 'live_rule_decision.json'
        needed = {pair for source in members for pair in source['pairs']}
        need(needed <= set(binding['pairs'])
             and all(source['timeframe'] == timeframe for source in members),
             'live_rule_market_scope_unavailable')
        pairs = [pair for pair in binding['pairs'] if pair in needed]
        boundary_ms = int(boundary.timestamp() * 1000)
        existing = self._prior_decision(decision_path)
        writer_keys = ('run_id', 'writer_package_sha256')
        base_scope = {'run_id': binding['run_id'], 'writer_package_sha256': binding['package_sha256'],
                      'revision_sha256': pin, 'boundary': stamp(boundary)}
        if existing is not None and all(existing[key] == base_scope[key] for key in writer_keys):
            need(utc(existing['boundary']) <= boundary and existing['revision'] <= revision['revision'],
                 'live_rule_decision_regressed')
        reuse = existing is not None and all(existing[key] == value for key,value in base_scope.items())
        prior_unavailable = ({rule['package_sha256'] for rule in existing['rules']
                              if rule.get('data_unavailable') == 'CANDLE_HISTORY_UNAVAILABLE'}
                             if reuse else set())
        prior_results = {rule['package_sha256']:rule for rule in existing['rules']} if reuse else {}
        prior_extended = any(rule.get('used_extended_history') is True for rule in prior_results.values())
        market = None
        rule_markets = {}
        if pairs:
            capture = getattr(bot, '_qf_closed_candle_snapshot', None)
            witnessed = capture(boundary_ms) if callable(capture) else None
            need(witnessed is not None, 'live_rule_candle_provenance_unavailable')
            capture_history = getattr(bot, '_qf_closed_history_snapshot', None)
            extended = capture_history(boundary_ms, pin) if callable(capture_history) else None
            # A missing optional page may be reconstructed from the exact
            # previously evaluated evidence, but never across a known conflict.
            conflicts = getattr(capture_history, 'conflicts', None)
            if reuse and prior_extended and extended is not None and callable(conflicts):
                rejected = conflicts(boundary_ms, pin)
                if isinstance(rejected, frozenset):
                    saved = self._history_recovery(existing)
                    if saved is not None:
                        extended = dict(extended)
                        for pair, rows in saved.items():
                            if pair not in extended and pair not in rejected:
                                extended[pair] = rows
            market = ClosedRuleMarket(bot.dataprovider, witnessed, pairs, timeframe, boundary, interval,
                                      CandleType.FUTURES)
            # A short-history peer outside a rule's own scope must not truncate
            # that rule.  Keep each rule's peers together on one closed grid.
            scoped = {}
            for source in members:
                if source['package_sha256'] in prior_unavailable:
                    continue
                scope_pairs = tuple(pair for pair in pairs if pair in source['pairs'])
                prior = prior_results.get(source['package_sha256'], {})
                rows = prior.get('frozen_market_rows') if prior_unavailable or prior_extended else None
                use_extra = prior.get('used_extended_history') is True
                scope_key = (scope_pairs, rows, use_extra)
                if scope_key not in scoped:
                    scoped[scope_key] = (market if not scope_pairs or (not use_extra and rows is None and scope_pairs == tuple(pairs)) else
                        ClosedRuleMarket(bot.dataprovider, witnessed, scope_pairs, timeframe, boundary, interval,
                                         CandleType.FUTURES, window_rows=rows,
                                         extended=extended if use_extra else None))
                rule_markets[source['package_sha256']] = scoped[scope_key]
        flow = getattr(bot, '_qf_closed_flow_snapshot', None)
        panel = getattr(bot, '_qf_closed_panel_snapshot', None)
        results = None
        unavailable = set(prior_unavailable)
        history_fallbacks = {}
        if not reuse:
            results = []
            for source, files in account.verified_rule_members(members):
                try:
                    result = self._signals(source, files, rule_markets[source['package_sha256']],
                                           now, boundary, interval, flow, panel=panel,
                                           exit_only=source['package_sha256'] in exit_only)
                except RuleWarmupUnavailable as error:
                    package = source['package_sha256']
                    if extended and any(pair in extended for pair in source['pairs']):
                        try:
                            extra_market = ClosedRuleMarket(bot.dataprovider, witnessed, source['pairs'], timeframe,
                                boundary, interval, CandleType.FUTURES, extended=extended,
                                window_rows=error.evidence['startup_candle_count']+1)
                            result = self._signals(source, files, extra_market, now, boundary, interval, flow,
                                                   panel=panel, exit_only=source['package_sha256'] in exit_only)
                        except RuleWarmupUnavailable as still_short:
                            error = still_short
                        except Blocked:
                            # The optional extension cannot suppress the
                            # independently valid rules on this first decision.
                            pass
                        else:
                            result['used_extended_history'] = True
                            rule_markets[package] = extra_market
                            history_fallbacks[package] = self._history_unavailable(source, error, exit_only)
                            results.append(result)
                            continue
                    unavailable.add(package)
                    result = self._history_unavailable(source, error, exit_only)
                results.append(result)
            if unavailable or any(result.get('used_extended_history') is True for result in results):
                for result in results:
                    if result['package_sha256'] not in unavailable and result['signals']:
                        result['frozen_market_rows'] = rule_markets[result['package_sha256']].rows
        market_pin = self._market_pin(market, rule_markets, members, unavailable,
                                      prior_extended if reuse else bool(history_fallbacks))
        scope = {'schema_version': 1, 'run_id': binding['run_id'],
                 'writer_package_sha256': binding['package_sha256'],
                 'revision': revision['revision'], 'revision_sha256': pin, 'boundary': stamp(boundary),
                 'valid_until': stamp(deadline), 'market_sha256': market_pin}
        packages = [source['package_sha256'] for source in members]
        if reuse:
            need([rule['package_sha256'] for rule in existing['rules']] == packages
                 and all((rule.get('exit_only') is True
                          and all(signal['entry'] is None for signal in rule['signals'].values()))
                         if rule['package_sha256'] in exit_only else 'exit_only' not in rule
                         for rule in existing['rules']), 'live_rule_decision_members_changed')
            need(all(existing[key] == value for key, value in scope.items()),
                 'live_rule_decision_market_changed')
            # The preflight reads the active blobs. Recheck the additional
            # expired sources even when their prior candle receipt is reused.
            for _ in account.verified_rule_members(source for source in members if source['package_sha256'] in exit_only):
                pass
            for source, result in zip(members, existing['rules']):
                panel_pin = result.get('closed_panel_sha256')
                if panel_pin is not None:
                    need(h(closed_panel_snapshot(panel,source['pairs'],boundary_ms)) == panel_pin,
                         'live_rule_decision_panel_changed')
                flow_pin = result['closed_flow_sha256']
                if flow_pin is not None:
                    current_flow = flow(boundary_ms) if callable(flow) else None
                    need(current_flow is not None and set(source['pairs']) <= current_flow.keys()
                         and h({pair: current_flow[pair] for pair in source['pairs']}) == flow_pin,
                         'live_rule_decision_flow_changed')
            self._check_current(pin, members, exit_only, boundary, deadline)
            decision = existing
        else:
            receipt = dict(scope, rules=results)
            if history_fallbacks:
                history_pairs = {pair for package in history_fallbacks
                                 for pair in rule_markets[package].extended_pairs}
                receipt['history_pages'] = {pair: extended[pair] for pair in sorted(history_pairs)}
            decision = dict(receipt, decision_sha256=h(receipt))
            raw = encoded(decision).encode()
            if history_fallbacks and len(raw) > self.receipt_limit:
                # Keep the decisions already computed from the ordinary window.
                # Only optional history that cannot be retained is unavailable.
                unavailable.update(history_fallbacks)
                scope['market_sha256'] = self._market_pin(market, rule_markets, members, unavailable, False)
                results = [history_fallbacks.get(result['package_sha256'], result) for result in results]
                receipt = dict(scope, rules=results)
                decision = dict(receipt, decision_sha256=h(receipt))
                raw = encoded(decision).encode()
            self._check_current(pin, members, exit_only, boundary, deadline)
            atomic_bytes(decision_path, raw, maximum=self.receipt_limit)
        state = {'state': 'SIGNALS_EVALUATED', 'boundary': scope['boundary'],
                 'decision_sha256': decision['decision_sha256'], 'rule_count': len(members)}
        if self.process_ticks is not None and 'validation_weights' in revision:
            state['native_validation'] = self._native_validation(bot, decision, revision, market)
            pricing = self._price_net_target(bot, decision)
            if pricing is not None:
                state['native_target_pricing'] = pricing
        return state

    @staticmethod
    def _history_unavailable(source, error, exit_only):
        package = source['package_sha256']
        result = {'package_sha256': package, 'source_sha256': source['strategy_sha256'],
                  'params_sha256': source['params_sha256'], 'config_sha256': source['config_fragment_sha256'],
                  'closed_flow_sha256': None, 'data_unavailable': 'CANDLE_HISTORY_UNAVAILABLE',
                  'unavailable_evidence': error.evidence,
                  'signals': {pair: {'entry': None, 'exit_long': False, 'exit_short': False}
                              for pair in source['pairs']}}
        if package in exit_only:
            result['exit_only'] = True
        return result

    @staticmethod
    def _market_pin(market, rule_markets, members, unavailable, extended):
        if market is None:
            return None
        scoped = bool(unavailable) or extended
        if not scoped and all(selected is market for selected in rule_markets.values()):
            return market.sha256
        rules = {}
        for source in members:
            package = source['package_sha256']
            if package in unavailable:
                rules[package] = 'CANDLE_HISTORY_UNAVAILABLE'
            elif scoped and not source['pairs']:
                rules[package] = 'EMPTY_SCOPE'
            else:
                rules[package] = rule_markets[package].sha256
        return h({'schema_version': 2, 'common': None if scoped else market.sha256, 'rules': rules})

    def _native_validation(self, bot, decision, revision, market):
        from executor.position_policy import NET_VALIDATION_ENVELOPE, live_validation_envelope, live_validation_pairs

        account = self.account
        scope = {key: decision[key] for key in ('run_id', 'writer_package_sha256', 'revision_sha256',
                                                'decision_sha256', 'boundary', 'valid_until', 'market_sha256')}
        scope.update(schema_version=1, process_start_ticks=self.process_ticks(),
                     writer_source_commit=account.cfg['source_commit'])
        pairs = live_validation_pairs(revision, decision)
        quote_basis = revision['validation_weights'].get('method') == NET_VALIDATION_ENVELOPE
        path = Path(account.guard.state) / 'live_rule_validation.json'
        try:
            original = read_fixed_bytes(path, os.geteuid(), self.receipt_limit)
        except FileNotFoundError:
            original = None
        if original is not None:
            previous = json.loads(original)
            if all(previous.get(key) == val for key, val in scope.items()):
                payload = {key: value for key, value in previous.items() if key != 'validation_sha256'}
                need(encoded(previous).encode() == original and previous['validation_sha256'] == h(payload)
                     and sorted(previous['pairs']) == pairs, 'live_rule_validation_receipt_changed')
                return {'state': 'NATIVE_VALIDATION_RETAINED', 'validation_sha256': previous['validation_sha256']}
        rows = {}
        for pair in pairs:
            try:
                reference = market.frames[pair]['close'].iloc[-1]
                rows[pair] = live_validation_envelope(bot.exchange, pair, reference, bot.strategy.stoploss,
                                                      quote_basis=quote_basis)
            except (AttributeError, ValueError, KeyError, TypeError, ArithmeticError):
                rows[pair] = {'state': 'NATIVE_VALIDATION_UNAVAILABLE'}
        body = dict(scope, pairs=rows)
        pin = h(body)
        latest = read_fixed(account.guard.control, account.owner, 50_000)
        now = utc(account.clock())
        check_entry_control(account.binding, latest, now=now)
        need(latest.get('live_rule_revision_sha256') == decision['revision_sha256'] and now < utc(decision['valid_until']),
             'live_rule_validation_source_changed')
        atomic_bytes(path, encoded(dict(body, validation_sha256=pin)).encode(), maximum=self.receipt_limit)
        return {'state': 'NATIVE_VALIDATION_RETAINED', 'validation_sha256': pin}

    def _price_net_target(self, bot, decision, *, timed_revision=None):
        from executor.position_policy import live_net_order_quantity

        account = self.account
        control_path = account.guard.control
        control = read_fixed(control_path, account.owner, 50_000)
        if control.get('live_rule_execution') != 'SIGNED_NET_TARGET_V1':
            return None
        pricing_path = control_path.parent/'live_rule_pricing.json'
        try:
            request = read_fixed(pricing_path, account.owner, 50_000)['request']
            if request is None:
                return None
            now = utc(account.clock())
            check_entry_control(account.binding, control, now=now)
            pricing_hash = request['pricing_sha256']
            pair = request['pair']
            delta, quote = request['delta'], request['quote']
            timed = request.get('timed_exit')
            if timed is None:
                if decision is None:
                    return None
                current = (all(request[key] == decision[key] for key in (
                    'run_id','writer_package_sha256','revision_sha256','decision_sha256','boundary'))
                    and utc(request['valid_until']) <= utc(decision['valid_until']))
            else:
                if timed_revision is None:
                    return None
                current = (request['run_id']==account.binding['run_id']
                    and request['writer_package_sha256']==account.binding['package_sha256']
                    and request['revision_sha256']==timed_revision
                    and not request.get('initial_minimum') and delta['state'] in ('REDUCE','CLOSE')
                    and not delta['order_ids'] and Decimal(delta['in_flight_quantity'])==0
                    and request['decision_sha256']==request['targets_sha256']==request['validation_basis_sha256']
                    and _timed_exit_matches(timed,request['decision_sha256'],pair,delta['trade_id'],
                        delta['position_quantity'],delta['effective_target_quantity'],request['boundary'],now))
            need(control['reconciliation'] == 'PASS' and 'live_target_order' not in control
                 and not any(control.get(k) for k in ('live_retirement','live_retirement_hold','live_retirement_error'))
                 and current
                 and request['revision_sha256'] == control.get('live_rule_revision_sha256')
                 and h({key:value for key,value in request.items() if key!='pricing_sha256'}) == pricing_hash
                 and utc(request['boundary']) <= now < utc(request['valid_until'])
                 and pair == quote['pair'] and pair in account.binding['pairs']
                 and pair in (getattr(bot.exchange, '_markets', None) or {})
                 and quote['order_type'] == 'limit' and utc(quote['observed_at']) <= now < utc(quote['valid_until'])
                 and (delta['state'] in ('REDUCE','CLOSE') or control['new_entries_allowed'] is True),
                 'live_rule_pricing_original_changed')
            lot = live_net_order_quantity(bot.exchange, pair, delta, ordertype='limit', rate=quote['rate'],
                                           leverage=request['leverage'], stoploss=bot.strategy.stoploss,
                                           initial_minimum=request.get('initial_minimum') is True)
            need(lot['side'] == quote['side'], 'live_rule_pricing_original_changed')
            body = {'run_id': request['run_id'], 'revision_sha256': request['revision_sha256'],
                    'decision_sha256': request['decision_sha256'], 'pricing_sha256': pricing_hash,
                    'process_start_ticks': self.process_ticks(), 'quantity': lot}
            if request.get('initial_minimum') is True:
                body['initial_stoploss'] = str(bot.strategy.stoploss)
            latest = read_fixed(control_path, account.owner, 50_000)
            now = utc(account.clock())
            check_entry_control(account.binding, latest, now=now)
            need(latest.get('live_rule_execution') == 'SIGNED_NET_TARGET_V1'
                 and latest.get('live_rule_revision_sha256') == request['revision_sha256']
                 and latest['reconciliation'] == 'PASS' and 'live_target_order' not in latest
                 and read_fixed(pricing_path, account.owner, 50_000)['request'] == request
                 and now < utc(request['valid_until']),
                 'live_rule_pricing_original_changed')
            pin = h(body)
            atomic_bytes(Path(account.guard.state) / 'live_rule_priced_target.json',
                         encoded(dict(body, quantity_sha256=pin)).encode(), maximum=self.receipt_limit)
            return {'state': lot['state'], 'quantity_sha256': pin}
        except FileNotFoundError:
            return None
        except (OSError, ValueError, KeyError, TypeError, AttributeError, ArithmeticError):
            return {'state': 'NATIVE_TARGET_PRICING_UNAVAILABLE'}

    def _evaluation_sources(self, revision, pin, active, now):
        account = self.account
        binding = account.binding
        control = read_fixed(account.guard.control, account.owner, 50_000)
        check_entry_control(binding, control, now=now)
        need(h(revision) == pin == control.get('live_rule_revision_sha256')
             and revision['writer_run_id'] == binding['run_id']
             and revision['writer_package_sha256'] == binding['package_sha256']
             and utc(revision['staged_at']) <= now, 'live_rule_decision_input_changed')
        published = revision['rules']
        active_now = [source for source in published if utc(source['source_at']) <= now < utc(source['expires_at'])]
        expired = {source['package_sha256'] for source in published
                   if utc(source['source_at']) < utc(source['expires_at']) <= now}
        exit_only = control.get('live_rule_exit_only_packages', [])
        need(type(exit_only) is list and all(type(package) is str for package in exit_only)
             and exit_only == sorted(set(exit_only)) and set(exit_only) <= expired,
             'live_rule_exit_only_scope_changed')
        need(list(active) == active_now
             and len({source['package_sha256'] for source in published}) == len(published),
             'live_rule_decision_members_changed')
        members = {source['package_sha256'] for source in active_now} | set(exit_only)
        return [source for source in published if source['package_sha256'] in members], exit_only

    def _history_recovery(self, decision):
        pages = decision.get('history_pages')
        if pages is None:
            try:
                path = Path(self.account.guard.state) / 'live_rule_history_recovery.json'
                saved = read_fixed(path, os.geteuid(), self.receipt_limit)
                if (type(saved) is not dict or set(saved) != {'decision_sha256', 'pages', 'pages_sha256'}
                        or saved['decision_sha256'] != decision['decision_sha256']
                        or type(saved['pages']) is not dict or h(saved['pages']) != saved['pages_sha256']):
                    return None
                pages = saved['pages']
            except (OSError, TypeError, ValueError, KeyError):
                return None
        if type(pages) is not dict:
            return None
        material = {}
        for pair, rows in pages.items():
            if (type(pair) is not str or type(rows) is not list or not 0 < len(rows) <= 1500
                    or any(type(row) is not list or len(row) != 6 for row in rows)):
                return None
            material[pair] = tuple(tuple(row) for row in rows)
        return material

    def _prior_decision(self, path):
        try:
            raw = read_fixed_bytes(path, os.geteuid(), self.receipt_limit)
        except FileNotFoundError:
            return None
        try:
            saved = json.loads(raw)
            need(encoded(saved).encode() == raw
                 and h({key: value for key, value in saved.items() if key != 'decision_sha256'})
                 == saved['decision_sha256'], 'live_rule_decision_receipt_changed')
            return saved
        except (ValueError, TypeError, KeyError, AttributeError) as error:
            raise Blocked('live_rule_decision_receipt_changed') from error

    def _check_current(self, pin, members, exit_only, boundary, deadline):
        account = self.account
        control = read_fixed(account.guard.control, account.owner, 50_000)
        now = utc(account.clock())
        check_entry_control(account.binding, control, now=now)
        need(control.get('live_rule_revision_sha256') == pin and boundary <= now < deadline
             and all(utc(source['source_at']) <= now
                     and (utc(source['expires_at']) <= now) == (source['package_sha256'] in exit_only)
                     for source in members),
             'live_rule_decision_input_changed')
        need(control.get('live_rule_exit_only_packages', []) == exit_only,
             'live_rule_exit_only_scope_changed')

    def _signals(self, source, files, market, now, boundary, interval, flow, *, exit_only, panel=None):
        from freqtrade.enums import RunMode
        from freqtrade.resolvers import StrategyResolver

        fragment = json.loads(files['config_fragment.json'])
        pairs, timeframe = source['pairs'], source['timeframe']
        need(fragment['pairs'] == pairs and fragment['timeframe'] == timeframe
             and fragment['trading_mode'] == 'futures' and fragment['margin_mode'] == 'isolated',
             'live_rule_signed_market_scope')
        with TemporaryDirectory(prefix='.live-rule-', dir=self.account.guard.state) as directory:
            input_root = Path(directory)
            strategies = input_root / 'strategies'
            strategies.mkdir()
            (strategies / 'strategy.py').write_bytes(files['strategy.py'])
            mode = source['params_mode']
            if mode == 'OFFICIAL_SIDECAR':
                (strategies / 'strategy.json').write_bytes(files['params.json'])
            else:
                need(mode == 'SOURCE_FROZEN_METADATA' or
                     (mode == 'DEFAULTS' and json.loads(files['params.json']) == {}),
                     'live_rule_parameter_mode')
            config = {'user_data_dir': input_root, 'strategy': source['strategy_class'],
                      'timeframe': timeframe, 'trading_mode': 'futures', 'margin_mode': 'isolated',
                      'runmode': RunMode.LIVE, 'dry_run': False, 'candle_type_def': market.candle_type,
                      'stake_currency': 'USDT', 'exchange': {'name': 'binance', 'pair_whitelist': list(pairs)}}
            strategy = StrategyResolver.load_strategy(config)
            if market.rows <= strategy.startup_candle_count:
                # Parameters are loaded by the SDK at bot start.  When the
                # history is already insufficient, load and verify them
                # without invoking strategy hooks that need unavailable data.
                strategy.ft_load_hyper_params(False)
                self.source_check(source, strategy, input_root=input_root)
                raise RuleWarmupUnavailable(market.rows, strategy.startup_candle_count, market.sha256)
            provider = RuleDataProvider(market, pairs, config['runmode'],
                                        reuse_closed_panel=source['strategy_sha256'] in _FROZEN_PANEL_JOIN_REUSE_SOURCES)
            strategy.dp = provider
            selected_flow = None
            selected_panel = None
            flow_missing = False

            def closed_market(requested):
                nonlocal selected_flow, flow_missing
                if requested != int(boundary.timestamp() * 1000) or not callable(flow):
                    flow_missing = True
                    return None
                if selected_flow is None:
                    snapshot = flow(requested)
                    if snapshot is None or not set(pairs) <= snapshot.keys():
                        flow_missing = True
                        return None
                    selected_flow = {pair: snapshot[pair] for pair in pairs}
                return dict(selected_flow)

            attach = getattr(strategy, 'bind_closed_market', None)
            if callable(attach):
                attach(closed_market)
            attach_panel = getattr(strategy,'bind_closed_panel',None)
            if callable(attach_panel):
                boundary_ms = int(boundary.timestamp()*1000)
                try:
                    selected_panel = closed_panel_snapshot(panel,pairs,boundary_ms)
                except Blocked:
                    if market.extended_pairs:
                        raise Blocked('live_rule_extended_panel_unavailable') from None
                    raise
                if market.extended_pairs:
                    need(all([row[0] for row in selected_panel[pair]] ==
                             [int(value.timestamp()*1000) for value in market.frames[pair]['date']]
                             for pair in pairs), 'live_rule_extended_panel_unavailable')
                provider.bind_closed_panel(selected_panel)

                def panel_fields(requested):
                    need(requested == boundary_ms,'live_rule_closed_panel_boundary')
                    return dict(selected_panel)

                attach_panel(panel_fields)
            strategy.ft_bot_start()
            self.source_check(source, strategy, input_root=input_root)
            if market.rows <= strategy.startup_candle_count:
                raise RuleWarmupUnavailable(market.rows, strategy.startup_candle_count, market.sha256)
            strategy.bot_loop_start(current_time=now)
            with _reuse_frozen_panel(source, strategy, provider):
                strategy.analyze(list(pairs))
            need(not flow_missing, 'live_rule_closed_flow_unavailable')
            signals = {}
            for pair in pairs:
                frame = provider.analyzed.get(pair)
                need(frame is not None, 'live_rule_analysis_missing')
                latest, opened = strategy.get_latest_candle(pair, timeframe, frame)
                need(latest is not None and opened == boundary - interval, 'live_rule_analysis_stale')
                if selected_flow is not None:
                    need(bool(latest.get('flow_complete', False)), 'live_rule_closed_flow_incomplete')
                direction = None
                if not exit_only:
                    direction, _ = strategy.get_entry_signal(pair, timeframe, frame)
                _, exit_long, _ = strategy.get_exit_signal(pair, timeframe, frame, is_short=False)
                _, exit_short, _ = strategy.get_exit_signal(pair, timeframe, frame, is_short=True)
                signals[pair] = {'entry': None if direction is None else direction.value,
                                 'exit_long': bool(exit_long), 'exit_short': bool(exit_short)}
        result = {'package_sha256': source['package_sha256'], 'source_sha256': source['strategy_sha256'],
                  'params_sha256': source['params_sha256'], 'config_sha256': source['config_fragment_sha256'],
                  'closed_flow_sha256': None if selected_flow is None else h(selected_flow),
                  'signals': signals}
        if selected_panel is not None:
            result['closed_panel_sha256'] = h(selected_panel)
        if exit_only:
            result['exit_only'] = True
        return result


def execute_target_order(bot, plan, trade=None):
    """Dispatch once through the native hooks with the caller's order authority.

    The protected Worker and Wire validate the actual exchange request after
    strategy, wallet and venue constraints have run. A native refusal or an
    uncertain result is returned to the caller for its normal reconciliation.
    """
    from freqtrade.enums import ExitCheckTuple, ExitType, TradingMode
    from executor.position_policy import decimal

    action = plan['action']
    if action not in ('OPEN', 'ADD', 'REDUCE', 'CLOSE') or bot.trading_mode != TradingMode.FUTURES:
        raise ValueError('live_target_native_action_or_market')
    pair, side, ordertype = plan['pair'], plan['side'], plan['order_type']
    reducing = action in ('REDUCE', 'CLOSE')
    if (side not in ('buy', 'sell') or ordertype not in ('limit', 'market')
            or plan['reduce_only'] is not reducing):
        raise ValueError('live_target_native_order_shape')

    quantity, rate, leverage = (decimal(plan[key]) for key in ('amount', 'rate', 'leverage'))
    native_quantity, native_rate, native_leverage = map(float, (quantity, rate, leverage))
    if (quantity <= 0 or rate <= 0 or leverage < 1
            or decimal(native_quantity) != quantity or decimal(native_rate) != rate
            or decimal(native_leverage) != leverage):
        raise ValueError('live_target_native_amount_price_or_leverage')

    trade_id = plan['trade_id']
    selected_position = decimal(plan['position_quantity']) if 'position_quantity' in plan else None
    if action == 'OPEN':
        if trade is not None or trade_id is not None or selected_position not in (None, 0):
            raise ValueError('live_target_native_unexpected_trade')
    else:
        if (trade is None or type(trade_id) is not int or trade_id <= 0
                or trade.id != trade_id or trade.pair != pair or not trade.is_open
                or decimal(trade.leverage) != leverage):
            raise ValueError('live_target_native_trade_changed')
        if side != (trade.exit_side if reducing else trade.entry_side):
            raise ValueError('live_target_native_trade_side_changed')
        if trade.has_open_orders:
            return False
        held = decimal(trade.amount)
        signed_held = -held if trade.entry_side == 'sell' else held
        if (selected_position not in (None, signed_held) or held <= 0
                or (action == 'CLOSE' and quantity != held) or (action == 'REDUCE' and quantity >= held)):
            raise ValueError('live_target_native_held_quantity_changed')

    if not reducing:
        return bot.execute_entry(
            pair, float(quantity * rate / leverage), price=native_rate,
            is_short=side == 'sell', ordertype=ordertype, enter_tag=plan.get('enter_tag'),
            trade=trade, mode='initial' if action == 'OPEN' else 'pos_adjust', leverage_=native_leverage,
        )

    exit_type = ExitType.PARTIAL_EXIT if action == 'REDUCE' else ExitType.EXIT_SIGNAL
    return bot.execute_trade_exit(
        trade, native_rate, ExitCheckTuple(exit_type=exit_type), ordertype=ordertype,
        sub_trade_amt=native_quantity if action == 'REDUCE' else None, skip_custom_exit_price=True,
    )


def verify_target_limit(bot, plan, position_plan=None):
    from executor.position_policy import live_net_order_quantity

    position = Decimal(plan['position_quantity'])
    target = Decimal(plan['target_quantity'])
    delta = {
        'state': plan['action'], 'order_ids': [], 'position_quantity': plan['position_quantity'],
        'effective_target_quantity': plan['target_quantity'], 'residual_quantity': str(target-position),
        'in_flight_quantity': plan['in_flight_quantity'],
    }
    lot = live_net_order_quantity(
        bot.exchange, plan['pair'], delta, ordertype='limit', rate=plan['rate'],
        leverage=plan['leverage'], stoploss=bot.strategy.stoploss,
        initial_minimum=(position_plan or {}).get('live_initial_minimum') is True,
    )
    if lot['state'] != 'READY' or Decimal(lot['amount']) != Decimal(plan['amount']):
        raise ValueError('live_target_limit_native_lot_changed')
    if plan['action'] == 'OPEN' and position_plan and 'maintenance_upper' in position_plan:
        from freqtrade.exchange.exchange_utils import ROUND_DOWN, ROUND_UP

        short = plan['side']=='sell'
        stoploss = float(bot.strategy.stoploss)
        rate = float(plan['rate'])
        raw_stop = rate*(1-stoploss if short else 1+stoploss)
        rounding = ROUND_DOWN if short else ROUND_UP
        stop = bot.exchange.price_to_precision(plan['pair'],raw_stop,rounding_mode=rounding)
        if (Decimal(str(stoploss)) != Decimal(position_plan['stoploss'])
                or Decimal(str(stop)) != Decimal(position_plan['stop_price'])
                or bot.config.get('liquidation_buffer') != 0):
            raise ValueError('live_target_native_open_protection_changed')


def reduce_published_target(bot, guard, ordinary, rule_inputs):
    """Apply an exact Root reduction through the original exit and Wire hooks."""
    from freqtrade.persistence import Trade
    from executor.live_orders_v1 import target_trade_identity

    approved = (rule_inputs or {}).get('decision') or {}
    if not rule_inputs or rule_inputs.get('revision_sha256') is None:
        return None
    with bot._exit_lock:
        try:
            ordinary.lease.verify()
            control = read_fixed(guard.control, ordinary.account.owner, 50_000)
            plan = control.get('live_target_order') or {}
            if plan.get('action') not in ('REDUCE', 'CLOSE'):
                return None
            now = datetime.now(timezone.utc)
            check_entry_control(bot._qf_binding, control, now=now)
            timed = plan.get('timed_exit')
            if timed is None:
                if approved.get('state') != 'SIGNALS_EVALUATED':
                    return None
                current = (plan['decision_sha256']==approved['decision_sha256'] and plan['signal_at']==approved['boundary'])
            else:
                current = (rule_inputs.get('state')=='VERIFIED_INPUTS'
                    and plan['decision_sha256']==plan['targets_sha256']
                    and _timed_exit_matches(timed,plan['decision_sha256'],plan['pair'],plan['trade_id'],
                        plan['position_quantity'],plan['target_quantity'],plan['signal_at'],now))
            if (control['reconciliation'] != 'PASS'
                    or any(control.get(key) for key in ('live_retirement', 'live_retirement_hold', 'live_retirement_error'))
                    or plan['revision_sha256'] != control.get('live_rule_revision_sha256')
                    or plan['revision_sha256'] != rule_inputs['revision_sha256']
                    or not current
                    or not utc(plan['signal_at']) <= now < utc(plan['valid_until'])
                    or plan['reduce_only'] is not True or Decimal(plan['in_flight_quantity']) != 0
                    or type(plan['trade_id']) is not int):
                return {'state': 'TARGET_REDUCTION_NOT_CURRENT'}
            trade = Trade.session.get(Trade, plan['trade_id'])
            if (trade is None or trade.pair != plan['pair'] or not bot._qf_live_wire.owns_target_trade(trade)
                    or target_trade_identity(trade) != plan['target_trade']):
                return {'state': 'TARGET_REDUCTION_TRADE_UNAVAILABLE'}
            # The SDK cancels exchange stops before it submits an exit. Leave
            # independently live protection to the original management path.
            if any(order.ft_is_open for order in trade.orders):
                return {'state': 'TARGET_REDUCTION_WAIT_ORIGINAL_ORDER'}
            with bot._qf_live_wire.tx() as connection:
                if bot._qf_live_wire.row(connection, plan['client_order_id']) is not None:
                    return {'state': 'TARGET_REDUCTION_ORIGINAL_WIRE_EXISTS'}
            context = {'kind': 'EXIT', 'trade': trade, 'trade_id': trade.id, 'pair': trade.pair,
                       'exchange': bot.exchange, 'signal_at': plan['signal_at'], 'live_target_order': plan}
            token = guard.context.set(context)
            try:
                accepted = execute_target_order(bot, plan, trade)
                return {'state': 'TARGET_REDUCTION_NATIVE_RETURNED', 'accepted': accepted is True,
                        'client_order_id': plan['client_order_id']}
            finally:
                guard.context.reset(token)
        except Exception as error:
            return {'state': 'TARGET_REDUCTION_AWAIT_ORIGINAL_RECONCILIATION', 'reason': type(error).__name__}


def target_add_trade(guard, plan):
    from executor.live_orders_v1 import target_trade_identity

    context = guard.context.get() or {}
    trade = context.get('trade')
    if plan is None or plan.get('action') != 'ADD' or trade is None:
        return None
    identity = target_trade_identity(trade)
    held = -Decimal(str(trade.amount)) if trade.is_short else Decimal(str(trade.amount))
    if identity == plan['target_trade'] and held == Decimal(plan['position_quantity']):
        return dict(identity, position_quantity=str(held))
    return None


def _native_target_open_allowed(bot, plan):
    from freqtrade.enums import SignalDirection
    from freqtrade.persistence import PairLocks

    pair = plan['pair']
    side = SignalDirection.SHORT if plan['side'] == 'sell' else SignalDirection.LONG
    if (pair not in bot.active_pair_whitelist or not bot.get_free_open_trades()
            or bot.strategy.is_pair_locked(pair, side=side)
            or PairLocks.is_pair_locked(pair, now=utc(plan['signal_at']), side=side)):
        return False
    depth = bot.config.get('entry_pricing', {}).get('check_depth_of_market', {})
    return (not depth.get('enabled') or depth.get('bids_to_ask_delta', 0) <= 0
            or bot._check_depth_of_market(pair, depth, side=side))


def enter_published_target(bot, guard, ordinary, rule_inputs):
    """Use the original request and SDK for one explicitly offered net entry."""
    from freqtrade.persistence import Trade
    from executor.live_orders_v1 import target_trade_identity

    approved = (rule_inputs or {}).get('decision') or {}
    if approved.get('state') != 'SIGNALS_EVALUATED':
        return None
    with bot._exit_lock:
        try:
            ordinary.lease.verify()
            control = read_fixed(guard.control, ordinary.account.owner, 50_000)
            plan = control.get('live_target_order') or {}
            if control.get('live_rule_execution') != 'SIGNED_NET_TARGET_V1' or plan.get('action') not in ('OPEN', 'ADD'):
                return None
            now = datetime.now(timezone.utc)
            check_entry_control(bot._qf_binding, control, now=now)
            if (control['reconciliation'] != 'PASS' or not control['new_entries_allowed']
                    or any(control.get(key) for key in ('live_retirement', 'live_retirement_hold', 'live_retirement_error'))
                    or plan['revision_sha256'] != control.get('live_rule_revision_sha256')
                    or plan['revision_sha256'] != rule_inputs['revision_sha256']
                    or plan['decision_sha256'] != approved['decision_sha256']
                    or plan['signal_at'] != approved['boundary']
                    or not utc(plan['signal_at']) <= now < utc(plan['valid_until'])):
                return {'state': 'TARGET_ENTRY_NOT_CURRENT'}
            local = [trade for trade in Trade.get_open_trades() if trade.pair == plan['pair']]
            trade = None
            if plan['action'] == 'ADD':
                if (len(local) != 1 or target_trade_identity(local[0]) != plan['target_trade']
                        or local[0].has_open_orders or not bot._qf_live_wire.owns_target_trade(local[0])):
                    return {'state': 'TARGET_ENTRY_ORIGINAL_TRADE_UNAVAILABLE'}
                trade = local[0]
            elif local:
                return {'state': 'TARGET_ENTRY_ORIGINAL_TRADE_UNAVAILABLE'}
            elif not _native_target_open_allowed(bot, plan):
                return {'state': 'TARGET_ENTRY_NATIVE_PROTECTION'}
            entry = control['live_target_entry']
            position_plan = entry['position_plan']
            if position_plan['live_target_order'] != plan:
                return {'state': 'TARGET_ENTRY_POSITION_PLAN_CHANGED'}
            order_plan = entry['order_plan']
            client = plan['client_order_id']
            with bot._qf_live_wire.tx() as connection:
                if bot._qf_live_wire.row(connection, client) is not None:
                    return {'state': 'TARGET_ENTRY_ORIGINAL_WIRE_EXISTS'}
            direction = 'long' if plan['side'] == 'buy' else 'short'
            armed, reason, stored_client = ordinary.begin_entry(plan['pair'], plan['signal_at'], direction,
                notional=order_plan['notional'], fee_rate=order_plan['fee_rate'], order_plan=order_plan,
                position_plan=position_plan, commission_quote=entry.get('commission_quote'))
            if not armed:
                return {'state': 'TARGET_ENTRY_WAIT_ORIGINAL_PERMIT', 'reason': reason, 'client_order_id': client}
            need(stored_client == client, 'live_target_original_client_changed')
            context = {'kind': 'ENTRY', 'pair': plan['pair'], 'signal_at': plan['signal_at'],
                       'trade': trade, 'client_id': client, 'order_plan': order_plan,
                       'position_plan': position_plan, 'live_target_order': plan}
            token = guard.context.set(context)
            try:
                accepted = execute_target_order(bot, plan, trade)
                return {'state': 'TARGET_ENTRY_NATIVE_RETURNED', 'accepted': accepted is True,
                        'client_order_id': client}
            finally:
                try:
                    ordinary.finish_entry(client)
                finally:
                    guard.context.reset(token)
        except Exception as error:
            return {'state': 'TARGET_ENTRY_AWAIT_ORIGINAL_RECONCILIATION', 'reason': type(error).__name__}


class OrdinaryAccount:
    def __init__(self,binding,guard,worker_lock,*,control_owner=0,clock=None):
        self.binding,self.guard=dict(binding),guard;self.clock=clock or (lambda:datetime.now(timezone.utc))
        need(binding.get('account_execution_role')=='ORIGINAL_STRATEGY'
             and binding['account_gate_scope'].get('entry_mode')=='STRATEGY'
             and ('daily_config_sha256' not in binding
                  or binding.get('daily_execution_role') == 'OWNER_DAILY_DIAGNOSTIC'),
             'ordinary_explicit_role_required')
        self._fixed_incident_target=fixed_incident_target(self.binding) if binding['mode']=='DRYRUN' else False
        self.lease=WorkerLease(worker_lock,Path(guard.state)/'worker.lock')
        self.account=WorkerPermit(binding,guard,control_owner=control_owner,clock=self.clock)
    @contextmanager
    def tx(self):
        self.lease.verify()
        c=sqlite3.connect(self.guard.db,timeout=2)
        try:
            c.execute('PRAGMA synchronous=FULL');c.execute('BEGIN IMMEDIATE')
            yield c;c.commit()
        except BaseException:c.rollback();raise
        finally:c.close()
    def expire_precreate(self):
        """A persisted CREATE_ATTEMPTED is never timed out or refunded."""
        with self.tx() as c:
            rows=c.execute("SELECT client_id,body FROM account_native_requests WHERE phase IN ('REQUESTED','ARMED') LIMIT 129").fetchall()
            need(len(rows)<=128,'ordinary_pending_bound')
            for key,raw in rows:
                body=json.loads(raw)
                if utc(self.clock())>=utc(body['signal_at'])+timedelta(seconds=self.account.cfg['signal_ttl_seconds']):
                    self.account.abort(c,key,'SIGNAL_EXPIRED_WITHOUT_ORIGINAL_CREATE')
    def entry_identity(self,pair,signal_at,direction):
        key=hashlib.sha256(f'{self.binding["run_id"]}|{pair}|{signal_at}|{direction}'.encode()).hexdigest()
        return key,'qf-'+key[:28]
    def net_only(self):
        try:
            return read_fixed(self.guard.control,self.account.owner,50_000).get('live_rule_execution')=='SIGNED_NET_TARGET_V1'
        except (OSError,ValueError):
            return True
    def frozen_request(self,pair,signal_at,direction):
        self.lease.verify();self.expire_precreate()
        _,client=self.entry_identity(pair,signal_at,direction)
        with closing(sqlite3.connect(self.guard.db)) as c, c:
            return self.account.row(c,client)
    def begin_entry(self,pair,signal_at,direction,*,notional=None,fee_rate=None,order_plan=None,position_plan=None,commission_quote=None):
        self.lease.verify();self.expire_precreate()
        if direction not in ('long','short') or (direction=='short'
                and self.binding['mode']!='LIVE' and not is_dynamic(self.binding)):
            return False,'ordinary_direction_not_authorized',None
        target=position_plan.get('live_target_order') if isinstance(position_plan,dict) else None
        allowed,reason=self.guard.allow(target=target) if target is not None else self.guard.allow()
        if not allowed:return False,reason,None
        try:entry_source=self._incident_request_filter(pair,signal_at)
        except (Blocked,KeyError,TypeError,ValueError,AttributeError,OverflowError,InvalidOperation,OSError) as exc:return False,'ordinary_incident_request_rejected:'+str(exc),None
        if target is not None:
            client=target['client_order_id']
            key=h(['LIVE_NET_TARGET',self.binding['run_id'],client,signal_at,pair,direction])
        else:key,client=self.entry_identity(pair,signal_at,direction)
        with self.tx() as c:
            row=self.account.row(c,client)
            if row and row['phase']!='REQUESTED':return False,'original_signal_already_attempted_or_closed',client
            if c.execute('SELECT 1 FROM signals WHERE key=?',(key,)).fetchone():
                self.account.abort(c,client,'ORIGINAL_SIGNAL_ALREADY_ATTEMPTED');return False,'signal_already_attempted',client
            try:ready=self.account.predispatch(c,client_id=client,slot=signal_at,pair=pair,
                notional=notional,fee_rate=fee_rate,order_plan=order_plan,position_plan=position_plan,commission_quote=commission_quote,entry_source=entry_source)
            except Blocked as exc:
                self.account.abort(c,client,'PREDISPATCH_REJECTED:'+str(exc));return False,str(exc),client
            if not ready:return False,'WAIT_ROOT_ACCOUNT_PERMIT',client
            # Same transaction: permit ARMED and the ORIGINAL signal reservation.
            c.execute('INSERT INTO signals VALUES(?,?)',(key,stamp(self.clock())))
        return True,key,client
    def _incident_request_filter(self,pair,signal_at):
        """Finite Root offer permits REQUESTED creation, never create_order.
        Consumes existing protected entry control, before any request/signal write.
        Mode is selected by the fixed SOURCE pin and protected input binding,
        never by whether this mutable projection happens to retain markers.
        Genuine non-target v1 follows its original flow unchanged.
        """
        control=read_fixed(self.guard.control,self.account.owner,50000)
        account=control.get('account_gate',{})
        if not self._fixed_incident_target:
            need(type(account) is dict and not
              {'risk_kind','incident_request_offer','incident_new_entries_allowed'}&set(account),
              'ordinary_incident_fixed_source_target_required')
            return account.get('entry_source')
        need(type(account) is dict,'ordinary_incident_complete_account_projection')
        need(account.get('risk_kind')=='KEYLESS_TEST_SINGLE_INCIDENT_R3','ordinary_incident_projection_version')
        # G0 guard.allow() is not proof about this independently read G1.
        # Recheck the ORIGINAL entry conditions on the SAME protected object
        # whose finite offer is consumed below; never re-read a different G2.
        now=utc(self.clock());binding=self.guard.binding
        need(control['package_sha256']==binding['package_sha256'] and control['run_id']==binding['run_id']
          and control['observed_at'].endswith('Z') and control['valid_until'].endswith('Z')
          and utc(control['observed_at'])<=now
          and (now-utc(control['observed_at'])).total_seconds()<=20
          and now<utc(control['valid_until']) and now<utc(binding['expires_at'])
          and control['reconciliation']=='PASS' and control['new_entries_allowed'] is True
          and type(account['incident_new_entries_allowed']) is bool and account['incident_new_entries_allowed'] is True,
          'ordinary_incident_current_entry_control_closed')
        equity,day,peak=(Decimal(control[k]) for k in ('equity','day_start_equity','peak_equity'))
        need(all(x.is_finite() and x>0 for x in (equity,day,peak))
          and equity>day*Decimal('.95') and equity>peak*Decimal('.80'),
          'ordinary_incident_current_risk_basis_or_loss_limit')
        offer=account.get('incident_request_offer')
        need(type(offer) is dict and set(offer)=={'schema_version','kind','scope','intent','intent_sha256','expires_at','effective_source_commit'}
          and type(offer['schema_version']) is int and offer['schema_version']==1
          and offer['kind']=='ONE_FROZEN_REQUEST_NOT_ORDER_PERMISSION' and offer['scope']==self.account.scope,
          'ordinary_incident_offer_schema')
        key=hashlib.sha256(f'{self.binding["run_id"]}|{pair}|{signal_at}|long'.encode()).hexdigest()
        expected=self.account.expected('qf-'+key[:28],signal_at,pair)
        deadline=utc(signal_at)+timedelta(seconds=self.account.cfg['signal_ttl_seconds'])
        need(offer['intent']==expected and offer['intent_sha256']==h(expected)
          and offer['effective_source_commit']==self.account.cfg['source_commit']
          and offer['expires_at']==stamp(deadline) and utc(signal_at)<=now<deadline,
          'ordinary_incident_only_frozen_signal')
    def finish_entry(self,client):
        # The original method returned/raised, and this sole thread is back.
        # ARMED proves the protected before_create hook was never crossed.
        with self.tx() as c:
            row=self.account.row(c,client)
            if row and row['phase']=='ARMED':self.account.abort(c,client,'ORIGINAL_ENTRY_RETURNED_BEFORE_CREATE')
    def before_create(self,kwargs):
        self.lease.verify()
        signal=self.guard.context.get()
        need(signal and signal.get('kind')=='ENTRY' and signal.get('client_id'),'ordinary_original_entry_context_required')
        target=signal.get('live_target_order')
        if target is None:self.account.before_create(signal['client_id'],kwargs)
        else:self.account.before_create(signal['client_id'],kwargs,target_trade=target_add_trade(self.guard,target))
        return signal['client_id']
    def returned(self,client,result):self.account.returned(client,result)
    def unknown(self,client):self.account.unknown(client)

def prepare_ordinary_bridge(binding,guard,lock,*,input_root=Path('/input'),control_owner=0):
    cfg=read_protected(input_root/'account_gate_config.json',owner=control_owner)
    need(h(cfg)==binding['account_gate_config_sha256'] and cfg==binding['account_gate_scope'],'ordinary_config_hash_binding')
    return OrdinaryAccount(binding,guard,lock,control_owner=control_owner)
