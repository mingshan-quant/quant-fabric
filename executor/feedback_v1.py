"""Durable native feedback in the existing intake DB; no order authority or GC.

Only the original observer may publish a reconciled snapshot. HTTP reads never
invent events. Existing consumer schema and original native records stay intact.
"""
from datetime import datetime, timezone
from contextlib import closing
from decimal import Decimal, InvalidOperation
import json, logging, os, re, sqlite3
import stat
from pathlib import Path
from producer.contract_v1 import ContractError, canonical, sha256, strict_json, utc, verify

ACK_DOMAIN = 'qf.research.feedback.ack.v1'
ACK_ACTOR = 'research-01'
MAX_PAGE = 128
MAX_EVENTS = 65536
MAX_SOURCE = 2_000_000
MAX_SOURCE_DOCUMENT = 4_100_000
RESULT_SNAPSHOT = "observed_result_v1.json"
MAX_RESULT_ROWS = 256
MAX_RESULT_DOCUMENT = MAX_SOURCE + 1024
MIN_UNACKED_DAYS = 7
HEX = re.compile(r'[0-9a-f]{64}\Z')
LOG = logging.getLogger(__name__)
_WARNED = set()
ENTRY_FIELDS = ('entry_request_originals','entry_request_evidence_status',
                'entry_request_evidence_reason','entry_request_missing','nr_peer_inputs')


def need(ok, reason):
    if not ok: raise ContractError(reason)


def stamp(now): return now.astimezone(timezone.utc).isoformat().replace('+00:00', 'Z')


def native_bytes(value):
    # Native SQLite rows legitimately contain NULL and finite floats. The
    # restricted signing JSON subset must not reinterpret these original fields.
    return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False).encode()


def native_document(raw,limit=MAX_SOURCE_DOCUMENT):
    need(type(raw)is bytes and 0<len(raw)<=limit,'feedback_source_document_bound')
    def pairs(items):
        result={}
        for key,value in items:
            need(key not in result,'feedback_source_duplicate_key');result[key]=value
        return result
    value=json.loads(raw,object_pairs_hook=pairs,parse_constant=lambda _:need(False,'feedback_source_nonfinite'))
    native_bytes(value)  # Reject overflow-to-infinity too.
    return value


def result_tables_bytes(tables):
    need(type(tables) is dict and set(tables) == {"trades", "orders"}
         and all(type(rows) is list and len(rows) <= MAX_RESULT_ROWS
                 and all(type(row) is dict and len(native_bytes(row)) <= 65536 for row in rows)
                 for rows in tables.values()),
         "native_result_table_bound")
    raw = native_bytes(tables)
    need(len(raw) <= MAX_SOURCE, "native_result_bytes_bound")
    return raw


def result_identity(record):
    return {key: record[key] for key in ("run_id", "package_sha256", "mode")}


def retain_result_snapshot(base, record, snapshot, control):
    """Publish the original PASS tables privately for the confined status reader."""
    try:
        from executor.account_native_client import atomic_bytes, read_fixed_bytes
        identity = result_identity(record)
        need(control.get("reconciliation") == "PASS"
             and all(control.get(key) == identity[key] for key in ("run_id", "package_sha256")),
             "native_result_gate_binding")
        tables = {key: snapshot[key] for key in ("trades", "orders")}
        digest = sha256(result_tables_bytes(tables))
        need(digest == snapshot["snapshot_sha256"] == control["snapshot_sha256"],
             "native_result_snapshot_binding")
        path = base / "control" / RESULT_SNAPSHOT
        raw = native_bytes({"schema_version": 1, **identity, "tables": tables})
        try:
            if (not stat.S_IMODE(path.lstat().st_mode) & 0o077
                    and read_fixed_bytes(path, os.geteuid(), MAX_RESULT_DOCUMENT) == raw):
                return True
        except FileNotFoundError:
            pass
        atomic_bytes(path, raw, maximum=MAX_RESULT_DOCUMENT)
        return True
    except Exception:
        # This optional projection cannot prevent risk, feedback or turnover work.
        return False


def _peer_inputs(connection, originals, budget):
    if connection.execute("SELECT 1 FROM sqlite_schema WHERE type='table' AND name='account_native_peer_inputs'").fetchone() is None:
        return []
    peers = []
    for item in originals:
        if budget <= 0:
            break
        row = connection.execute('SELECT body_sha256,observation FROM account_native_peer_inputs '
                                 'WHERE client_id=? AND length(CAST(observation AS BLOB))<=16384',
                                 (item['client_id'],)).fetchone()
        if row and row[0] == item['body_sha256'] and type(row[1]) is str:
            peer = dict(body_sha256=row[0], observation=row[1])
            budget -= len(native_bytes(peer))+1
            if budget >= 0:
                peers.append(peer)
    return peers


