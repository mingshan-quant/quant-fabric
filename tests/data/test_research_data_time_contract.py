"""UTC boundaries between half-open research windows and inclusive download dates.

A research timerange `YYYYMMDD-YYYYMMDD` includes its first day and excludes
its last, while history downloads and feature sidecars name dates of their
own.  These tests pin how the module converts between the two, what the
time-boundary contract records, and which errors the fail-closed validator
reports, so that no download or sidecar reaches into the sealed OOS window.
Pure functions only: nothing is read or written.
"""
import sys
import unittest
from datetime import date
from pathlib import Path

try:
    from qf.data import research_data_time_contract as T
except ImportError:
    for _parent in Path(__file__).resolve().parents:
        if (_parent / 'runtime/hub/research_data_time_contract.py').is_file():
            sys.path.insert(0, str(_parent / 'runtime/hub'))
            break
    import research_data_time_contract as T


HALF_OPEN = 'start_inclusive_end_exclusive_utc_v1'


def contract(cutoff_iso, discovery, oos):
    return {
        'schema_version': 'research_data_time_boundary_v1',
        'timezone': 'UTC',
        'knowledge_cutoff_date_inclusive': cutoff_iso,
        'discovery_timerange': discovery,
        'discovery_timerange_semantics': HALF_OPEN,
        'historical_range_end_semantics': 'inclusive_utc_date_v1',
        'feature_sidecar_date_window_semantics': HALF_OPEN,
        'oos_timerange': oos,
        'oos_timerange_semantics': HALF_OPEN,
    }


class Text:
    """Anything whose str() is the value; the module stores str() of its inputs."""

    def __init__(self, value):
        self.value = value

    def __str__(self):
        return self.value


class Constants(unittest.TestCase):
    def test_published_names(self):
        self.assertEqual(T.SCHEMA_VERSION, 'research_data_time_boundary_v1')
        self.assertEqual(T.UTC, 'UTC')
        self.assertEqual(T.TIMERANGE_SEMANTICS, HALF_OPEN)
        self.assertEqual(T.INCLUSIVE_DATE_SEMANTICS, 'inclusive_utc_date_v1')
        self.assertEqual(T.SIDECAR_WINDOW_SEMANTICS, HALF_OPEN)


class ParseDate(unittest.TestCase):
    def test_compact_and_dashed_forms(self):
        self.assertEqual(T._parse_date('20260131', field='x'), date(2026, 1, 31))
        self.assertEqual(T._parse_date('2026-01-31', field='x'), date(2026, 1, 31))
        self.assertEqual(T._parse_date(Text('20240229'), field='x'), date(2024, 2, 29))

    def test_anything_else_names_the_field(self):
        for value in ('2026/01/31', '', None, 0, '20260231', '2026-1-31x', ' 20260131', '20260131 '):
            with self.subTest(value=value):
                with self.assertRaises(ValueError) as caught:
                    T._parse_date(value, field='cutoff')
                self.assertEqual(str(caught.exception), 'cutoff_invalid')


class ParseTimerange(unittest.TestCase):
    def test_a_valid_range(self):
        self.assertEqual(T.parse_timerange('20260101-20260201'), (date(2026, 1, 1), date(2026, 2, 1)))
        self.assertEqual(T.parse_timerange(Text('20260101-20260102')), (date(2026, 1, 1), date(2026, 1, 2)))

    def test_shape_errors(self):
        for value in ('20260101-2026020', '20260101-202602011', '20260101_20260201', '2026010120260201X',
                      '', None, '2026-01-01-2026-02-01'):
            with self.subTest(value=value):
                with self.assertRaises(ValueError) as caught:
                    T.parse_timerange(value)
                self.assertEqual(str(caught.exception), 'timerange_invalid')

    def test_bad_halves_and_order_name_the_field(self):
        cases = {
            '2026x101-20260201': 'oos_start_invalid',
            '20260101-2026x201': 'oos_end_invalid',
            '2026x101-2026x201': 'oos_start_invalid',
            '20260101-20260101': 'oos_not_increasing',
            '20260201-20260101': 'oos_not_increasing',
            '20260101_20260201': 'oos_invalid',
        }
        for value, error in cases.items():
            with self.subTest(value=value):
                with self.assertRaises(ValueError) as caught:
                    T.parse_timerange(value, field='oos')
                self.assertEqual(str(caught.exception), error)


