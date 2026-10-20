"""Finite synthetic exchange fixture. Never constructs Exchange or a CCXT API.

Funding and liquidation calculations delegate to the installed pinned upstream
Exchange methods; market metadata alone is synthetic, as in official tests.
"""
PAIR='BTC/USDT:USDT'


class SyntheticOfflineExchange:
    name='SyntheticOfflineFixture'
    id='synthetic'
    precisionMode=2
    precision_mode_price=2
    liquidation_buffer=0.05
    def __init__(self,config,native_exchange_class,trading_mode,margin_mode):
        self._config=config;self._native=native_exchange_class
        self.trading_mode=trading_mode;self.margin_mode=margin_mode
        self.funding_calls=[]
        self.markets={PAIR:{'id':'SYNTHETIC','symbol':PAIR,'base':'BTC','quote':'USDT','settle':'USDT',
            'active':True,'spot':False,'swap':True,'future':False,'linear':True,'inverse':False,
            'contract':True,'contractSize':1.0,'type':'swap','taker':0.001,'maker':0.001,
            'precision':{'amount':6,'price':4},'limits':{'amount':{'min':0.000001,'max':1000000},
            'cost':{'min':1.0,'max':1000000},'leverage':{'min':1.0,'max':1.0}}}}
    def _pair(self,pair):
        if pair!=PAIR:raise ValueError('offline_exchange:unknown_pair')
    def get_markets(self,*args,**kwargs):return self.markets
    def market_is_tradable(self,market):return market is self.markets[PAIR]
    def get_pair_base_currency(self,pair):self._pair(pair);return 'BTC'
    def get_pair_quote_currency(self,pair):self._pair(pair);return 'USDT'
    def get_proxy_coin(self):return 'USDT'
    def get_contract_size(self,pair):self._pair(pair);return 1.0
    def get_precision_amount(self,pair):self._pair(pair);return 6
    def get_precision_price(self,pair):self._pair(pair);return 4
    def get_min_pair_stake_amount(self,pair,price,stoploss,leverage=1.0):self._pair(pair);return 1.0
    def get_max_pair_stake_amount(self,pair,price,leverage=1.0):self._pair(pair);return 1000000.0
    def get_max_leverage(self,pair,stake_amount):self._pair(pair);return 1.0
    def get_maintenance_ratio_and_amt(self,pair,notional_value):self._pair(pair);return (0.01,0.0)
    def get_fee(self,**kwargs):self._pair(kwargs['symbol']);return 0.001
    def validate_required_startup_candles(self,count,timeframe):
        if count!=4 or timeframe!='1h':raise ValueError('offline_exchange:startup_or_timeframe')
    def get_option(self,name,default=None):
        options={'funding_fee_timeframe':'8h','mark_ohlcv_timeframe':'1h','mark_ohlcv_price':'mark',
                 'uses_leverage_tiers':False}
        if name not in options:raise ValueError('offline_exchange:unknown_option:'+name)
        return options[name]
    def exchange_has(self,name):
        raise ValueError('offline_exchange:exchange_capability_not_permitted:'+name)
    def combine_funding_and_mark(self,*args,**kwargs):
        return self._native.combine_funding_and_mark(*args,**kwargs)
    def _add_funding_columns(self,frame):return self._native._add_funding_columns(frame)
    def calculate_funding_fees(self,frame,amount,is_short,open_date,close_date):
        if len(self.funding_calls)>=4096:raise ValueError('offline_exchange:funding_call_limit')
        result=self._native.calculate_funding_fees(self,frame,amount,is_short,open_date,close_date)
        self.funding_calls.append({'amount':amount,'is_short':is_short,'open_date':open_date.isoformat(),
                                  'close_date':close_date.isoformat(),'native_signed_funding':result})
        return result
    def get_liquidation_price(self,**kwargs):return self._native.get_liquidation_price(self,**kwargs)
    def dry_run_liquidation_price(self,**kwargs):return self._native.dry_run_liquidation_price(self,**kwargs)

