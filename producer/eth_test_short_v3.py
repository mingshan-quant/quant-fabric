"""B-only local TEST sign/upload candidate. No Worker token, private-key output or bot control.

Build once after Main confirms a free native slot and frozen future UTC start.
Repeat invocation reuses the exact package. Expired windows require an explicit
new version/output, never mutation of an already signed package.
"""
import argparse, hashlib, io, json, os, ssl, sys, urllib.error, urllib.request, zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT=Path(r'D:\qf_thin')
CA=Path(r'C:\quant-fabric\workers\local-01\work\worker_releases\V1.1.23.214\cloud_hub_worker_ca.pem')
HUB='https://47.239.19.85:18080'
PRODUCER='local-01-qfthin'
PUBLIC_KEY_SHA256='fac938160e5fee950d9a943400b93cf2bc4392e935d4569887751f146247a3bf'
PUBLIC_KEY_HEX='75607c604ad5b866e0a0bb035b05f08fe2d6c81727d646c5a21319d414a5bd26'
FILES=('strategy.py','params.json','config_fragment.json','evidence.json')
CLASS='QFDiagShort1mV3'

def z(value):return value.astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
def utc(value):
    if not isinstance(value,str) or not value.endswith('Z'):raise ValueError('UTC_Z_REQUIRED')
    return datetime.fromisoformat(value[:-1]+'+00:00')

def strategy_source(start,end,pair):
    return ('''"""Frozen short TEST slots. No economic edge or LIVE qualification claimed."""
from datetime import datetime, timedelta, timezone
from freqtrade.strategy import IStrategy

class QFDiagShort1mV3(IStrategy):
    INTERFACE_VERSION = 3
    timeframe = "1m"
    can_short = False
    startup_candle_count = 60
    process_only_new_candles = True
    minimal_roi = {}
    stoploss = -0.004
    use_exit_signal = True
    exit_profit_only = False
    ignore_roi_if_entry_signal = False
    position_adjustment_enable = False
    max_open_trades = 1
    pair_bound = "__PAIR__"
    start_utc = "__START__"
    end_utc = "__END__"
    max_hold_seconds = 120

    @property
    def protections(self):
        return [{"method": "CooldownPeriod", "stop_duration_candles": 2}]

    def populate_indicators(self, dataframe, metadata):
        return dataframe

    def populate_entry_trend(self, dataframe, metadata):
        dataframe.loc[:, "enter_long"] = 0
        start = datetime.fromisoformat(self.start_utc.replace("Z", "+00:00"))
        end = datetime.fromisoformat(self.end_utc.replace("Z", "+00:00"))
        dates = dataframe["date"]
        valid = (dates >= start) & (dates < end) & (dates.dt.minute % 5 == 0) & (dataframe["volume"] > 0)
        if metadata.get("pair") == self.pair_bound:
            dataframe.loc[valid, "enter_long"] = 1
            dataframe.loc[valid, "enter_tag"] = "r40_short_test_v3"
        return dataframe

    def populate_exit_trend(self, dataframe, metadata):
        dataframe.loc[:, "exit_long"] = 0
        return dataframe

    def leverage(self, pair, current_time, current_rate, proposed_leverage, max_leverage, entry_tag, side, **kwargs):
        return 1.0

    def confirm_trade_entry(self, pair, order_type, amount, rate, time_in_force, current_time, entry_tag, side, **kwargs):
        # Signal candle opens at minute 0 and closes at minute 1. No catch-up.
        start = datetime.fromisoformat(self.start_utc.replace("Z", "+00:00"))
        end = datetime.fromisoformat(self.end_utc.replace("Z", "+00:00"))
        return (self.config.get("dry_run") is True and pair == self.pair_bound and side == "long"
                and entry_tag == "r40_short_test_v3" and start + timedelta(minutes=1) <= current_time < end
                and current_time.minute % 5 == 1 and 0 < amount * rate <= 50)

    def custom_exit(self, pair, trade, current_time, current_rate, current_profit, **kwargs):
        if current_time - trade.open_date_utc >= timedelta(seconds=self.max_hold_seconds):
            return "r40_short_max_hold"
        return None
'''.replace('__PAIR__',pair).replace('__START__',z(start)).replace('__END__',z(end))).encode('utf-8')

def payload(now,start,*,pair='ETH/USDT:USDT',version='3.0.0-r40-short',slots=24):
    if pair not in ('ETH/USDT:USDT','BNB/USDT:USDT'):raise ValueError('PAIR_BOUNDARY')
    if not 12<=slots<=24 or start.second or start.microsecond or start.minute%5 or start<now+timedelta(minutes=5):
        raise ValueError('FUTURE_FIVE_MINUTE_WINDOW_REQUIRED')
    end=start+timedelta(minutes=5*slots)
    config={'pairs':[pair],'timeframe':'1m','trading_mode':'futures','margin_mode':'isolated','leverage_max':1}
    evidence={k:'UNKNOWN' for k in ('profit','max_drawdown','walk_forward','double_cost','lookahead','recursive')}
    evidence.update(data_interval='UNKNOWN: live public market and warmup independently required',data_sha256={'UNKNOWN':'UNKNOWN'},
        freqtrade_version='2026.9',fee_basis='declared taker 0.0005 each side; actual native ledger must reconcile',
        funding_basis='UNKNOWN for this new package; native funding ledger must be verified',trade_count=0,
        decision='TEST',generated_at=z(now),diagnostic={'window_start':z(start),'window_end':z(end),
        'slot_count':slots,'slot_minutes':5,'max_hold_seconds':120,'cooldown_candles':2,'startup_candles':60,
        'rounds_target':10,'rounds_observed':0,'qualification':'TEST_ONLY','execution':'NOT_RUN'})
    encode=lambda v:(json.dumps(v,ensure_ascii=False,sort_keys=True,separators=(',',':'))+'\n').encode()
    files={'strategy.py':strategy_source(start,end,pair),'params.json':b'{}\n','config_fragment.json':encode(config),'evidence.json':encode(evidence)}
    manifest={'schema_version':1,'producer_id':PRODUCER,'package_version':version,'test':True,'strategy_class':CLASS,
        'generated_at':z(now),'expires_at':z(max(end+timedelta(hours=1),now+timedelta(days=8))),
        'files':{n:{'bytes':len(v),'sha256':hashlib.sha256(v).hexdigest()} for n,v in files.items()}}
    return manifest,files