def retain_entry_request_originals(state, record, snapshot):
    """Optional late read of original requests, never a new trading snapshot.

    Only bindings already present in the passed observer events are eligible.
    The request/binding read is one read-only transaction; it does not claim a
    simultaneous transaction with Freqtrade's separate database.
    """
    if 'entry_request_originals' in snapshot or 'events' not in snapshot:return dict(snapshot)
    evidence=dict(entry_request_originals=[],entry_request_evidence_status='UNKNOWN',
                  entry_request_evidence_reason='NO_BOUND_ENTRY_REQUESTS',entry_request_missing=[])
    peers=[]
    try:
        orders={(o['ft_pair'],str(o['order_id'])) for o in snapshot['orders']}
        required={(e['pair'],str(e['order_id'])):e['signal_at'] for e in snapshot.get('events',[])
                  if e.get('kind')=='ENTRY' and (e['pair'],str(e['order_id'])) in orders}
        need(len(required)<=5000,'entry_request_bound')
        evidence['entry_request_missing']=[dict(pair=p,order_id=o) for p,o in sorted(required)]
        if required:
            path=Path(state)/'entry_attempts.sqlite3'
            need(path.is_file() and not path.is_symlink() and path.resolve()==path,'entry_request_physical_source')
            budget=max(0,MAX_SOURCE-len(native_bytes(snapshot)));used=2;found=set()
            missing_reason='ENTRY_REQUEST_ORIGINAL_MISSING'
            with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True,timeout=.25)) as c:
                c.execute('PRAGMA query_only=ON');c.execute('PRAGMA trusted_schema=OFF')
                c.set_progress_handler(lambda:1,2_000_000);c.execute('BEGIN')
                for (pair,oid),signal_at in sorted(required.items()):
                    binding=c.execute('SELECT signal_at,kind FROM order_bindings WHERE pair=? AND order_id=? LIMIT 2',
                                      (pair,oid)).fetchall()
                    need(len(binding)==1 and binding[0][1]=='ENTRY' and binding[0][0]==signal_at,
                         'entry_request_observed_binding_changed')
                    # Venue order IDs are scoped to the market. Do not filter by the
                    # requested writer: doing so hides contradictory original receipts.
                    rows=c.execute("SELECT client_id,body,phase FROM account_native_requests "
                                   "WHERE order_id=? AND json_extract(body,'$.pair')=? LIMIT 2",
                                   (oid,pair)).fetchall()
                    if len(rows)>1:
                        missing_reason='entry_request_ambiguous'
                        continue
                    for client,body,phase in rows:
                        if phase!='ORDER_RETURNED':
                            missing_reason='entry_request_return_unconfirmed'
                            continue
                        need(type(body)is str,'entry_request_original_text')
                        original=native_document(body.encode(),limit=MAX_SOURCE)
                        expected=dict(pair=pair,run_id=record['run_id'],package_sha256=record['package_sha256'],
                                      intent_id=client,client_order_id=client,strategy_id=record['strategy_class'])
                        source=record.get('account_gate_scope',{}).get('source_commit')
                        if source is not None:expected['execution_version']=source
                        if not (type(original)is dict and all(original.get(k)==v for k,v in expected.items())
                                and utc(original['signal_at'])==utc(signal_at)):
                            missing_reason='entry_request_original_binding'
                            continue
                        item=dict(pair=pair,order_id=oid,client_id=client,body=body,body_sha256=sha256(body.encode()))
                        used+=len(native_bytes(item))+1;need(used<=budget,'entry_request_source_budget')
                        evidence['entry_request_originals'].append(item);found.add((pair,oid))
                try:
                    peers = _peer_inputs(c, evidence['entry_request_originals'], budget-used)
                except (sqlite3.Error, ValueError):
                    pass  # Optional evidence cannot displace an original request.
            evidence.update(entry_request_evidence_status='AVAILABLE' if found==set(required) else 'PARTIAL' if found else 'UNKNOWN',
                            entry_request_evidence_reason=None if found==set(required) else missing_reason,
                            entry_request_missing=[dict(pair=p,order_id=o) for p,o in sorted(set(required)-found)])
    except Exception as exc:
        evidence.update(entry_request_originals=[],entry_request_evidence_status='UNKNOWN',
                        entry_request_evidence_reason=type(exc).__name__)
    result=dict(snapshot,**evidence)
    if len(native_bytes(result))>MAX_SOURCE and evidence['entry_request_originals']:
        result.update(entry_request_originals=[],entry_request_evidence_status='UNKNOWN',
                      entry_request_evidence_reason='ENTRY_REQUEST_SOURCE_BUDGET')
    elif peers:
        annotated = dict(result, nr_peer_inputs=peers)
        if len(native_bytes(annotated)) <= MAX_SOURCE:
            return annotated
    return result


def source_snapshot(record, snapshot, control):
    """Use the same optional-field shedding before publish and pending save."""
    try:raw=native_bytes(dict(record=record,snapshot=snapshot,control=control))
    except (TypeError,ValueError,UnicodeError):raw=b''
    if (not raw or len(raw)>MAX_SOURCE_DOCUMENT) and 'nr_peer_inputs' in snapshot:
        snapshot = dict(snapshot)
        snapshot.pop('nr_peer_inputs')
        try:raw=native_bytes(dict(record=record,snapshot=snapshot,control=control))
        except (TypeError,ValueError,UnicodeError):raw=b''
    if not raw or len(raw)>MAX_SOURCE_DOCUMENT:
        return {k:v for k,v in snapshot.items() if k not in ENTRY_FIELDS}
    return snapshot


def rounds(record, snapshot, control):
    """The passed original collector snapshot, never a query-time execution."""
    from executor.execution_environment import environment, order_id_valid
    execution = environment(record)
    tables = {name: snapshot[name] for name in ('trades', 'orders')}
    raw = native_bytes(tables)
    need(0 < len(raw) <= MAX_SOURCE and snapshot.get('source') == 'native_freqtrade_sqlite_readonly'
         and snapshot.get('snapshot_sha256') == sha256(raw)
         and control.get('snapshot_sha256') == sha256(raw)
         and control.get('reconciliation') == 'PASS'
         and control.get('run_id') == record['run_id']
         and control.get('package_sha256') == record['package_sha256']
         and record.get('account_gate_scope',{}).get('environment') == execution
         and record.get('account_gate_scope',{}).get('live_enabled') is (execution == 'LIVE'),
         'feedback_original_snapshot_binding')
    result = []
    def num(v):
        n = Decimal(str(v or 0)); need(n.is_finite() and n >= 0, 'feedback_quantity'); return n
    for trade in tables['trades']:
        tid = trade['id']
        need(type(tid) is int and 0 < tid <= 2**53-1 and trade['strategy'] == record['strategy_class']
             and trade['pair'] in record['pairs'] and trade['is_open'] in (0, 1), 'feedback_trade_binding')
        if trade['is_open']: continue
        orders = [o for o in tables['orders'] if o['ft_trade_id'] == tid]
        need(all(o['ft_pair'] == trade['pair'] and order_id_valid(str(o['order_id']),record['mode'])
                 for o in orders), 'feedback_order_binding')
        side = 'sell' if trade.get('is_short') else 'buy'
        entries = [o for o in orders if o['ft_order_side'] == side and num(o.get('filled')) > 0]
        exits = [o for o in orders if o['ft_order_side'] != side and num(o.get('filled')) > 0]
        if not entries or not exits: continue
        entered, exited = sum((num(o['filled']) for o in entries), Decimal(0)), sum((num(o['filled']) for o in exits), Decimal(0))
        need(abs(entered-exited) <= max(Decimal('0.00000001'), entered*Decimal('0.000001'))
             and all(o['status'] in ('closed','canceled','expired') and not o.get('ft_is_open') for o in orders),
             'feedback_closed_round_unresolved')
        at = datetime.fromisoformat(str(trade['close_date']).replace('Z','+00:00'))
        at = at.replace(tzinfo=timezone.utc) if at.tzinfo is None else at.astimezone(timezone.utc)
        closed = stamp(at)
        if record['mode']=='LIVE':
            venue=control.get('live_venue',{}).get('rounds',{}).get(str(tid))
            if not venue or venue.get('complete')is not True:continue
            exit_times=[int(f['time'])for order in exits for f in venue['orders'][str(order['order_id'])]['fills']]
            if not exit_times:continue
            closed=stamp(datetime.fromtimestamp(max(exit_times)/1000,timezone.utc))
        need(utc(closed) <= utc(control['observed_at']), 'feedback_future_close')
        entries.sort(key=lambda o:(str(o['order_date']),str(o['order_id'])))
        exits.sort(key=lambda o:(str(o['order_date']),str(o['order_id'])))
        eid = 'round-'+sha256(canonical({'run_id':record['run_id'],'event_type':'ROUND_CLOSED','sequence':tid}))
        result.append({'event_id':eid,'event_type':'ROUND_CLOSED','result_type':'ROUND_CLOSED',
            'sequence':tid,'trade_id':tid,'run_id':record['run_id'],'package_sha256':record['package_sha256'],
            'strategy_class':record['strategy_class'],'pair':trade['pair'],'mode':record['mode'],
            'entry_order_id':str(entries[0]['order_id']),'exit_order_id':str(exits[-1]['order_id']),
            'entry_order_ids':[str(o['order_id']) for o in entries],'exit_order_ids':[str(o['order_id']) for o in exits],
            'closed_at':closed,'observed_at':control['observed_at'],'reconcile':'PASS',
            'snapshot_sha256':sha256(raw),'qualification':'NOT_EVALUATED'})
    return raw, result


