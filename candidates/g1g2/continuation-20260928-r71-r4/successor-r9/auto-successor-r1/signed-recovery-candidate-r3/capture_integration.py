"""Adapter for the original native_run finalizer, outside the native unit.

No launch is implemented here. A reviewed gated launcher must supply proc with
its real pipe FDs, unit, cgroup, unprivileged UID, and privilege restrictions.
The current same-unit root wrapper intentionally cannot satisfy the probe.
"""
from pathlib import Path
import trusted_capture as W

def prepare(attempt, capture, qualification_manifest, request, *, identity_probe=W.linux_identity, owner=0):
    sources = {'invocation.json': Path(attempt)/'invocation.json',
               'launch-intent.json': Path(attempt)/'launch-intent.json',
               'qualification-manifest.raw': Path(qualification_manifest),
               'capture-manifest.raw': Path(capture)/'manifest.json', 'request.raw': Path(request)}
    return W.Witness(Path(attempt)/'trusted-capture', sources,
                     identity_probe=identity_probe, owner=owner)

def complete_observed(N, witness, proc, capture, manifest, *, timeout=330):
    """Use observed exit and exact bytes, then the unchanged original finalizer.

    Call prepare BEFORE Popen, after the already-charged launch intent. This
    method is NOT called from the current native unit. Input stdin and native
    timeout/resource handling stay with the existing launcher, not a retry here.
    """
    capture = W.physical(capture)
    W.require(W.read(capture/'manifest.json') == W.read(witness.folder/'capture-manifest.raw'),
              'original_manifest_before_pipe_read')
    W.require(N.encoded(manifest) == W.read(capture/'manifest.json'), 'original_finalizer_manifest')
    execution = witness.drain(proc, timeout=timeout)
    for name in ('stdout.raw','stderr.raw','execution.json'):
        W.exclusive(capture/name,W.read(witness.folder/name))
    W.exclusive(capture/'process.json',N.encoded({'pid':proc.pid}))
    return N.finalize(capture,manifest,execution)
