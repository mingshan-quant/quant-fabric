"""Read-only Binance USD-M account source. There is no order-writing method.

Official schemas: https://developers.binance.com/en/docs/catalog/core-trading-derivatives-trading-usd-s-m-futures/api/rest-api/account
https://developers.binance.com/en/docs/catalog/core-trading-wallet/api/rest-api/account
"""
import base64
from datetime import datetime,timezone
from decimal import Decimal,InvalidOperation
import hashlib
import hmac
from http.client import HTTPException
import json
import re
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request

from executor.live_credentials_v1 import load_protected

FAPI='https://fapi.binance.com'
SAPI='https://api.binance.com'
ALLOWED={
    '/fapi/v3/account':(FAPI,frozenset()),
    '/fapi/v3/positionRisk':(FAPI,frozenset()),
    '/fapi/v1/accountConfig':(FAPI,frozenset()),
    '/fapi/v1/positionSide/dual':(FAPI,frozenset()),
    '/fapi/v1/multiAssetsMargin':(FAPI,frozenset()),
    '/fapi/v1/openOrders':(FAPI,frozenset()),
    '/fapi/v1/openAlgoOrders':(FAPI,frozenset()),
    '/fapi/v1/symbolConfig':(FAPI,frozenset({'symbol'})),
    '/fapi/v1/leverageBracket':(FAPI,frozenset({'symbol'})),
    '/fapi/v1/commissionRate':(FAPI,frozenset({'symbol'})),
    '/fapi/v1/order':(FAPI,frozenset({'symbol','orderId','origClientOrderId'})),
    '/fapi/v1/userTrades':(FAPI,frozenset({'symbol','orderId','fromId','limit'})),
    '/fapi/v1/income':(FAPI,frozenset({'symbol','incomeType','startTime','endTime','page','limit'})),
    '/sapi/v1/account/apiRestrictions':(SAPI,frozenset()),
    '/sapi/v1/asset/wallet/balance':(SAPI,frozenset({'quoteAsset'})),
}
OBSERVATION_FAILURE_CODES = {
    "live_read_redirect", "live_read_decimal", "live_read_symbol", "live_read_endpoint",
    "live_read_parameters", "live_read_http_status", "live_read_network",
    "live_read_response_bound", "live_read_json", "live_read_commission_schema",
    "live_read_conditional_orders_schema", "live_venue_conditional_orders_present",
    "live_read_account_schema", "live_read_position_duplicate", "live_read_symbol_config",
    "live_read_account_amount", "live_read_permissions_schema", "live_native_negative_position",
    "live_venue_duplicate_open_order", "live_source_capacity", "live_entry_source_window",
    "live_account_scope", "live_venue_order_binding", "live_venue_fills_schema",
    "live_venue_fill_binding", "live_funding_binding", "live_flow_binding", "live_flow_settling",
}


class ReadError(ValueError):
    """Only a fixed error code is exposed; signed URLs never escape."""
    def __init__(self,message,*,venue_code=None):
        super().__init__(message);self.venue_code=venue_code
        self.endpoint = None

    def diagnostic(self):
        code = self.args[0]
        if type(code) is not str or (code not in OBSERVATION_FAILURE_CODES
                                     and not re.fullmatch(r"live_read_http_[1-5][0-9]{2}", code)):
            code = "unknown"
        endpoint = self.endpoint if type(self.endpoint) is str and self.endpoint in ALLOWED else "-"
        venue_code = self.venue_code
        if type(venue_code) is not int or not -99999 <= venue_code <= 99999:
            venue_code = "-"
        return code, endpoint, venue_code


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):
        raise ReadError('live_read_redirect')


def number(v):
    if type(v) not in (str,int) or type(v)is bool:
        raise ReadError('live_read_decimal')
    n=Decimal(v)
    if not n.is_finite():raise ReadError('live_read_decimal')
    return n


def pair(symbol):
    if type(symbol)is not str or not symbol.endswith('USDT') or not symbol[:-4].isalnum() or not symbol.isascii():
        raise ReadError('live_read_symbol')
    return symbol[:-4]+'/USDT:USDT'


def decode_live_json(raw, *, parse_float=float):
    def unique(rows):
        result={}
        for key,value in rows:
            if key in result:
                raise ReadError('live_read_duplicate_field')
            result[key]=value
        return result
    def nonfinite(_):
        raise ReadError('live_read_nonfinite')
    try:
        return json.loads(raw,object_pairs_hook=unique,parse_float=parse_float,parse_constant=nonfinite)
    except (UnicodeError,ValueError):
        raise ReadError('live_read_json') from None