def stable(event):
    return {k:v for k,v in event.items() if k not in ('observed_at','snapshot_sha256')}


def entry_request_evidence(record, snapshot, event):
    """Project only this round's retained originals; optional failures stay local."""
    if 'entry_request_originals' not in snapshot:return None
    result={'schema_version':1,'kind':'NATIVE_ENTRY_REQUEST_ORIGINALS_V1',
            'status':'UNKNOWN','reason':'ENTRY_REQUEST_ORIGINAL_MISSING','requests':[]}
    try:
        rows=snapshot['entry_request_originals']
        need(type(rows)is list,'feedback_entry_originals_list')
        wanted=set(event['entry_order_ids']);found={};seen=set()
        for item in rows:
            if (type(item)is not dict or item.get('pair')!=event['pair'] or type(item.get('order_id'))is not str
                    or item.get('order_id')not in wanted):continue
            oid=item['order_id']
            if oid in seen:
                found.pop(oid,None);continue
            seen.add(oid)
            try:
                need(set(item)=={'pair','order_id','client_id','body','body_sha256'}
                     and type(item['client_id'])is str and 0<len(item['client_id'])<=96
                     and type(item['body'])is str,'feedback_entry_original_shape')
                raw=item['body'].encode();body=native_document(raw,limit=16384)
                need(sha256(raw)==item['body_sha256'] and type(body)is dict
                     and all(body.get(k)==v for k,v in {
                         'pair':event['pair'],'run_id':event['run_id'],
                         'package_sha256':event['package_sha256'],
                         'strategy_id':record['strategy_class'],
                         'intent_id':item['client_id'],'client_order_id':item['client_id']}.items()),
                     'feedback_entry_original_binding')
                utc(body['signal_at'])
                canonical(item)  # Optional text must also fit the signed wire subset.
                found[oid]=dict(item)
            except Exception:
                # A corrupt optional original cannot suppress fees or other originals.
                continue
        result['requests']=[found[k]for k in event['entry_order_ids']if k in found]
        result['status']='AVAILABLE'if wanted and set(found)==wanted else'PARTIAL'if found else'UNKNOWN'
        if result['status']=='AVAILABLE':result['reason']='COMPLETE'
    except Exception:
        result.update(status='UNKNOWN',reason='ENTRY_REQUEST_ORIGINAL_INVALID',requests=[])
    return result


FLAT_ACCEPT = b'application/json; profile="qf-flat-entry-account-v1"'
FLAT_RECEIPT = 'qf.flat-entry-account.v1'
# Native sources are JSON objects. Only this typed receipt prefix enters the
# small index. The native source bytes and old GET responses stay identical.
_FLAT_PREFIX = canonical([FLAT_RECEIPT])[:-1] + b',"'
_FLAT_WHERE = f"substr(body,1,{len(_FLAT_PREFIX)})=X'{_FLAT_PREFIX.hex()}'"
_FLAT_LOOKUP = f'substr(body,{len(_FLAT_PREFIX)+1},64)'
_FLAT_INDEX = 'research_feedback_flat_entry_source_v1'


def _flat_binding(owner, source_sha, event, request_sha):
    return sha256(canonical([FLAT_RECEIPT,owner,source_sha,event['run_id'],event['event_id'],request_sha]))



def _flat_entry_accounts(directory, record, snapshot, control, events):
    """The original observer checks a bounded batch before the intake write lock."""
    from executor.account_native_client import read_fixed_bytes
    from executor.position_policy import decimal, validate_policy

    checks = {}
    remaining = 4_000_000
    for event in events:
        try:
            evidence = entry_request_evidence(record, snapshot, event)
            if not evidence or evidence['status'] != 'AVAILABLE' or len(evidence['requests']) != 1:
                continue
            request, = evidence['requests']
            body = native_document(request['body'].encode(), limit=16384)
            plan = body['position_plan']
            policy = validate_policy(record['account_gate_scope']['account_policy'])
            if (plan['policy'] != policy or plan['algorithm'] != policy['algorithm']
                    or policy['algorithm'] != 'FORECAST_HORIZON_EXPOSURE_V1' or policy['horizon_minutes'] != 60
                    or decimal(plan['unreflected_reservations']) != 0):
                continue
            source = plan['source_sha256']
            if type(source) is not str or HEX.fullmatch(source) is None:
                continue
            path = directory/(source + '.json')
            size = path.lstat().st_size
            if not 0 < size <= remaining:
                continue
            remaining -= size
            raw = read_fixed_bytes(path, os.geteuid(), limit=size)
            if sha256(raw) != source:
                continue
            original = native_document(raw)
            if set(original) != {'venue','permissions','permission_sources','reconciliation','no_order_queries','no_order_proofs'}:
                continue
            venue = original['venue']
            if (original['reconciliation']['reconciled'] is not True or venue['positions'] != []
                    or venue['open_orders'] != [] or venue['observed_at'] != plan['observed_at']
                    or not decimal(plan['equity']) == decimal(venue['equity']) == decimal(venue['account']['totalMarginBalance']) > 0
                    or not decimal(plan['available_before']) == decimal(venue['available_balance']) == decimal(venue['account']['availableBalance']) > 0):
                continue
            slot, observed = utc(body['signal_at']), utc(venue['observed_at'])
            orders = control['live_venue']['rounds'][str(event['trade_id'])]['orders']
            filled = datetime.fromtimestamp(min(int(f['time']) for f in orders[request['order_id']]['fills'])/1000, timezone.utc)
            if not (-20 <= (observed-slot).total_seconds() < policy['signal_ttl_seconds']
                    and observed <= filled and 0 <= (filled-slot).total_seconds() <= 60):
                continue
            checks[event['event_id']] = dict(request_sha256=request['body_sha256'], source_sha256=source,
                source_bytes=len(raw), observed_at=venue['observed_at'], signal_at=body['signal_at'],
                reconciled=original['reconciliation']['reconciled'],
                open_positions=len(venue['positions']), open_orders=len(venue['open_orders']))
        except (OSError, ValueError, KeyError, TypeError, AttributeError, ArithmeticError, RuntimeError, RecursionError):
            continue
    return checks


