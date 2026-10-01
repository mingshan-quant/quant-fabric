#!/usr/bin/env python3
"""Read-only byte/inode/peak admission policy; no service or retention writes."""
import argparse
import json
import math
import os
from pathlib import Path
import time

GIB=1024**3
ROOT=Path('/opt/quant-fabric')

def sample(root=ROOT):
    s=os.statvfs(root)
    if s.f_blocks<=0 or s.f_frsize<=0: raise ValueError('invalid filesystem sample')
    return {'at':time.time(),'total_bytes':s.f_blocks*s.f_frsize,
            'used_bytes':(s.f_blocks-s.f_bfree)*s.f_frsize,'available_bytes':s.f_bavail*s.f_frsize,
            'reserved_bytes':(s.f_bfree-s.f_bavail)*s.f_frsize,
            'inodes':s.f_files,'free_inodes':s.f_favail}

def evaluate(current, history=(), requested_bytes=0, pending_bytes=0,
             largest_state_bytes=0, transient_peak_bytes=2*GIB,
             recovery_floor_bytes=4*GIB, planned_inodes=0):
    numbers=[requested_bytes,pending_bytes,largest_state_bytes,transient_peak_bytes,recovery_floor_bytes,planned_inodes]
    if any(not isinstance(n,(int,float)) or not math.isfinite(n) or n<0 for n in numbers): raise ValueError('invalid reservation')
    used=current['used_bytes'];available=current['available_bytes'];inodes=current['inodes'];free_inodes=current['free_inodes']
    if any(not isinstance(n,(int,float)) or not math.isfinite(n) or n<0 for n in (used,available,inodes,free_inodes)) or used+available<=0 or free_inodes>inodes:
        raise ValueError('invalid filesystem counters')
    effective=used+available
    percent=100*used/effective
    inode_percent=100*(inodes-free_inodes)/inodes if inodes else None
    points=sorted([p for p in history if current['at']-7*86400<=p['at']<current['at']]+[current],key=lambda p:p['at'])
    intervals=[]
    for a,b in zip(points,points[1:]):
        delta=b['at']-a['at']
        if delta>=60:
            intervals.append(max(0,b['used_bytes']-a['used_bytes'])/delta)
    observed_peak=max(intervals) if intervals else None
    history_span=points[-1]['at']-points[0]['at']
    # Short observations measure activity, not a trustworthy daily/upgrade peak.
    calibrated=history_span>=6*3600 and len(intervals)>=6
    projected_72h=math.ceil((observed_peak or 0)*72*3600)
    reserve=max(recovery_floor_bytes,2*largest_state_bytes+transient_peak_bytes+pending_bytes,projected_72h)
    after=available-requested_bytes
    projected_percent=100*(used+requested_bytes)/effective
    inode_floor=max(100000,math.ceil(inodes*.10)) if inodes else 100000
    remaining_inodes=free_inodes-planned_inodes
    critical=percent>=90 or available<=reserve or (inode_percent is not None and inode_percent>=90) or free_inodes<inode_floor
    warning=percent>=85 or (inode_percent is not None and inode_percent>=85)
    state='CRITICAL' if critical else 'WARN' if warning else 'OK'
    reasons=[]
    if state!='OK':reasons.append('current_'+state.lower())
    if after<reserve:reasons.append('recovery_reserve')
    if projected_percent>=85:reasons.append('projected_85_percent')
    if remaining_inodes<inode_floor:reasons.append('inode_reserve')
    if inode_percent is None:reasons.append('inode_accounting_unknown')
    if not calibrated:reasons.append('growth_and_peak_history_uncalibrated')
    return {'state':state,'df_usage_percent':percent,'inode_usage_percent':inode_percent,
            'available_bytes':available,'free_inodes':free_inodes,'reserve_bytes':reserve,
            'ext_reserved_blocks_not_counted_as_available_bytes':current.get('reserved_bytes',0),
            'headroom_to_85_bytes':max(0,int(effective*.85-used)),
            'headroom_to_90_bytes':max(0,int(effective*.90-used)),
            'observed_peak_growth_bytes_per_second':observed_peak,
            'observed_history_seconds':history_span,'history_calibrated':calibrated,
            'conservative_72h_growth_reserve_bytes':projected_72h,
            'requested_bytes':requested_bytes,'admission_allowed':not reasons,
            'admission_blockers':reasons,'lightweight_monitoring_allowed':True,
            'automatic_deletion_authorized':False}

def current_policy(root=ROOT):
    paths=[root/'09_configs/hermes/state.db',root/'14_ledgers/v8_canonical_core.sqlite3']
    largest=max((p.stat().st_size for p in paths if p.is_file()),default=0)
    return evaluate(sample(root),largest_state_bytes=largest)

def main():
    p=argparse.ArgumentParser();p.add_argument('--root',type=Path,default=ROOT);p.add_argument('--history',type=Path)
    p.add_argument('--requested-bytes',type=int,default=0);p.add_argument('--pending-bytes',type=int,default=0)
    p.add_argument('--largest-state-bytes',type=int,default=0);p.add_argument('--transient-peak-bytes',type=int,default=2*GIB)
    a=p.parse_args();history=json.loads(a.history.read_text()) if a.history else []
    print(json.dumps(evaluate(sample(a.root),history,a.requested_bytes,a.pending_bytes,a.largest_state_bytes,a.transient_peak_bytes),indent=2,sort_keys=True))

if __name__=='__main__':main()
