"""#1335 gap 6: one-step neighbours of a selected grid setting are found and described, never invented."""
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = next(path for path in Path(__file__).resolve().parents if (path / "AGENTS.md").is_file())
spec = importlib.util.spec_from_file_location('plateau', ROOT / 'tools/parameter_plateau.py')
P = importlib.util.module_from_spec(spec)
spec.loader.exec_module(P)


def grid(metric):
    return [dict(params=dict(lookback=lb, hold=h), metric=metric(lb, h))
            for lb in (3, 6, 12, 24) for h in (2, 4, 8)]


class Neighbourhood(unittest.TestCase):
    def test_smooth_surface_is_a_plateau(self):
        got = P.neighbourhood(grid(lambda lb, h: 10 - abs(lb - 6) * 0.2 - abs(h - 4) * 0.3), dict(lookback=6, hold=4))
        self.assertEqual(got['plateau_class'], 'PLATEAU')
        self.assertEqual(sorted((n['changed'], n['value']) for n in got['neighbours']),
                         [('hold', 2), ('hold', 8), ('lookback', 3), ('lookback', 12)])
        self.assertEqual(got['selected_rank'], 1)
        self.assertEqual(got['share_positive'], 1)

    def test_lone_peak_is_an_isolated_spike(self):
        got = P.neighbourhood(grid(lambda lb, h: 9.0 if (lb, h) == (12, 4) else -1.0), dict(lookback=12, hold=4))
        self.assertEqual(got['plateau_class'], 'ISOLATED_SPIKE')
        self.assertEqual(got['neighbour_median'], -1.0)

    def test_edge_of_grid_and_unevaluated_neighbour(self):
        rows = grid(lambda lb, h: 5.0)
        for row in rows:
            if row['params'] == dict(lookback=6, hold=2):
                row['metric'] = None
        got = P.neighbourhood(rows, dict(lookback=3, hold=2))
        self.assertEqual(len(got['neighbours']), 1)          # corner: hold 4 only; lookback 6 not evaluated
        self.assertEqual(got['neighbours_not_evaluated'], [{'lookback': 6}])
        self.assertEqual(got['plateau_class'], 'PLATEAU_PARTIAL')

    def test_lone_point_has_no_neighbours(self):
        got = P.neighbourhood([dict(params=dict(a=1), metric=2.0)], dict(a=1))
        self.assertEqual(got['plateau_class'], 'NO_NEIGHBOURS')
        self.assertIsNone(got['neighbour_median'])

    def test_bad_input_is_refused(self):
        good = grid(lambda lb, h: 1.0)
        cases = [
            (good + [dict(good[0])], dict(lookback=3, hold=2), 'row_duplicate'),
            (good, dict(lookback=5, hold=2), 'selected_not_in_grid'),
            (good, dict(lookback=3), 'row_params'),
            ([dict(params=dict(lookback=3, hold=2), metric=float('nan'))], dict(lookback=3, hold=2), 'row_metric'),
            ([dict(params=dict(lookback=3, hold=2), metric=None)], dict(lookback=3, hold=2), 'selected_metric_missing'),
            (good, dict(lookback=True, hold=2), 'selected_value'),
        ]
        for rows, selected, reason in cases:
            with self.subTest(reason), self.assertRaises(P.PlateauError) as raised:
                P.neighbourhood(rows, selected)
            self.assertEqual(str(raised.exception), reason)

    def test_command_line(self):
        rows = grid(lambda lb, h: float(lb + h))
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'g.json'
            path.write_text(json.dumps(rows))
            out = subprocess.run([sys.executable, str(ROOT / 'tools/parameter_plateau.py'), str(path),
                                  '--selected', json.dumps(dict(lookback=6, hold=4))],
                                 capture_output=True, text=True, check=True)
        self.assertEqual(json.loads(out.stdout), P.neighbourhood(rows, dict(lookback=6, hold=4)))


if __name__ == '__main__':
    unittest.main()