class Conversions(unittest.TestCase):
    def test_last_allowed_day_of_a_half_open_range(self):
        self.assertEqual(T.inclusive_end_from_timerange('20260101-20260301'), '20260228')
        self.assertEqual(T.inclusive_end_from_timerange('20240101-20240301'), '20240229')
        self.assertEqual(T.inclusive_end_from_timerange('20251231-20260101'), '20251231')
        with self.assertRaises(ValueError) as caught:
            T.inclusive_end_from_timerange('20260301-20260101')
        self.assertEqual(str(caught.exception), 'timerange_not_increasing')

    def test_boundary_after_an_inclusive_day(self):
        self.assertEqual(T.exclusive_boundary_after_inclusive_date('2026-12-31'), '20270101')
        self.assertEqual(T.exclusive_boundary_after_inclusive_date('20240228'), '20240229')
        with self.assertRaises(ValueError) as caught:
            T.exclusive_boundary_after_inclusive_date('31/12/2026')
        self.assertEqual(str(caught.exception), 'inclusive_date_invalid')

    def test_the_two_conversions_are_inverse(self):
        for timerange in ('20260101-20260201', '20240215-20240301'):
            with self.subTest(timerange=timerange):
                last = T.inclusive_end_from_timerange(timerange)
                self.assertEqual(T.exclusive_boundary_after_inclusive_date(last), timerange[9:])


class BuildContract(unittest.TestCase):
    def test_the_recorded_contract(self):
        built = T.build_time_boundary_contract(
            knowledge_cutoff='20260331', discovery_timerange='20260101-20260401',
            oos_timerange='20260401-20260601')
        self.assertEqual(built, contract('2026-03-31', '20260101-20260401', '20260401-20260601'))

    def test_timeranges_are_stored_as_text(self):
        built = T.build_time_boundary_contract(
            knowledge_cutoff='2026-03-31', discovery_timerange=Text('20260101-20260401'),
            oos_timerange=Text('20260401-20260601'))
        self.assertEqual(built['discovery_timerange'], '20260101-20260401')
        self.assertEqual(built['oos_timerange'], '20260401-20260601')

    def test_discovery_may_end_the_day_after_the_cutoff_and_no_later(self):
        ok = T.build_time_boundary_contract(
            knowledge_cutoff='2026-03-31', discovery_timerange='20260101-20260401',
            oos_timerange='20260401-20260601')
        self.assertEqual(ok['knowledge_cutoff_date_inclusive'], '2026-03-31')
        with self.assertRaises(ValueError) as caught:
            T.build_time_boundary_contract(
                knowledge_cutoff='2026-03-31', discovery_timerange='20260101-20260402',
                oos_timerange='20260402-20260601')
        self.assertEqual(str(caught.exception), 'discovery_timerange_after_knowledge_cutoff')

    def test_errors_are_checked_cutoff_then_discovery_then_oos(self):
        cases = (
            (('bad', 'bad', 'bad'), 'knowledge_cutoff_invalid'),
            (('2026-03-31', 'bad', 'bad'), 'discovery_timerange_invalid'),
            (('2026-03-31', '20260101-20260401', 'bad'), 'oos_timerange_invalid'),
            (('2026-03-31', '20260101-20260501', 'bad'), 'oos_timerange_invalid'),
            (('2026-03-31', '20260101-20260501', '20260601-20260501'), 'oos_timerange_not_increasing'),
        )
        for (cutoff, discovery, oos), error in cases:
            with self.subTest(error=error, discovery=discovery):
                with self.assertRaises(ValueError) as caught:
                    T.build_time_boundary_contract(
                        knowledge_cutoff=cutoff, discovery_timerange=discovery, oos_timerange=oos)
                self.assertEqual(str(caught.exception), error)


