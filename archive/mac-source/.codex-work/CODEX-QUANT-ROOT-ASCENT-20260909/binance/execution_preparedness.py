"""Fixture-only coordinator; no network client, credential loader, or live switch.

An injected adapter exercises existing Freqtrade order methods. This journal is
local test evidence, never the canonical trading ledger or proof of testnet fills.
"""
from dataclasses import asdict, dataclass
from decimal import Decimal
import hashlib
import json
import sqlite3

ROUTES = {'spot_testnet': 'https://testnet.binance.vision',
          'usdm_testnet': 'https://demo-fapi.binance.com'}
TERMINAL = {'FILLED', 'CANCELED', 'EXPIRED', 'REJECTED'}
MAX_REQUESTS_PER_INTENT = 6


@dataclass(frozen=True)
class Intent:
    request_id: str
    product: str = 'spot_testnet'
    symbol: str = 'BTC/USDT'
    side: str = 'buy'
    quantity: str = '0.001'
    price: str = '100'

    def payload(self):
        if self.product not in ROUTES or self.side not in ('buy', 'sell'):
            raise ValueError('unsupported product or side')
        if not self.request_id or len(self.request_id) > 128 or not self.symbol:
            raise ValueError('missing bounded intent identity')
        for value in (self.quantity, self.price):
            number = Decimal(value)
            if not number.is_finite() or number <= 0:
                raise ValueError('quantity and price must be positive and finite')
        return json.dumps(asdict(self), sort_keys=True, separators=(',', ':'))


class Deferred(Exception):
    def __init__(self, retry_at_ms, category='RATE_LIMIT'):
        super().__init__(category)
        self.retry_at_ms = retry_at_ms
        self.category = category


class Rejected(Exception):
    pass


