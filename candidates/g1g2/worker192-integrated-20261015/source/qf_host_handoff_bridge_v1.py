"""Keep an owned canary's local restart phase until original exit_decision."""
def should_hold(state, intent):
    if not isinstance(state, dict) or not isinstance(intent, dict):
        raise ValueError('handoff_terminal_binding_unknown')
    task = state.get('task') if isinstance(state.get('task'), dict) else {}
    return (state.get('task_id', task.get('task_id')) == intent['canary_task_id']
            and state.get('phase') == 'WAITING_SUPERVISOR_RESTART')


def hold_terminal_release(worker, state):
    import qf_host_handoff as h
    if worker.node_id != 'local-01' or not (h.CONTROL / 'active.json').exists():
        return False
    with h.locked():
        bound = h.active()
        return False if bound is None else should_hold(state, bound[1])
