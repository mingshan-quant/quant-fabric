"""Typed finite day evidence: actual complete stock or native06 lower anchor.

No baseline/old head/charge is synthesized. Capturing the natural boundary is
read-only and uses the existing bounded parent Native and original USN/root
methods. The retained evidence is memory-only: restart/loss means UNKNOWN.
It proves a measurement bound, never P, writer ownership, grant or refund.
"""
from copy import deepcopy
from datetime import datetime,timezone,timedelta
import sys,time
from types import FunctionType
from qf_d_storage import consumer as c
import qf_d_day_charge as day

SEAL=object()
BASELINE_FIELD='_d_finite_positive_operational_native06_lower_anchor_v2'
STOCK_FIELD='_d_finite_positive_operational_current_day_stock_v2'
PROFILE='qf_d_finite_positive_operational_bootstrap_v6'
SCHEMA='original_finite_native_day_usage_upper_v1'


def need(ok,code):c.require(ok,'D_positive_day:'+code)


def profile():
    p=sys.modules.get(PROFILE)
    need(p is not None and p.__name__==PROFILE,'actual_positive_day_profile_required')
    raw=p.stage.b.read(p.__file__,128*1024)
    compiled=compile(raw,p.__file__,'exec',dont_inherit=True)
    for name,methods in [('StockCapture',('__init__','check')),('ParentNative',('__init__','call'))]:
        klass=getattr(p,name);original=p.methods.code_member(compiled,name)
        for method in methods:
            fn=vars(klass)[method]
            need(type(fn) is FunctionType and fn.__globals__ is vars(p)
                 and fn.__code__==p.methods.code_member(original,method),
                 'actual_original_stock_native_bodies_required')
    return p


def edge(now):
    return c.instant(c.v2.business_window(now.isoformat())['start']).astimezone(timezone.utc)


class Baseline:
    """A qualified original native observation at the real06 boundary."""
    def __init__(self,token,worker,binding,value):
        need(token is SEAL,'source_constructed_baseline_only')
        self.seal=SEAL;self.worker=worker;self.binding=deepcopy(binding)
        self.identity=(worker.node_id,worker._runtime_instance_id,worker._runtime_source_hash)
        self.value=deepcopy(value);self.sha256=c.digest(value)
    def lower_for(self,worker,binding,sample,now):
        need(self.seal is SEAL and self.worker is worker and self.binding==binding
             and self.identity==(worker.node_id,worker._runtime_instance_id,worker._runtime_source_hash)
             and c.digest(self.value)==self.sha256,'retained_native06_identity_changed')
        v=self.value
        need(v['scope_sha256']==binding['scope_sha256']==sample['scope_sha256']
             and v['volume_id']==sample['volume']['volume_id']
             and v['boundary_utc']==edge(now).isoformat()
             and c.instant(v['boundary_utc'])<=c.instant(sample['observed_at'])<=now,
             'baseline_scope_volume_or_business_day_changed')
        need(type(v['lower_bytes']) is int and v['lower_bytes']>=0,
             'actual_native_baseline_lower_unknown')
        return v['lower_bytes']


