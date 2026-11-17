"""Automatic comparison only; retained correction request identities stay unchanged."""
def _automatic_closed_fact_change(report, baseline):
    """Ignore only retired all-UNKNOWN paired fields for automatic notification.

    Keep closed_fact_identity unchanged: retained requests bind its original digest.
    """
    retired = ('paired_development_receipts', 'paired_failed_receipts',
               'paired_recomputed_receipt_ratio')
    required = {'value', 'observed', 'numerator', 'denominator', 'reason', 'scope'}
    def comparison(value):
        value = copy.deepcopy(value)
        for period in value.get('seven_dimensions', {}).get('retrospective', {}).values():
            if not period:continue
            metrics = period['metrics']
            for name in retired:
                metric = metrics.get(name)
                if (isinstance(metric, dict) and required <= set(metric)
                        and all(metric[k] is None for k in ('value', 'numerator', 'denominator'))
                        and (metric['observed'] is None or type(metric['observed']) is int and metric['observed'] == 0)
                        and metric['reason'] == 'PAIRED_RECEIPT_COVERAGE_UNKNOWN'
                        and metric['scope'] == 'CURRENT_REGISTERED_PAIRED_PROGRAMS_AUTHENTICATED_RECEIPT_TIME_NOT_ALL_RESEARCH'):
                    del metrics[name]
        return closed_fact_identity(value)
    return comparison(report) != comparison(baseline)