class Requirements(unittest.TestCase):
    def build(self, timeframes):
        return T.data_time_requirements(
            knowledge_cutoff='2026-03-31', discovery_timerange='20260101-20260401',
            oos_timerange='20260401-20260601', informative_timeframes=timeframes)

    def test_hourly_only(self):
        for timeframes in ([], ['15m', '1d', '4H']):
            with self.subTest(timeframes=timeframes):
                self.assertEqual(self.build(timeframes), {
                    'historical_ranges': {'1h': {'start_date': '2025-05-15', 'end_date': '20260331'}},
                    'oos_historical_ranges': {'1h': {'start_date': '2025-05-15', 'end_date': '20260531'}},
                    'time_boundary_contract': contract('2026-03-31', '20260101-20260401', '20260401-20260601'),
                })

    def test_four_hour_history_starts_a_month_earlier(self):
        built = self.build(['15m', '4h'])
        self.assertEqual(built['historical_ranges'], {
            '1h': {'start_date': '2025-05-15', 'end_date': '20260331'},
            '4h': {'start_date': '2025-04-15', 'end_date': '20260331'},
        })
        self.assertEqual(built['oos_historical_ranges'], {
            '1h': {'start_date': '2025-05-15', 'end_date': '20260531'},
            '4h': {'start_date': '2025-04-15', 'end_date': '20260531'},
        })

    def test_requirements_pass_their_own_validator(self):
        built = self.build(['4h'])
        payload = {'knowledge_cutoff': '2026-03-31',
                   'windows': {'discovery': '20260101-20260401', 'oos_validation': '20260401-20260601'},
                   'data_requirements': built}
        self.assertEqual(T.validate_research_data_time_contract(payload), [])

    def test_bad_inputs_raise(self):
        for kwargs, error in (
            ({'discovery_timerange': 'x'}, 'timerange_invalid'),
            ({'oos_timerange': '20260601-20260401'}, 'timerange_not_increasing'),
            ({'knowledge_cutoff': '2026-03-30'}, 'discovery_timerange_after_knowledge_cutoff'),
            ({'knowledge_cutoff': 'never'}, 'knowledge_cutoff_invalid'),
        ):
            arguments = {'knowledge_cutoff': '2026-03-31', 'discovery_timerange': '20260101-20260401',
                         'oos_timerange': '20260401-20260601', 'informative_timeframes': ['4h']}
            arguments.update(kwargs)
            with self.subTest(error=error):
                with self.assertRaises(ValueError) as caught:
                    T.data_time_requirements(**arguments)
                self.assertEqual(str(caught.exception), error)


DISCOVERY = '20260101-20260401'
OOS = '20260401-20260601'


def payload(cutoff='2026-04-30', historical=None, sidecars=None, contract_override=None):
    cutoff_iso = T._parse_date(cutoff, field='c').isoformat()
    requirements = {
        'historical_ranges': historical if historical is not None
        else {'1h': {'start_date': '2025-05-15', 'end_date': '2026-03-31'}},
        'time_boundary_contract': contract_override if contract_override is not None
        else contract(cutoff_iso, DISCOVERY, OOS),
    }
    document = {'knowledge_cutoff': cutoff,
                'windows': {'discovery': DISCOVERY, 'oos_validation': OOS},
                'data_requirements': requirements}
    if sidecars is not None:
        document['feature_sidecars'] = sidecars
    return document


def sidecar(**changes):
    item = {'date_window_semantics': HALF_OPEN, 'knowledge_cutoff': '2026-04-30',
            'start_date': '2026-01-01', 'end_date': '2026-04-01'}
    item.update(changes)
    return item


V = T.validate_research_data_time_contract