def _attach_flat_account(c, payload, result):
    """A future or malformed stored object must not add private fields to the wire."""
    evidence = result.get('entry_request_evidence', {})
    if evidence.get('status') != 'AVAILABLE' or len(evidence['requests']) != 1:
        return
    request, = evidence['requests']
    binding = _flat_binding(payload['owner_producer_id'],payload['source_ref']['sha256'],payload['event'],request['body_sha256'])
    try:
        found = c.execute(f'SELECT digest,body FROM research_feedback_sources_v1 INDEXED BY {_FLAT_INDEX} '
                          f'WHERE {_FLAT_WHERE} AND {_FLAT_LOOKUP}=? AND length(body)<=1024',
                          (binding.encode(),)).fetchone()
    except sqlite3.DatabaseError:  # Unavailable optional index cannot suppress a stored native event.
        return
    if found is None or sha256(found[1]) != found[0]:
        return
    try:
        receipt = native_document(found[1],limit=1024)
    except (ValueError, TypeError, UnicodeError, RecursionError):
        return
    if type(receipt) is not list or len(receipt) != 3 or receipt[:2] != [FLAT_RECEIPT, binding]:
        return
    check = receipt[2]
    if type(check) is not dict:
        return
    body = native_document(request['body'].encode(),limit=16384)
    plan = body.get('position_plan')
    if type(plan) is not dict:
        return
    size = check.get('source_bytes')
    # Reconstruct the finite public assertion from the bound request and compare
    # the exact stored bytes, including JSON types. No arbitrary object is forwarded.
    expected = dict(request_sha256=request['body_sha256'],source_sha256=plan.get('source_sha256'),
        observed_at=plan.get('observed_at'),signal_at=body['signal_at'],source_bytes=size,
        reconciled=True,open_positions=0,open_orders=0)
    try:
        utc(expected['observed_at'])
    except ContractError:
        return
    if (type(size) is int and 0<size<=4_000_000 and type(expected['source_sha256']) is str
            and HEX.fullmatch(expected['source_sha256']) and native_bytes(check)==native_bytes(expected)):
        evidence['flat_entry_account_v1'] = expected
        if len(canonical(result)) > 12000:
            del evidence['flat_entry_account_v1']


def round_execution(payload, raw):
    """Read-only projection of the retained native original; no PnL estimate.

    The stored event and its ACK identity are unchanged. Missing native amounts
    stay UNKNOWN; funding is already included in the native net PnL.
    """
    ref=payload['source_ref'];event=payload['event']
    need(len(raw)==ref['bytes'] and sha256(raw)==ref['sha256'],'feedback_execution_source_hash')
    doc=native_document(raw);record,snapshot,control=(doc[k]for k in('record','snapshot','control'))
    need(sha256(canonical(record))==payload['original_record_sha256']
         and sha256(native_bytes(control))==payload['control_sha256'],'feedback_execution_original_binding')
    _,events=rounds(record,snapshot,control)
    need(any(stable(e)==stable(event)for e in events),'feedback_execution_event_binding')
    trade=next(t for t in snapshot['trades']if t['id']==event['trade_id'])
    def decimal(v):
        need(type(v)in(int,float,str)and type(v)is not bool,'feedback_execution_number')
        try:n=Decimal(str(v))
        except InvalidOperation:raise ContractError('feedback_execution_number')from None
        need(n.is_finite()and len(n.as_tuple().digits)<=64
             and(not n or -24<=n.adjusted()<=24),'feedback_execution_number')
        return n
    def value(name, *, nonnegative=False):
        v=trade.get(name)
        if v is None:return 'UNKNOWN'
        n=decimal(v);need(not nonnegative or n>=0,'feedback_execution_number')
        return format(n,'f')
    live = record['mode']=='LIVE'
    engine = record.get('freqtrade_version_required','UNKNOWN')
    if (live and control.get('live_maintenance_sha256') is not None
            and utc(event['closed_at']) >= utc(control['live_maintenance_reserved_at'])):
        # The prepared binding still names the entry engine. An exit in a
        # later runtime cannot be counted as an unchanged-engine comparison.
        engine = 'UNKNOWN'
    result={'schema_version':1,'kind':'NATIVE_LIVE_ROUND_EXECUTION_V1' if live else 'NATIVE_DRYRUN_ROUND_EXECUTION_V1',
        'run_id':event['run_id'],'trade_id':event['trade_id'],'event_id':event['event_id'],
        'package_sha256':event['package_sha256'],'source_sha256':ref['sha256'],
        'engine':engine,
        'timeframe_minutes':trade.get('timeframe')or'UNKNOWN',
        'direction':'SHORT'if trade.get('is_short')else'LONG','currency':'USDT',
        'closed_at':event['closed_at'],'stake_amount':value('stake_amount',nonnegative=True)}
    # The mixed bot retains the strategy class for both paths. Only its frozen
    # daily binding plus the controller's reserved native tag identifies a probe.
    tag=trade.get('enter_tag')
    if (HEX.fullmatch(record.get('daily_config_sha256',''))
            and type(tag)is str and re.fullmatch(r'qf-dp-[0-9a-f]{24}',tag)):
        result['diagnostic_entry_id']=tag
    if live:
        proof=control['live_venue']['rounds'][str(event['trade_id'])]
        need(proof.get('complete')is True,'feedback_live_venue_cost_not_ready')
        all_fills=[];fills=[];fees={}
        for leg,label in (('entry','open'),('exit','close')):
            components={}
            for oid in event[leg+'_order_ids']:
                actual=proof['orders'][oid]['fills'];all_fills.extend(actual)
                total=sum((decimal(f['qty'])for f in actual),Decimal(0))
                quote=sum((decimal(f['qty'])*decimal(f['price'])for f in actual),Decimal(0))
                need(total>0,'feedback_live_fill_quantity')
                fills.append({'leg':leg.upper(),'order_id':oid,'price':format(quote/total,'f'),'quantity':format(total,'f')})
                for f in actual:
                    currency=f['commissionAsset'];fee=decimal(f['commission'])
                    need(fee>=0 and type(currency)is str and currency.isalnum(),'feedback_live_fee')
                    components[currency]=components.get(currency,Decimal(0))+fee
            fees[label]={'amount':format(next(iter(components.values())),'f'),'currency':next(iter(components))}if len(components)==1 else{'amount':'UNKNOWN','currency':'UNKNOWN'}
        entry_times=[int(f['time'])for oid in event['entry_order_ids']for f in proof['orders'][oid]['fills']]
        opened_at=stamp(datetime.fromtimestamp(min(entry_times)/1000,timezone.utc))
        interval=utc(event['closed_at'])-utc(opened_at)
        need(interval.total_seconds()>=0,'feedback_live_holding_time')
        funding=decimal(proof['funding']['amount'])
        known_quote=all(f['commissionAsset']=='USDT'for f in all_fills)
        net=sum((decimal(f['realizedPnl'])-decimal(f['commission'])for f in all_fills),Decimal(0))+funding if known_quote else None
        result.update(opened_at=opened_at,holding_seconds=format(Decimal(interval.days*86400+interval.seconds)+Decimal(interval.microseconds)/1000000,'f'),
            fills=fills,fees=fees,net_profit='UNKNOWN'if net is None else format(net,'f'),funding_fees=format(funding,'f'),
            net_profit_basis='EXCHANGE_FILLS_MINUS_USDT_FEES_PLUS_FUNDING',fee_basis='EXCHANGE_ORDER_TRADES_AND_INCOME_RECEIPTS')
    else:
        opened=trade.get('open_date')
        opened_at=holding='UNKNOWN'
        if opened is not None:
            at=datetime.fromisoformat(str(opened).replace('Z','+00:00'))
            at=at.replace(tzinfo=timezone.utc)if at.tzinfo is None else at.astimezone(timezone.utc)
            opened_at=stamp(at);duration=utc(event['closed_at'])-at
            need(duration.total_seconds()>=0,'feedback_execution_holding_time')
            holding=format(Decimal(duration.days*86400+duration.seconds)+Decimal(duration.microseconds)/1000000,'f')
        fees={leg:{'amount':value('fee_'+leg+'_cost',nonnegative=True),
                   'currency':trade.get('fee_'+leg+'_currency')or'UNKNOWN'}for leg in('open','close')}
        for fee in fees.values():
            need(fee['currency']in('USDT','UNKNOWN'),'feedback_execution_fee_currency')
            if fee['currency']=='UNKNOWN':fee['amount']='UNKNOWN'
        orders={str(order['order_id']):order for order in snapshot['orders']
                if order['ft_trade_id']==trade['id'] and order['ft_pair']==trade['pair']}
        fills=[]
        for leg in ('entry','exit'):
            for oid in event[leg+'_order_ids']:
                original=orders[oid]
                average=original.get('average');quantity=original.get('filled')
                for v in(average,quantity):
                    need(v is None or decimal(v)>0,'feedback_execution_fill')
                fills.append({'leg':leg.upper(),'order_id':oid,
                    'price':'UNKNOWN'if average is None else format(Decimal(str(average)),'f'),
                    'quantity':'UNKNOWN'if quantity is None else format(Decimal(str(quantity)),'f')})
        result.update(opened_at=opened_at,holding_seconds=holding,fills=fills,fees=fees,
            net_profit=value('close_profit_abs'),funding_fees=value('funding_fees'),
            net_profit_basis='NATIVE_CLOSE_PROFIT_ABS_INCLUDES_FEES_AND_FUNDING',
            fee_basis='NATIVE_DRYRUN_RECORDED_COST_NOT_EXCHANGE_CASH_FEE')
    evidence=entry_request_evidence(record,snapshot,event)
    if evidence is not None:
        result['entry_request_evidence']=evidence
        if len(canonical(result))>12000:
            result['entry_request_evidence']=dict(schema_version=1,kind='NATIVE_ENTRY_REQUEST_ORIGINALS_V1',
                status='UNKNOWN',reason='PROJECTION_BYTE_BUDGET',requests=[])
            if len(canonical(result))>12000:result.pop('entry_request_evidence')
        elif evidence['status']=='AVAILABLE' and type(snapshot.get('nr_peer_inputs')) is list:
            wanted = {item['body_sha256'] for item in evidence['requests']}
            peers = [item for item in snapshot['nr_peer_inputs'] if type(item) is dict
                     and set(item)=={'body_sha256','observation'} and type(item['body_sha256']) is str
                     and item['body_sha256'] in wanted and type(item['observation']) is str]
            if peers:
                evidence['nr_peer_inputs'] = peers
                try:
                    fits = len(canonical(result)) <= 12000
                except (ValueError, TypeError, UnicodeError):
                    fits = False
                if not fits:
                    evidence.pop('nr_peer_inputs')
    need(len(canonical(result))<=12000,'feedback_execution_projection_bound')
    return result


