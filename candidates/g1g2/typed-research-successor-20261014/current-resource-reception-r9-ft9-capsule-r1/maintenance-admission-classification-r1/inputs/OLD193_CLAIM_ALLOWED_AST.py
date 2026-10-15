def claim_allowed(worker):
    if worker.node_id != 'local-01' or not (CONTROL / 'active.json').exists():
        return True
    with locked():
        bound = active()
        if bound is None:
            return True
        store, intent = bound
        state = store.state()
        return state is None or state['phase'] not in core().CLAIM_BLOCKING