class BinanceReads:
    _routes=ALLOWED

    def __init__(self,credentials_file,*,credential_identity=None,opener=None,clock=None):
        self.credentials=load_protected(credentials_file,credential_identity)
        self.clock=clock or time.time
        self.opener=opener or urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect(),
            urllib.request.HTTPSHandler(context=ssl.create_default_context()))
        self.sources=[]

    def read(self,path,params=None,*,timeout=15):
        if path not in self._routes:raise ReadError('live_read_endpoint')
        try:
            if path == '/fapi/v1/leverageBracket':
                if type(params) is not dict or set(params) != {'symbol'}:
                    raise ReadError('live_read_parameters')
                pair(params['symbol'])
            return self._read(path, params, timeout)
        except ReadError as error:
            error.endpoint = path
            raise

    def _read(self, path, params, timeout):
        origin,allowed=self._routes[path];args=dict(params or {})
        if set(args)-allowed:raise ReadError('live_read_parameters')
        args.update(timestamp=int(self.clock()*1000),recvWindow=5000)
        query=urllib.parse.urlencode(args)
        signature=hmac.new(self.credentials['secret'].encode(),query.encode(),hashlib.sha256).hexdigest()
        request=urllib.request.Request(origin+path+'?'+query+'&signature='+signature,method='GET',
                                      headers={'X-MBX-APIKEY':self.credentials['key']})
        try:
            with self.opener.open(request,timeout=timeout)as response:
                if response.status!=200:raise ReadError('live_read_http_status')
                raw=response.read(2_000_001)
        except urllib.error.HTTPError as e:
            status=e.code
            try:
                with e:
                    raw=e.read(16385)
            except (OSError,HTTPException):
                raw=None
            code=None
            if raw is not None and len(raw)<=16384:
                self.sources.append({'endpoint':path,'http_status':status,
                    'received_at':datetime.fromtimestamp(self.clock(),timezone.utc).isoformat().replace('+00:00','Z'),
                    'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest(),'body_base64':base64.b64encode(raw).decode()})
                try:
                    value=json.loads(raw);code=value.get('code')
                    if type(code)is not int:code=None
                except(ValueError,UnicodeError,AttributeError):pass
            raise ReadError('live_read_http_'+str(status),venue_code=code)from None
        except (OSError,urllib.error.URLError,HTTPException):
            raise ReadError('live_read_network')from None
        if len(raw)>2_000_000:raise ReadError('live_read_response_bound')
        value=decode_live_json(raw)
        self.sources.append({'endpoint':path,'received_at':datetime.fromtimestamp(self.clock(),timezone.utc).isoformat().replace('+00:00','Z'),
            'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest(),'body_base64':base64.b64encode(raw).decode()})
        return value

    def commission(self,symbol,*,timeout=15):
        """Current account fee original only; no TTL or filled-cost claim.

        Historical comparison fees stay bound to their original snapshots.
        The caller separately freezes any current execution projection.
        """
        name=pair(symbol);start=len(self.sources)
        value=self.read('/fapi/v1/commissionRate',{'symbol':symbol},timeout=timeout)
        if type(value)is not dict or value.get('symbol')!=symbol:
            raise ReadError('live_read_commission_schema')
        try:
            fields=('makerCommissionRate','takerCommissionRate')+(('rpiCommissionRate',)if 'rpiCommissionRate'in value else())
            if (set(value)-{'symbol','makerCommissionRate','takerCommissionRate','rpiCommissionRate'}
                    or any(type(value[k])is not str for k in fields)):
                raise ReadError('live_read_commission_schema')
            parsed={k:number(value[k])for k in fields}
            maker,taker=(parsed[k]for k in('makerCommissionRate','takerCommissionRate'))
        except(KeyError,InvalidOperation):
            raise ReadError('live_read_commission_schema')from None
        sources=list(self.sources[start:])
        return {'symbol':symbol,'pair':name,'maker_rate':str(maker),'taker_rate':str(taker),
                'observed_at':sources[-1]['received_at'],'sources':sources}

    def require_no_conditional_orders(self):
        """Read the account-wide index at a writer transition boundary."""
        orders = self.read('/fapi/v1/openAlgoOrders')
        if type(orders) is not list:
            raise ReadError('live_read_conditional_orders_schema')
        if orders:
            raise ReadError('live_venue_conditional_orders_present')
        return self.sources[-1]

    def snapshot(self, *, combined_account_modes=False):
        self.sources=[]
        positions=self.read('/fapi/v3/positionRisk')
        orders=self.read('/fapi/v1/openOrders')
        if combined_account_modes:
            mode=assets=self.read('/fapi/v1/accountConfig')
        else:
            # Existing flat-retirement proofs bind the two separate endpoint bodies.
            mode=self.read('/fapi/v1/positionSide/dual')
            assets=self.read('/fapi/v1/multiAssetsMargin')
        if (type(positions)is not list or type(orders)is not list
                or len(positions)>1000 or len(orders)>1000 or type(mode)is not dict or type(assets)is not dict):
            raise ReadError('live_read_account_schema')
        active=[p for p in positions if number(p['positionAmt'])!=0]
        quantities={};notionals={};position_modes_ok=True
        for p in active:
            name=pair(p['symbol'])
            if name in quantities:raise ReadError('live_read_position_duplicate')
            quantities[name]=str(number(p['positionAmt']));notionals[name]=str(abs(number(p['notional'])))
            configuration=self.read('/fapi/v1/symbolConfig',{'symbol':p['symbol']})
            if type(configuration)is not list or len(configuration)!=1:raise ReadError('live_read_symbol_config')
            c=configuration[0]
            position_modes_ok &= c.get('symbol')==p['symbol'] and number(str(c.get('leverage')))>=1 and c.get('marginType')=='ISOLATED' and p.get('positionSide')=='BOTH'
        # Read available balance AFTER position/order observations. Exchange-held
        # margin is already deducted here; never subtract it a second time.
        balance=self.account_balance()
        return {**balance,'pair_notionals':notionals,
            'quantities':quantities,'open_orders':orders,'positions':active,
            'modes_ok':mode.get('dualSidePosition')is False and assets.get('multiAssetsMargin')is False and position_modes_ok,
            'sources':list(self.sources)}

    def account_balance(self):
        """Account read can follow late original-order queries without new writes."""
        account=self.read('/fapi/v3/account')
        if type(account)is not dict:raise ReadError('live_read_account_schema')
        equity=number(account['totalMarginBalance']);margin=number(account['totalPositionInitialMargin'])
        available=number(account['availableBalance'])
        if equity<=0 or margin<0 or available<0:raise ReadError('live_read_account_amount')
        return {'available_balance':str(available),'equity':str(equity),'position_margin':str(margin),
            'account':account,'observed_at':self.sources[-1]['received_at'],'sources':[self.sources[-1]]}

    def permissions(self):
        p=self.read('/sapi/v1/account/apiRestrictions')
        if type(p)is not dict:raise ReadError('live_read_permissions_schema')
        return {'withdrawals_disabled':p.get('enableWithdrawals')is False,
            'ip_restricted':p.get('ipRestrict')is True,'futures_enabled':p.get('enableFutures')is True,
            'reading_enabled':p.get('enableReading')is True}


def reconcile(snapshot,venue):
    """Compare both sides of the account; foreign exposure never becomes zero."""
    expected={};known={(o['ft_pair'],str(o['order_id'])):o for o in snapshot['orders']}
    for t in snapshot['trades']:
        if not t['is_open']:continue
        relevant=[o for o in snapshot['orders']if o['ft_trade_id']==t['id']]
        side='sell'if t.get('is_short')else'buy'
        entered=sum((number(str(o.get('filled')or 0))for o in relevant if o['ft_order_side']==side),Decimal(0))
        exited=sum((number(str(o.get('filled')or 0))for o in relevant if o['ft_order_side']!=side),Decimal(0))
        remaining=entered-exited
        if remaining<0:raise ReadError('live_native_negative_position')
        if remaining:expected[t['pair']]=expected.get(t['pair'],Decimal(0))+remaining*(-1 if t.get('is_short')else 1)
    actual={k:number(v)for k,v in venue['quantities'].items()}
    matched=all(abs(expected.get(k,Decimal(0))-actual.get(k,Decimal(0)))<=max(Decimal('.00000001'),abs(actual.get(k,Decimal(0)))*Decimal('.000001'))for k in expected.keys()|actual.keys())
    unknown=0;seen=set()
    for order in venue['open_orders']:
        oid=str(order.get('orderId'));key=(pair(order['symbol']),oid);native=known.get(key)
        if key in seen:raise ReadError('live_venue_duplicate_open_order')
        seen.add(key)
        if native is None or not native.get('ft_is_open'):
            unknown+=1
        elif number(str(native.get('filled')or 0))!=number(order['executedQty']):
            matched=False
    if any(o.get('ft_is_open')and(o['ft_pair'],str(o['order_id']))not in seen for o in snapshot['orders']):matched=False
    return {'reconciled':matched and unknown==0 and venue['modes_ok'],'unknown_orders':unknown,
            'expected_quantities':{k:str(v)for k,v in expected.items()},'venue_quantities':venue['quantities']}