class ValidateInputs(unittest.TestCase):
    def test_a_consistent_payload_has_no_errors(self):
        self.assertEqual(V(payload(sidecars=[sidecar()])), [])

    def test_windows_come_from_the_windows_block_first(self):
        document = payload()
        document['timerange'] = '20250101-20250201'
        document['oos_timerange'] = 'junk'
        self.assertEqual(V(document), [])

    def test_top_level_timeranges_are_the_fallback(self):
        for windows in ({}, None, 'x', {'discovery': '', 'oos_validation': None}):
            with self.subTest(windows=windows):
                document = payload()
                document['windows'] = windows
                document['timerange'] = DISCOVERY
                document['oos_timerange'] = OOS
                self.assertEqual(V(document), [])

    def test_a_parse_failure_is_the_only_error(self):
        cases = (
            ({'knowledge_cutoff': None}, 'knowledge_cutoff_invalid'),
            ({'windows': {'discovery': 'x', 'oos_validation': OOS}}, 'discovery_timerange_invalid'),
            ({'windows': {'discovery': DISCOVERY, 'oos_validation': '20260601-20260401'}},
             'oos_timerange_not_increasing'),
            ({'knowledge_cutoff': '2026-03-30'}, 'discovery_timerange_after_knowledge_cutoff'),
            ({'windows': {}}, 'discovery_timerange_invalid'),
        )
        for change, error in cases:
            with self.subTest(error=error):
                document = payload(historical={'1h': 'junk'}, sidecars=['junk'])
                document.update(change)
                self.assertEqual(V(document), [error])

    def test_the_contract_must_match_exactly(self):
        stale = contract('2026-04-30', DISCOVERY, OOS)
        stale['oos_timerange'] = '20260401-20260701'
        extra = dict(contract('2026-04-30', DISCOVERY, OOS), note='x')
        for value in ({}, stale, extra):
            with self.subTest(value=value):
                self.assertEqual(V(payload(contract_override=value)),
                                 ['time_boundary_contract_missing_or_mismatched'])

    def test_where_the_contract_may_live(self):
        good = contract('2026-04-30', DISCOVERY, OOS)
        document = payload()
        document['data_requirements'].pop('time_boundary_contract')
        self.assertEqual(V(document), ['time_boundary_contract_missing_or_mismatched'])
        document['time_boundary_contract'] = good
        self.assertEqual(V(document), [])
        document['data_requirements']['time_boundary_contract'] = 'junk'
        self.assertEqual(V(document), [])
        document['data_requirements']['time_boundary_contract'] = {}
        self.assertEqual(V(document), ['time_boundary_contract_missing_or_mismatched'])
        document['time_boundary_contract'] = 'junk'
        document['data_requirements'].pop('time_boundary_contract')
        self.assertEqual(V(document), ['time_boundary_contract_missing_or_mismatched'])

    def test_requirements_that_are_not_a_mapping_are_ignored(self):
        document = payload()
        document['data_requirements'] = ['junk']
        document['time_boundary_contract'] = contract('2026-04-30', DISCOVERY, OOS)
        document['historical_ranges'] = {'1h': {'start_date': '2025-05-15', 'end_date': '2026-04-01'}}
        self.assertEqual(V(document), ['historical_range_after_discovery_window:1h'])

    def test_where_historical_ranges_may_live(self):
        late = {'1h': {'start_date': '2025-05-15', 'end_date': '2026-04-01'}}
        document = payload(historical={})
        document['historical_ranges'] = late
        self.assertEqual(V(document), [])
        document['data_requirements']['historical_ranges'] = None
        self.assertEqual(V(document), ['historical_range_after_discovery_window:1h'])
        document['historical_ranges'] = ['junk']
        self.assertEqual(V(document), [])


class ValidateHistory(unittest.TestCase):
    def errors(self, ranges, cutoff='2026-04-30'):
        return V(payload(cutoff=cutoff, historical=ranges))

    def test_shape_and_date_errors(self):
        self.assertEqual(self.errors({'4h': None, '1h': 'x'}),
                         ['historical_range_invalid:1h', 'historical_range_invalid:4h'])
        self.assertEqual(self.errors({'1h': {'start_date': 'x', 'end_date': '2026-04-30'}}),
                         ['historical_start:1h_invalid'])
        self.assertEqual(self.errors({'1h': {'start_date': '2025-05-15'}}), ['historical_end:1h_invalid'])

    def test_order_and_bounds(self):
        self.assertEqual(self.errors({'1h': {'start_date': '2026-03-31', 'end_date': '2026-03-31'}}), [])
        self.assertEqual(self.errors({'1h': {'start_date': '2026-03-31', 'end_date': '2026-03-30'}}),
                         ['historical_range_reversed:1h'])
        self.assertEqual(self.errors({'1h': {'start_date': '2025-05-15', 'end_date': '20260401'}}),
                         ['historical_range_after_discovery_window:1h'])
        self.assertEqual(
            self.errors({'1h': {'start_date': '2026-05-03', 'end_date': '2026-05-01'}}),
            ['historical_range_reversed:1h', 'historical_range_after_knowledge_cutoff:1h',
             'historical_range_after_discovery_window:1h'])

    def test_the_cutoff_day_itself_is_allowed(self):
        self.assertEqual(self.errors({'1h': {'start_date': '2025-05-15', 'end_date': '2026-03-31'}},
                                     cutoff='2026-03-31'), [])
        self.assertEqual(self.errors({'1h': {'start_date': '2025-05-15', 'end_date': '2026-04-01'}},
                                     cutoff='2026-03-31'),
                         ['historical_range_after_knowledge_cutoff:1h',
                          'historical_range_after_discovery_window:1h'])

    def test_one_bad_timeframe_does_not_stop_the_rest(self):
        self.assertEqual(
            self.errors({'b': {'start_date': 'x'}, 'a': 'x', 'c': {'start_date': '2025-01-01', 'end_date': '2026-04-02'}}),
            ['historical_range_invalid:a', 'historical_start:b_invalid', 'historical_range_after_discovery_window:c'])
        self.assertEqual(
            self.errors({'a': {'start_date': '2025-01-01', 'end_date': '2026-04-02'}, 'b': None}),
            ['historical_range_after_discovery_window:a', 'historical_range_invalid:b'])


