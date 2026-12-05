"""Run with the frozen checkout on sys.path. This probes scheduling, not fills."""
import json
import os
from collections import Counter
from contextlib import nullcontext
from unittest.mock import patch

import loop
from producer import fine_analysis_bridge as bridge


def measure(actions):
    with (patch.dict(os.environ, {'QF_LOCAL_RESEARCH_ONLY': '1'}),
          patch.object(loop.S, 'control', return_value={'pause_new': False}),
          patch.object(loop, 'guardrails', return_value={'ok': True}),
          patch.object(loop, 'snapshot_writes', return_value=nullcontext()),
          patch.object(loop.S, 'observe_changed'),
          patch.object(bridge, 'advance_one', return_value={'state': 'CREATED_OR_RECOVERED'}) as dispatch):
        for action in actions:
            loop._fine_when_waiting('/isolated-test', action)
    return {'input_actions': dict(Counter(actions)), 'preparation_dispatches': dispatch.call_count}


modes = (['PROGRESS'] * 100, ['PROGRESS'] * 99 + ['WAIT_HOST_CHILD_CAPACITY'], ['WAIT_HOST_CHILD_CAPACITY'] * 100)
measurements = [measure(actions) for actions in modes]
print(json.dumps(measurements, sort_keys=True))
assert [row['preparation_dispatches'] for row in measurements] == [0, 1, 100]