class Feedback:
    """One finite intake ledger. No deletion path, including for ACKed events."""
    flat_account_accept = FLAT_ACCEPT

    def __init__(self, store, owners, *, clock=None, capacity=None, execution_after_cursor=None):
        self.store, self.owners = store, owners
        self.clock = clock or (lambda:datetime.now(timezone.utc))
        self.capacity = capacity
        need(execution_after_cursor is None or type(execution_after_cursor)is int
             and 0<=execution_after_cursor<2**63,'feedback_execution_activation_cursor')
        self.execution_after_cursor=execution_after_cursor
        need(type(owners) is dict and 0 < len(owners) <= 16, 'feedback_root_policy')
        for actor, source in owners.items():
            need(type(actor)is str and re.fullmatch(r'[A-Za-z0-9_.-]{1,128}',actor) is not None and type(source) is list
                 and actor in source and 0 < len(source) <= 4
                 and all(type(x) is str and re.fullmatch(r'[A-Za-z0-9_.-]{1,128}',x) for x in source)
                 and len(set(source)) == len(source), 'feedback_root_policy')
        expected = {
            'research_feedback_sources_v1': ['digest', 'body', 'created_at'],
            'research_feedback_events_v1': ['seq', 'owner', 'source', 'run_id', 'event_id', 'payload', 'first_seen_at'],
            'research_feedback_ack_v1': ['actor', 'cursor', 'updated_at', 'scope_sha256'],
            'research_feedback_ack_transports_v1': ['actor', 'nonce', 'digest', 'envelope', 'receipt', 'at'],
        }

        def storage_ready(connection):
            for table, fields in expected.items():
                columns = [row[1] for row in connection.execute('PRAGMA table_info(' + table + ')')]
                if not columns:
                    return False
                need(columns == fields, 'feedback_storage_schema')
            index = connection.execute(
                "SELECT 1 FROM sqlite_schema WHERE type='index' AND name='research_feedback_owner_seq_v1'"
            ).fetchone()
            if index is None:
                return False
            for actor in owners:
                previous = connection.execute(
                    'SELECT scope_sha256 FROM research_feedback_ack_v1 WHERE actor=?', (actor,)
                ).fetchone()
                need(previous is None or previous[0] == self.scope_hash(actor),
                     'feedback_scope_change_requires_explicit_migration')
            return True

        # Opening an installed ledger must coexist with an unrelated intake writer.
        with self.connect() as c:
            c.execute('BEGIN')
            if storage_ready(c):
                return

        with self.connect() as c:
            c.execute('BEGIN IMMEDIATE')
            for sql in (
                'CREATE TABLE IF NOT EXISTS research_feedback_sources_v1(digest TEXT PRIMARY KEY,body BLOB NOT NULL,created_at TEXT NOT NULL)',
                'CREATE TABLE IF NOT EXISTS research_feedback_events_v1(seq INTEGER PRIMARY KEY AUTOINCREMENT,owner TEXT NOT NULL,source TEXT NOT NULL,run_id TEXT NOT NULL,event_id TEXT NOT NULL,payload BLOB NOT NULL,first_seen_at TEXT NOT NULL,UNIQUE(owner,source,run_id,event_id))',
                'CREATE TABLE IF NOT EXISTS research_feedback_ack_v1(actor TEXT PRIMARY KEY,cursor INTEGER NOT NULL,updated_at TEXT NOT NULL,scope_sha256 TEXT NOT NULL)',
                'CREATE TABLE IF NOT EXISTS research_feedback_ack_transports_v1(actor TEXT NOT NULL,nonce TEXT NOT NULL,digest TEXT NOT NULL,envelope BLOB NOT NULL,receipt BLOB NOT NULL,at TEXT NOT NULL,PRIMARY KEY(actor,nonce))',
                'CREATE INDEX IF NOT EXISTS research_feedback_owner_seq_v1 ON research_feedback_events_v1(owner,seq)'):
                c.execute(sql)
            need(storage_ready(c), 'feedback_storage_schema')

    def connect(self):
        # A busy intake may delay feedback, never the original risk observer.
        return self.store.connect(nonblocking=True)

    def key(self, actor):
        with self.connect()as c:
            row=c.execute('SELECT pubkey FROM producers WHERE producer=?',(actor,)).fetchone()
        need(row is not None,'producer_not_registered')
        return row[0]

    def scope(self, actor):
        need(type(actor)is str and actor in self.owners, 'feedback_actor_not_authorized'); return self.owners[actor]

    def scope_hash(self,actor):return sha256(canonical(sorted(self.scope(actor))))

    def _usage(self, c, added=0, *, ack=False):
        size = c.execute('SELECT COALESCE(SUM(length(body)),0) FROM research_feedback_sources_v1').fetchone()[0]
        size += c.execute('SELECT COALESCE(SUM(length(payload)),0) FROM research_feedback_events_v1').fetchone()[0]
        ack_size = c.execute('SELECT COALESCE(SUM(length(envelope)+length(receipt)),0) FROM research_feedback_ack_transports_v1').fetchone()[0]
        count = c.execute('SELECT COUNT(*) FROM research_feedback_events_v1').fetchone()[0]
        if (size+(0 if ack else added)>=12_000_000*0.8
                or ack_size+(added if ack else 0)>=4_000_000*0.8 or count>=MAX_EVENTS*0.8):
            LOG.warning('research_feedback_capacity_pressure event_bytes=%d ack_bytes=%d events=%d',
                        size+(0 if ack else added),ack_size+(added if ack else 0),count)
        # Reserved ACK space means a full event outbox cannot prevent a client
        # from durably confirming already received events. No events are GCed.
        need(size+(0 if ack else added) <= 12_000_000
             and ack_size+(added if ack else 0) <= 4_000_000
             and count <= MAX_EVENTS, 'feedback_capacity_reached')
        # Counts all SQLite/index/WAL/backup allocated bytes under the adopted
        # intake policy, instead of pretending the new tables consume no disk.
        cap = self.capacity if self.capacity is not None else self.store.research_result_capacity
        from executor.research_result_v1 import Capacity, physical_usage
        if isinstance(cap, Capacity):
            from executor.rejected_retention_v1 import retention_usage
            retained=retention_usage(c)['total_retained_bytes']+added
            if retained*100>=cap.full_retained_bytes*80:
                LOG.warning('research_feedback_shared_retained_pressure bytes=%d',retained)
            need(retained<=cap.full_retained_bytes,'feedback_shared_capacity_reached')
            need(physical_usage(c,cap.backup_paths)+cap.write_reserve_bytes+2*added <= cap.physical_bytes,
                 'feedback_physical_capacity_reached')

    def publish(self, record, snapshot, control, *, live_sources=None):
        raw, events = rounds(record,snapshot,control)
        if not events:
            with self.connect() as c:self._retention_warning(c)
            return {'persisted':0,'duplicates':0}
        # Retain the complete original observer fields, not only a hash pointing
        # at a later mutable native DB or gate. One document per new event batch.
        document = {'snapshot':source_snapshot(record,snapshot,control),'control':control,'record':record}
        raw = native_bytes(document)
        need(len(raw)<=MAX_SOURCE_DOCUMENT,'feedback_source_document_bound')
        owner = record['producer_id']; self.key(owner)
        now = stamp(self.clock()); digest = sha256(raw); added = duplicates = 0

        def existing_round(connection, event):
            identity = (owner, record['run_id'], event['event_id'])
            previous = connection.execute(
                "SELECT seq,payload FROM research_feedback_events_v1 "
                "WHERE owner=? AND source='native_round_v1' AND run_id=? AND event_id=?",
                identity,
            ).fetchone()
            if previous is None:
                return None, None, False
            prior = json.loads(previous[1])
            need(stable(prior['event']) == stable(event), 'feedback_event_identity_conflict')
            missing_detail = (
                owner == ACK_ACTOR and self.execution_after_cursor is not None
                and previous[0] <= self.execution_after_cursor
                and connection.execute(
                    "SELECT 1 FROM research_feedback_events_v1 "
                    "WHERE owner=? AND source='native_round_details_v1' AND run_id=? AND event_id=?",
                    identity,
                ).fetchone() is None
            )
            return previous, prior, missing_detail

        # A fully stored replay leaves the intake writer available. If any row
        # needs publication, recheck the entire batch under the original lock.
        want_flat = (live_sources is not None and owner == ACK_ACTOR and record['mode'] == 'LIVE'
                     and self.execution_after_cursor is not None and len(record['pairs']) == 2)
        flat_events = []
        needs_publication = False
        with self.connect() as c:
            c.execute('BEGIN')
            previous_digests=set()
            for event in events:
                old, prior, missing_detail = existing_round(c, event)
                if old is None or missing_detail:
                    needs_publication = True
                    if want_flat and old is None:
                        flat_events.append(event)
                else:
                    previous_digests.add(prior['source_ref']['sha256'])
            if not needs_publication:
                self._retention_warning(c)
                replayed=next(iter(previous_digests)) if len(previous_digests)==1 else digest
                return {'persisted': 0, 'duplicates': len(events), 'source_sha256': replayed}

        # External original files are read before holding the intake write lock.
        # Only events still new in the write transaction receive these receipts.
        try:
            checks = _flat_entry_accounts(live_sources, record, document['snapshot'], control, flat_events) if flat_events else {}
        except Exception as error:
            LOG.debug('flat_entry_account_preflight_unavailable type=%s', type(error).__name__)
            checks = {}
        optional_aborted_transaction = False
        custody_written = False
        with self.connect() as c:
            c.execute('BEGIN IMMEDIATE')
            source_new = c.execute('SELECT 1 FROM research_feedback_sources_v1 WHERE digest=?',(digest,)).fetchone() is None
            pending=[];new_native=False
            for event in events:
                old, prior, missing_detail = existing_round(c, event)
                if old is not None:
                    duplicates += 1
                    # Only append detail from the original pre-cutover source.
                    if missing_detail:
                        source = 'native_round_details_v1'
                        original = c.execute(
                            'SELECT body FROM research_feedback_sources_v1 WHERE digest=?',
                            (prior['source_ref']['sha256'],),
                        ).fetchone()
                        need(original is not None, 'feedback_execution_source_missing')
                        detail = dict(prior, source=source, round_execution=round_execution(prior, original[0]),
                                      execution_details_of={'sequence': old[0], 'payload_sha256': sha256(old[1])})
                        body = canonical(detail)
                        need(len(body) <= 28000, 'feedback_event_byte_limit')
                        pending.append((source, event, body))
                else:
                    body=canonical({'owner_producer_id':owner,'source':'native_round_v1','event':event,
                        'source_ref':{'kind':'research_feedback_sources_v1','sha256':digest,'bytes':len(raw)},
                        'original_record_sha256':sha256(canonical(record)), 'control_sha256':sha256(native_bytes(control))})
                    need(len(body)<=16000,'feedback_event_byte_limit');pending.append(('native_round_v1',event,body));new_native=True
            if pending:
                try:
                    self._usage(c,(len(raw) if source_new and new_native else 0)+sum(len(b) for _,_,b in pending))
                except ContractError as error:
                    if str(error) not in {'feedback_capacity_reached','feedback_shared_capacity_reached',
                                          'feedback_physical_capacity_reached'}:
                        raise
                    optional_source=source_new and new_native and 'nr_peer_inputs' in document['snapshot']
                    if optional_source:
                        document['snapshot']={k:v for k,v in document['snapshot'].items() if k!='nr_peer_inputs'}
                        raw=native_bytes(document)
                        digest=sha256(raw)
                        source_new=c.execute('SELECT 1 FROM research_feedback_sources_v1 WHERE digest=?',(digest,)).fetchone() is None
                    smaller=[]
                    removed=bool(optional_source)
                    for source,event,body in pending:
                        if source=='native_round_v1' and optional_source:
                            item=json.loads(body)
                            item['source_ref'].update(sha256=digest,bytes=len(raw))
                            body=canonical(item)
                        elif source=='native_round_details_v1':
                            item=json.loads(body)
                            if item['round_execution'].get('entry_request_evidence',{}).pop('nr_peer_inputs',None) is not None:
                                removed=True
                                body=canonical(item)
                        smaller.append((source,event,body))
                    if not removed:
                        raise
                    self._usage(c,(len(raw) if source_new and new_native else 0)+sum(len(b) for _,_,b in smaller))
                    pending=smaller
                n=c.execute('SELECT COUNT(*) FROM research_feedback_events_v1').fetchone()[0]
                need(n+len(pending)<=MAX_EVENTS,'feedback_capacity_reached')
                if new_native:c.execute('INSERT OR IGNORE INTO research_feedback_sources_v1 VALUES(?,?,?)',(digest,raw,now))
                for source,event,body in pending:
                    c.execute('INSERT INTO research_feedback_events_v1(owner,source,run_id,event_id,payload,first_seen_at) VALUES(?,?,?,?,?,?)',
                        (owner,source,record['run_id'],event['event_id'],body,now));added+=1
                if new_native and checks:
                    native_events = [event for source,event,_ in pending if source == 'native_round_v1']
                    custody_written = self._retain_flat_receipts(c, record, native_events, checks, digest, now)
                    optional_aborted_transaction = not c.in_transaction
            if not optional_aborted_transaction:
                self._retention_warning(c)
                if custody_written:
                    try:
                        c.commit()
                    except (sqlite3.Error, OSError) as error:
                        LOG.debug('flat_entry_account_commit_unavailable type=%s', type(error).__name__)
                        if c.in_transaction:
                            c.rollback()
                        optional_aborted_transaction = True
        if optional_aborted_transaction:
            # SQLite can roll back the entire transaction (e.g. SQLITE_FULL).
            # Re-enter the original idempotent publication once, without custody.
            return self.publish(record, snapshot, control)
        return {'persisted':added,'duplicates':duplicates,'source_sha256':digest}

    def _retain_flat_receipts(self, connection, record, events, checks, digest, now):
        """Commit available receipt bytes with the original, without consuming its budget."""
        receipts = []
        try:
            for event in events:
                check = checks.get(event['event_id'])
                if check is not None:
                    binding = _flat_binding(record['producer_id'], digest, event, check['request_sha256'])
                    receipts.append(canonical([FLAT_RECEIPT, binding, check]))
            if not receipts:
                return False
            connection.execute('SAVEPOINT feedback_optional_flat')
        except (sqlite3.Error, ValueError, TypeError, KeyError, RecursionError) as error:
            LOG.debug('flat_entry_account_receipt_unavailable type=%s', type(error).__name__)
            return False
        try:
            self._usage(connection, sum(map(len, receipts)))
            connection.execute(f'CREATE UNIQUE INDEX IF NOT EXISTS {_FLAT_INDEX} ON research_feedback_sources_v1 '
                               f'({_FLAT_LOOKUP}) WHERE {_FLAT_WHERE}')
            connection.executemany('INSERT OR IGNORE INTO research_feedback_sources_v1(digest,body,created_at) VALUES(?,?,?)',
                                   [(sha256(body), body, now) for body in receipts])
            connection.execute('RELEASE feedback_optional_flat')
        except (sqlite3.Error, ContractError, OSError) as error:
            LOG.debug('flat_entry_account_receipt_unavailable type=%s', type(error).__name__)
            if connection.in_transaction:
                try:
                    connection.execute('ROLLBACK TO feedback_optional_flat')
                    connection.execute('RELEASE feedback_optional_flat')
                except sqlite3.Error:
                    connection.rollback()
            return False
        return True

    def _retention_warning(self,c):
        for actor in (ACK_ACTOR,) if ACK_ACTOR in self.owners else ():
            ack=c.execute('SELECT cursor FROM research_feedback_ack_v1 WHERE actor=?',(actor,)).fetchone()
            rows=self._rows(c,actor,ack[0] if ack else 0,1)
            if not rows:continue
            at=c.execute('SELECT first_seen_at FROM research_feedback_events_v1 WHERE seq=?',(rows[0][0],)).fetchone()[0]
            age=(self.clock()-utc(at)).total_seconds();key=(actor,stamp(self.clock())[:13])
            if age>=6*86400 and key not in _WARNED:
                LOG.warning('research_feedback_unacked_retention_warning actor=%s age_seconds=%d',actor,age)
                _WARNED.clear() if len(_WARNED)>=128 else None
                _WARNED.add(key)

    def _rows(self,c,actor,after,limit):
        owners=self.scope(actor);marks=','.join('?' for _ in owners)
        return c.execute('SELECT seq,payload FROM research_feedback_events_v1 WHERE owner IN ('+marks+') AND seq>? ORDER BY seq LIMIT ?',
                         (*owners,after,limit)).fetchall()

    def page(self, actor, after, limit, *, flat_account=False):
        need(type(after) is int and 0<=after<2**63 and type(limit) is int and 1<=limit<=MAX_PAGE,'feedback_cursor')
        self.scope(actor)
        with self.connect() as c:
            c.execute('BEGIN'); rows=self._rows(c,actor,after,limit+1)
            events=[];checks=[]
            flat_ready = False
            if flat_account and actor == ACK_ACTOR:
                try:
                    flat_ready = c.execute(
                        "SELECT 1 FROM sqlite_schema WHERE type='index' AND name=?",(_FLAT_INDEX,)).fetchone() is not None
                except sqlite3.DatabaseError:
                    pass
            for seq,raw in rows[:limit]:
                item={'sequence':seq,'payload':json.loads(raw)}
                if self.execution_after_cursor is not None and seq>self.execution_after_cursor:
                    ref=item['payload']['source_ref']
                    source=c.execute('SELECT body FROM research_feedback_sources_v1 WHERE digest=? AND length(body)<=?',
                                     (ref['sha256'],MAX_SOURCE_DOCUMENT)).fetchone()
                    need(source is not None,'feedback_execution_source_missing')
                    payload=item['payload']
                    payload['round_execution']=round_execution(payload,source[0])
                    if (flat_ready and payload['owner_producer_id']==actor
                            and payload['source']=='native_round_v1' and payload['event']['mode']=='LIVE'):
                        _attach_flat_account(c,payload,payload['round_execution'])
                evidence=item['payload'].get('round_execution',{}).get('entry_request_evidence',{})
                check=evidence.pop('flat_entry_account_v1',None)
                if len(canonical(events+[item]))>40000:break
                events.append(item)
                if check is not None:checks.append((evidence,check))
            for evidence,check in checks:
                evidence['flat_entry_account_v1']=check
                if len(canonical(events))>40000:del evidence['flat_entry_account_v1']
            need(not rows or events,'feedback_page_byte_limit')
            ack=c.execute('SELECT cursor FROM research_feedback_ack_v1 WHERE actor=?',(actor,)).fetchone()
            pending=self._rows(c,actor,ack[0] if ack else 0,1)
            if pending:
                first=c.execute('SELECT first_seen_at FROM research_feedback_events_v1 WHERE seq=?',(pending[0][0],)).fetchone()[0]
                age=(self.clock()-utc(first)).total_seconds()
                if age >= 6*86400:LOG.warning('research_feedback_unacked_retention_warning actor=%s age_seconds=%d',actor,age)
        return {'schema_version':1,'producer_id':actor,'after_cursor':after,
            'next_cursor':events[-1]['sequence'] if events else after,'events':events,
            'has_more':len(rows)>len(events),'ack_cursor':ack[0] if ack else 0,
            'ack_allowed':actor==ACK_ACTOR,
            'unacknowledged_retention_days_at_least':MIN_UNACKED_DAYS,'deletion_enabled':False}

    def ack(self, raw):
        value=strict_json(raw,limit=16000)
        fields={'schema_version','domain','producer_id','before_cursor','through_cursor','events',
                'disposition_sha256','sent_at','nonce','signature'}
        need(type(value)is dict and set(value)==fields and canonical(value)==raw
             and type(value['schema_version'])is int and value['schema_version']==1 and value['domain']==ACK_DOMAIN,'feedback_ack_schema')
        actor=value['producer_id'];self.scope(actor)
        need(actor==ACK_ACTOR,'feedback_ack_legacy_actor_readonly')
        verify(value,self.key(actor))
        need(type(value['nonce'])is str and re.fullmatch('[0-9a-f]{32}',value['nonce'])is not None
             and type(value['disposition_sha256'])is str and HEX.fullmatch(value['disposition_sha256'])is not None,'feedback_ack_identity')
        before,through=value['before_cursor'],value['through_cursor'];events=value['events']
        need(type(before)is int and type(through)is int and 0<=before<through<2**63
             and type(events)is list and 1<=len(events)<=MAX_PAGE,'feedback_ack_cursor')
        digest=sha256(canonical({k:v for k,v in value.items() if k!='signature'}));now=stamp(self.clock())
        with self.connect() as c:
            c.execute('BEGIN IMMEDIATE')
            old=c.execute('SELECT digest,receipt FROM research_feedback_ack_transports_v1 WHERE actor=? AND nonce=?',(actor,value['nonce'])).fetchone()
            if old:
                need(old[0]==digest,'feedback_ack_nonce_replay');return json.loads(old[1])
            need(0 <= (self.clock()-utc(value['sent_at'])).total_seconds() <= 300,'feedback_ack_time_window')
            rows=self._rows(c,actor,before,len(events)+1)
            expected=[{'sequence':seq,'event_id':json.loads(body)['event']['event_id']} for seq,body in rows[:len(events)]]
            need(events==expected and through==rows[len(events)-1][0],'feedback_ack_not_exact_prefix')
            scope_sha = self.scope_hash(actor)
            row = c.execute('SELECT cursor,scope_sha256 FROM research_feedback_ack_v1 WHERE actor=?', (actor,)).fetchone()
            need(row is None or row[1] == scope_sha, 'feedback_scope_change_requires_explicit_migration')
            current = row[0] if row else 0
            need(before<=current,'feedback_ack_out_of_order')
            cursor=max(current,through)
            receipt={'schema_version':1,'domain':ACK_DOMAIN,'producer_id':actor,'receipt_id':'feedback-ack-'+digest,
                     'ack_cursor':cursor,'through_cursor':through,'received_at':now,'live':False,
                     'scope_sha256':scope_sha}
            body=canonical(receipt);self._usage(c,len(body)+len(raw),ack=True)
            need(c.execute('SELECT COUNT(*) FROM research_feedback_ack_transports_v1').fetchone()[0]<8192,'feedback_ack_capacity_reached')
            c.execute('INSERT INTO research_feedback_ack_v1 VALUES(?,?,?,?) ON CONFLICT(actor) DO UPDATE SET cursor=excluded.cursor,updated_at=excluded.updated_at',(actor,cursor,now,scope_sha))
            c.execute('INSERT INTO research_feedback_ack_transports_v1 VALUES(?,?,?,?,?,?)',(actor,value['nonce'],digest,raw,body,now))
        return receipt

    def receipt(self,actor,owner,digest):
        need(owner in self.scope(actor) and type(digest)is str and HEX.fullmatch(digest) is not None,'feedback_receipt_scope')
        with self.connect() as c:
            row=c.execute('SELECT receipt,result,first_received_at FROM research_results_v1 WHERE producer=? AND digest=?',(owner,digest)).fetchone()
        if row is None:return None
        result=json.loads(row[1]);need(sha256(canonical(result))==digest,'research_result_receipt_integrity')
        from executor.research_result_v1 import _receipt
        reply=_receipt(row[0],{'result_sha256':digest,'result':result},row[2],duplicate=True)
        need(reply['receipt_id']=='research-result-'+sha256(canonical([owner,digest])),'research_result_receipt_integrity')
        if owner!=actor:reply['origin_producer_id']=owner
        return reply

    def package_receipt(self,actor,owner,digest):
        """Exact immutable package identity, independent of status-list limits.

        A missing row alone authorizes the client's existing outbox retry. This
        read grants no adoption, order, retention or identity-write authority.
        Historical manifests remain verifiable after their admission expires.
        """
        from producer.contract_v1 import identity_hash
        need(owner in self.scope(actor) and type(digest)is str and HEX.fullmatch(digest) is not None,
             'feedback_package_receipt_scope')
        with self.connect()as c:
            c.execute('PRAGMA query_only=ON')
            row=c.execute('SELECT receipt,status,reason,checks,manifest FROM packages WHERE producer=? AND digest=?',
                          (owner,digest)).fetchone()
            if row is None:return None
            key=c.execute('SELECT pubkey FROM producers WHERE producer=?',(owner,)).fetchone()
        manifest=strict_json(row[4]);checks=strict_json(row[3].encode())
        need(key is not None and manifest.get('producer_id')==owner
             and identity_hash(manifest)==digest and row[0]=='package-'+digest
             and row[1]in('RECEIVED','VERIFIED','DRYRUN','LIVE','REJECTED')
             and type(row[2])is str and len(row[2])<=4096 and type(checks)is dict,
             'research_package_receipt_integrity')
        verify(manifest,key[0])
        reply={'receipt_id':row[0],'manifest_sha256':digest,'status':row[1],
               'reason':row[2],'checks':checks,'duplicate':True}
        if owner!=actor:reply['origin_producer_id']=owner
        return reply