def archive(manifest,files):
    buf=io.BytesIO()
    with zipfile.ZipFile(buf,'w',zipfile.ZIP_DEFLATED) as zf:
        for name,value in files.items():zf.writestr(name,value)
        zf.writestr('manifest.json',json.dumps(manifest,sort_keys=True,separators=(',',':')).encode())
    return buf.getvalue()

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--start-utc',required=True)
    p.add_argument('--version',default='3.0.0-r40-short')
    p.add_argument('--pair',choices=('ETH/USDT:USDT','BNB/USDT:USDT'),default='ETH/USDT:USDT')
    p.add_argument('--upload',action='store_true')
    a=p.parse_args()
    if os.name!='nt':raise ValueError('WINDOWS_LOCAL_SIGNER_ONLY')
    sys.path.insert(0,str(ROOT/'producer'))
    import contract_v1 as C
    import re
    if not re.fullmatch('[A-Za-z0-9][A-Za-z0-9_.-]{0,95}',a.version):raise ValueError('VERSION_REQUIRED')
    target=ROOT/'packages'/('local-01-qfthin-'+a.version+'.zip')
    now=datetime.now(timezone.utc)
    if target.exists():
        raw=target.read_bytes()
        with zipfile.ZipFile(io.BytesIO(raw)) as zf:
            manifest=json.loads(zf.read('manifest.json'));ev=json.loads(zf.read('evidence.json'))
        if manifest['package_version']!=a.version or ev['diagnostic']['window_start']!=a.start_utc:
            raise ValueError('EXISTING_PACKAGE_DIFFERENT_NO_OVERWRITE')
        if utc(ev['diagnostic']['window_end'])<=now:raise ValueError('WINDOW_EXPIRED_NEW_EXPLICIT_VERSION_REQUIRED')
    else:
        manifest,files=payload(now,utc(a.start_utc),pair=a.pair,version=a.version)
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        key=serialization.load_pem_private_key((ROOT/'handoff/keys/producer_ed25519.pem').read_bytes(),password=None)
        if not isinstance(key,Ed25519PrivateKey):raise ValueError('REGISTERED_ED25519_REQUIRED')
        pub=key.public_key().public_bytes(serialization.Encoding.Raw,serialization.PublicFormat.Raw)
        if hashlib.sha256(pub).hexdigest()!=PUBLIC_KEY_SHA256:raise ValueError('REGISTERED_KEY_MISMATCH')
        manifest['signature']=key.sign(C.canonical_bytes(manifest)).hex()
        raw=archive(manifest,files)
        fd=os.open(target,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
        with os.fdopen(fd,'wb') as f:f.write(raw);f.flush();os.fsync(f.fileno())
    unsigned={k:v for k,v in manifest.items() if k!='signature'}
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    Ed25519PublicKey.from_public_bytes(bytes.fromhex(PUBLIC_KEY_HEX)).verify(bytes.fromhex(manifest['signature']),C.canonical_bytes(unsigned))
    with zipfile.ZipFile(io.BytesIO(raw)) as zf:
        if set(zf.namelist())!=set(FILES)|{'manifest.json'} or len(zf.namelist())!=5:raise ValueError('FIXED_FILE_SET_REQUIRED')
        for name in FILES:
            data=zf.read(name);binding=manifest['files'][name]
            if len(data)!=binding['bytes'] or hashlib.sha256(data).hexdigest()!=binding['sha256']:raise ValueError('FILE_HASH_MISMATCH')
        current_cfg=json.loads(zf.read('config_fragment.json'))
        if current_cfg['pairs']!=[a.pair] or manifest['test'] is not True or manifest['producer_id']!=PRODUCER:
            raise ValueError('EXISTING_PACKAGE_IDENTITY_MISMATCH')
    out={'package_path':str(target),'package_bytes':len(raw),'archive_sha256':hashlib.sha256(raw).hexdigest(),
         'manifest_sha256':hashlib.sha256(C.canonical_bytes(unsigned)).hexdigest(),'test':True,'native_execution':'NOT_RUN'}
    if a.upload:
        req=urllib.request.Request(HUB+'/api/research/package',data=raw,method='POST',headers={'Content-Type':'application/zip'})
        try:
            with urllib.request.urlopen(req,timeout=60,context=ssl.create_default_context(cafile=str(CA))) as response:
                body=response.read(50001);out['http_status']=response.status
        except urllib.error.HTTPError as exc:
            out['http_status']=exc.code;body=exc.read(50001)
        if len(body)>50000:raise ValueError('RECEIPT_BOUNDARY')
        parsed=json.loads(body)
        out['receipt']={k:parsed[k] for k in ('receipt_id','status','reason','package_sha256','manifest_sha256') if k in parsed}
    print(json.dumps(out,ensure_ascii=False,sort_keys=True))

if __name__=='__main__':
    try:main()
    except Exception as exc:
        print(json.dumps({'status':'BLOCKED','reason':str(exc) if isinstance(exc,ValueError) else type(exc).__name__}))
        raise SystemExit(1)