def capture(stock,window,C_window):
    """Use actual stock now; optionally cross the next edge within original75s.

    There is no waiting for a future day or receipt. Outside the existing2s
    alignment opportunity, consume a retained qualified same-day anchor or use
    the original nonnegative-baseline stock sufficient route. No D effects.
    """
    p=profile();owner=window.owner;worker=window.worker
    need(type(stock) is p.StockCapture and stock.seal is p.SEAL
         and stock.owner is owner and stock.binding==window.binding
         and type(window) is p.claimed.Window and type(C_window) is p.parent_C.Window
         and C_window.worker is worker,'actual_stock_and_windows_required')
    sample=stock.check();binding=stock.binding;scope=binding['scope']
    need(len(scope['persistent_roots'])==11 and sample['scope_sha256']==binding['scope_sha256']
         and sample['status']=='COMPLETE' and sample['root_count']==11
         and sample['volume']['volume_id']==C_window.D_volume,
         'complete_same_all11_scope_volume_required')
    window.observation();C_window.observation()
    started=datetime.now(timezone.utc);tick=time.monotonic()
    next_edge=edge(started)+timedelta(days=1)
    previous=getattr(worker,BASELINE_FIELD,None)
    if previous is not None:need(type(previous) is Baseline,'unknown_baseline_marker_retained')
    baseline=previous
    if 0<(next_edge-started).total_seconds()<=2:
        import qf_d_project_readonly_diagnostic_v7 as readonly
        need(p.pin(readonly)==p.STOCK_READONLY_SHA,'original_USN_reader_source_changed')
        native=stock.native;nodes=stock.pages['nodes'];queue=[]
        need(native.verify_roots(scope,nodes) is True,'native_root_anchor_UNKNOWN')
        target=native.head()
        readonly.journal_to(native,stock.pages['watermark'],target,nodes,queue,scope,
                            deadline=stock.deadline)
        need(not queue,'boundary_existing_stock_changed_UNKNOWN')
        while datetime.now(timezone.utc)<=next_edge:
            need(0<=time.monotonic()-tick<=2.1 and time.monotonic()<stock.deadline,
                 'natural_boundary_alignment_deadline')
            time.sleep(.01)
        need(native.verify_roots(scope,nodes) is True,'boundary_native_root_anchor_UNKNOWN')
        final=native.head()
        readonly.journal_to(native,target,final,nodes,queue,scope,deadline=stock.deadline)
        need(not queue,'boundary_project_changed_UNKNOWN')
        lower=sample.get('allocated_lower_bound_bytes')
        need(type(lower) is int and 0<=lower<=sample['allocated_upper_bound_bytes'],
             'actual_alias_unique_baseline_lower_required')
        # Original journal_to rejects/requeues any governed object/ancestor
        # effect since the full pages. Thus the measured unique lower also
        # holds at the edge inside this actual covered unchanged interval.
        value=dict(schema=SCHEMA,scope_sha256=binding['scope_sha256'],
            volume_id=C_window.D_volume,boundary_utc=next_edge.isoformat(),
            lower_bytes=lower,sample_sha256=c.digest(sample),
            journal_before=deepcopy(stock.pages['watermark']),journal_after=deepcopy(final),
            derivation='ACTUAL_COMPLETE_PAGES_AND_UNCHANGED_NATIVE_USN_ACROSS_REAL06',
            historical_charge='UNKNOWN_RETAINED',refund=False,measured_baseline_bytes=None)
        baseline=Baseline(SEAL,worker,binding,value)
        need(p.pin(readonly)==p.STOCK_READONLY_SHA,'terminal_USN_reader_source_changed')
    # Complete original guards exit and all source/native I/O precede clock.
    with worker._research_d_state_lock:
        with owner.guard(window.task) as boundary:
            window.observation();C_window.observation()
    profile();now=datetime.now(timezone.utc)
    need(started<=now and 0<=time.monotonic()-tick<75
         and time.monotonic()<stock.deadline
         and now<c.instant(boundary['lease_expires_at']), 'terminal_capture_clock_or_lease')
    if baseline is not previous:setattr(worker,BASELINE_FIELD,baseline)
    evidence=Usage(SEAL,stock,window,C_window,baseline)
    setattr(worker,STOCK_FIELD,evidence)
    return evidence


class Usage:
    def __init__(self,token,stock,window,C_window,baseline):
        need(token is SEAL,'source_constructed_usage_only')
        self.seal=SEAL;self.stock=stock;self.window=window;self.C_window=C_window
        self.worker=window.worker;self.baseline=baseline;self.sample_sha256=c.digest(stock.sample)
        self.business_day=day.day(datetime.now(timezone.utc))
    def check(self,sample):
        p=profile();need(self.seal is SEAL and type(self.stock) is p.StockCapture
            and self.stock.owner is self.window.owner and self.window.worker is self.worker
            and c.digest(sample)==self.sample_sha256==c.digest(self.stock.check()),
            'original_current_stock_changed')
        self.window.observation();self.C_window.observation()
        with self.worker._research_d_state_lock:
            with self.window.owner.guard(self.window.task) as boundary:pass
        profile();now=datetime.now(timezone.utc)
        need(now<c.instant(boundary['lease_expires_at']) and day.day(now)==self.business_day,
             'terminal_usage_lease_or_business_day')
        lower=0;kind='NONNEGATIVE_UNKNOWN_BASELINE_CURRENT_STOCK_SUFFICIENT_BOUND'
        if self.baseline is not None:
            need(type(self.baseline) is Baseline,'source_constructed_baseline_only')
            # A prior-day anchor is retained but earns no current-day credit.
            if self.baseline.value['boundary_utc']==edge(now).isoformat():
                lower=self.baseline.lower_for(self.worker,self.stock.binding,sample,now)
                kind='ACTUAL_NATIVE06_LOWER_ANCHOR_NET_UPPER'
        upper=sample['allocated_upper_bound_bytes']
        need(type(upper) is int and upper>=0,'current_allocation_upper_UNKNOWN')
        return dict(schema=SCHEMA,business_day=self.business_day,
            current_stock_upper_bytes=upper,qualified_B06_lower_bytes=lower if kind.startswith('ACTUAL') else None,
            daily_net_growth_upper_bytes=max(0,upper-lower),derivation=kind,
            source_sample_sha256=self.sample_sha256,
            baseline_sha256=None if self.baseline is None else self.baseline.sha256,
            historical_charge='UNKNOWN_RETAINED',old_charge_released=False,measured_baseline_bytes=None)