class Coordinator:
    def __init__(self, database, adapter, now_ms):
        if adapter.evidence_kind != 'INJECTED_FIXTURE_NOT_TESTNET':
            raise ValueError('only explicit non-network fixture adapters are accepted')
        self.adapter = adapter
        self.now_ms = now_ms
        self.db = sqlite3.connect(database, timeout=2)
        self.db.execute('PRAGMA synchronous=FULL')
        self.db.execute('''CREATE TABLE IF NOT EXISTS intents (
            request_id TEXT PRIMARY KEY, payload TEXT NOT NULL, client_id TEXT NOT NULL UNIQUE,
            state TEXT NOT NULL, filled TEXT NOT NULL DEFAULT '0', order_id TEXT,
            retry_at_ms INTEGER NOT NULL DEFAULT 0, attempts INTEGER NOT NULL DEFAULT 0,
            evidence_kind TEXT NOT NULL, error_category TEXT)''')
        self.db.row_factory = sqlite3.Row

    def close(self):
        self.db.close()

    def get(self, request_id):
        row = self.db.execute('SELECT * FROM intents WHERE request_id=?', (request_id,)).fetchone()
        if row is None:
            raise KeyError(request_id)
        return dict(row)

    def submit(self, intent):
        payload = intent.payload()
        client_id = 'qf-fixture-' + hashlib.sha256(payload.encode()).hexdigest()[:24]
        # Commit intent before the side effect. A crash here must reconcile, not resubmit.
        with self.db:
            inserted = self.db.execute('''INSERT OR IGNORE INTO intents
                (request_id,payload,client_id,state,evidence_kind) VALUES(?,?,?,?,?)''',
                (intent.request_id, payload, client_id, 'SUBMIT_UNKNOWN',
                 'INJECTED_FIXTURE_NOT_TESTNET')).rowcount
        row = self.get(intent.request_id)
        if row['payload'] != payload:
            raise ValueError('request identity reused with different economic intent')
        if not inserted:
            return row
        return self._call(row, 'submit')

    def cancel(self, request_id):
        row = self.get(request_id)
        if row['state'] in TERMINAL or self.now_ms() < row['retry_at_ms']:
            return row
        if row['attempts'] >= MAX_REQUESTS_PER_INTENT:
            return self.reconcile(request_id)
        if row['state'] not in ('OPEN', 'PARTIALLY_FILLED'):
            return self.reconcile(request_id)
        with self.db:
            changed = self.db.execute('''UPDATE intents SET state='CANCEL_UNKNOWN'
                WHERE request_id=? AND state=? AND attempts=?''',
                (request_id, row['state'], row['attempts'])).rowcount
        return self._call(self.get(request_id), 'cancel') if changed else self.get(request_id)

    def reconcile(self, request_id):
        row = self.get(request_id)
        if row['state'] in TERMINAL or self.now_ms() < row['retry_at_ms']:
            return row
        if row['attempts'] >= MAX_REQUESTS_PER_INTENT:
            with self.db:
                self.db.execute("UPDATE intents SET error_category='RECONCILE_BUDGET_EXHAUSTED' WHERE request_id=?", (request_id,))
            return self.get(request_id)
        return self._call(row, 'query')

    def _call(self, row, action):
        if row['attempts'] >= MAX_REQUESTS_PER_INTENT:
            return self.get(row['request_id'])
        with self.db:
            claimed = self.db.execute('''UPDATE intents SET attempts=attempts+1,
                retry_at_ms=? WHERE request_id=? AND attempts=?''',
                (self.now_ms() + 1000, row['request_id'], row['attempts'])).rowcount
        if not claimed:
            return self.get(row['request_id'])
        try:
            response = getattr(self.adapter, action)(json.loads(row['payload']), row['client_id'], row['order_id'])
            return self._observe(row['request_id'], response)
        except Deferred as exc:
            deadline = max(int(exc.retry_at_ms), self.now_ms() + 1000)
            category = exc.category
        except Rejected:
            if action == 'submit':
                with self.db:
                    self.db.execute("UPDATE intents SET state='REJECTED',error_category='DEFINITIVE_REJECT' WHERE request_id=?", (row['request_id'],))
                return self.get(row['request_id'])
            deadline, category = self.now_ms() + 1000, 'RECONCILE_REQUIRED'
        except Exception:
            # Exceptions may contain URLs, signatures, headers, or account details.
            deadline, category = self.now_ms() + 1000, 'UNKNOWN_RECONCILE_REQUIRED'
        with self.db:
            self.db.execute('UPDATE intents SET retry_at_ms=?,error_category=? WHERE request_id=?',
                            (deadline, category, row['request_id']))
        return self.get(row['request_id'])

    def _observe(self, request_id, response):
        if not isinstance(response, dict):
            raise ValueError('missing observed order')
        row = self.get(request_id)
        intent = json.loads(row['payload'])
        if response.get('clientOrderId') != row['client_id'] or response.get('symbol') != intent['symbol']:
            raise ValueError('order identity mismatch')
        if not response.get('id') or (row['order_id'] and str(response['id']) != row['order_id']):
            raise ValueError('exchange identity mismatch')
        filled = Decimal(str(response['filled']))
        amount = Decimal(intent['quantity'])
        if not filled.is_finite() or not Decimal(row['filled']) <= filled <= amount:
            raise ValueError('invalid cumulative fill')
        statuses = {'open': 'OPEN', 'closed': 'FILLED', 'canceled': 'CANCELED',
                    'expired': 'EXPIRED', 'rejected': 'REJECTED'}
        state = statuses[response['status']]
        if state == 'FILLED' and filled != amount:
            raise ValueError('closed order without complete fill')
        if state == 'REJECTED' and filled != 0:
            raise ValueError('rejected order with fill')
        if state == 'OPEN' and filled > 0:
            state = 'PARTIALLY_FILLED'
        if row['state'] in TERMINAL:
            if row['state'] != state or Decimal(row['filled']) != filled:
                raise ValueError('terminal state conflict')
            return row
        with self.db:
            self.db.execute('''UPDATE intents SET state=?,filled=?,order_id=?,retry_at_ms=0,
                error_category=NULL WHERE request_id=?''',
                (state, str(filled), str(response['id']), request_id))
        return self.get(request_id)