class ValidateSidecars(unittest.TestCase):
    def errors(self, *items, cutoff='2026-04-30'):
        return V(payload(cutoff=cutoff, sidecars=list(items)))

    def test_shape_semantics_and_cutoff_text(self):
        self.assertEqual(self.errors(sidecar(), 'x', None), ['feature_sidecar_invalid:1', 'feature_sidecar_invalid:2'])
        self.assertEqual(self.errors(sidecar(date_window_semantics='inclusive_utc_date_v1')),
                         ['feature_sidecar_window_semantics_invalid:0'])
        self.assertEqual(self.errors(sidecar(knowledge_cutoff='20260430')),
                         ['feature_sidecar_knowledge_cutoff_mismatch:0'])
        self.assertEqual(self.errors(sidecar(knowledge_cutoff=None)),
                         ['feature_sidecar_knowledge_cutoff_mismatch:0'])

    def test_bad_dates_skip_only_the_window_checks(self):
        self.assertEqual(self.errors(sidecar(date_window_semantics=None, start_date='x', end_date='2027-01-01')),
                         ['feature_sidecar_window_semantics_invalid:0', 'sidecar_start:0_invalid'])
        self.assertEqual(self.errors(sidecar(), sidecar(end_date=None), sidecar(end_date='2026-04-02')),
                         ['sidecar_end:1_invalid', 'feature_sidecar_after_discovery_window:2'])

    def test_window_order_and_bounds(self):
        self.assertEqual(self.errors(sidecar(start_date='2026-04-01')), ['feature_sidecar_window_reversed:0'])
        self.assertEqual(self.errors(sidecar(start_date='2026-03-31')), [])
        self.assertEqual(self.errors(sidecar(end_date='20260402')), ['feature_sidecar_after_discovery_window:0'])
        self.assertEqual(self.errors(sidecar(end_date='2026-05-01')), ['feature_sidecar_after_discovery_window:0'])
        self.assertEqual(self.errors(sidecar(start_date='2026-05-03', end_date='2026-05-02')),
                         ['feature_sidecar_window_reversed:0', 'feature_sidecar_after_knowledge_cutoff:0',
                          'feature_sidecar_after_discovery_window:0'])

    def test_end_may_be_the_day_after_the_cutoff(self):
        self.assertEqual(self.errors(sidecar(knowledge_cutoff='2026-03-31'), cutoff='2026-03-31'), [])
        self.assertEqual(self.errors(sidecar(knowledge_cutoff='2026-03-31', end_date='2026-04-02'), cutoff='2026-03-31'),
                         ['feature_sidecar_after_knowledge_cutoff:0', 'feature_sidecar_after_discovery_window:0'])

    def test_where_sidecars_may_live(self):
        document = payload(sidecars=[])
        document['data_requirements']['feature_sidecars'] = [sidecar(end_date='2026-04-02')]
        self.assertEqual(V(document), ['feature_sidecar_after_discovery_window:0'])
        document['feature_sidecars'] = [sidecar()]
        self.assertEqual(V(document), [])
        document['feature_sidecars'] = None
        self.assertEqual(V(document), ['feature_sidecar_after_discovery_window:0'])
        document['data_requirements']['feature_sidecars'] = None
        self.assertEqual(V(document), [])

    def test_the_validator_does_not_change_its_input(self):
        document = payload(historical={'1h': 'x'}, sidecars=[sidecar(end_date='2027-01-01'), 'x'])
        before = repr(document)
        V(document)
        self.assertEqual(repr(document), before)


if __name__ == '__main__':
    unittest.main()
