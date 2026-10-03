"""Pinned pure function extraction, not a production module."""
from reporting_snapshot import digest

def closed_fact_identity(report):
    """Exclude observation/current-state churn from automatic historical revisions."""
    facts = {'window': report['window'], **{
        key: sorted(report[key], key=lambda event: event['event_id'])
        for key in ['changes', 'corrections']}}
    if 'seven_dimensions' in report:
        facts['retrospective'] = {name: {
            'metrics': {k: {field: m.get(field) for field in ('value', 'observed', 'numerator', 'denominator', 'reason', 'scope')}
                for k, m in period['metrics'].items()}, 'economic_results': period['economic_results'],
            'coverage_complete': period['coverage_complete'], 'economic_coverage_complete': period['economic_coverage_complete']}
            for name, period in report['seven_dimensions']['retrospective'].items() if period}
    if 'owner_evidence' in report:
        facts['source_reported_closed_facts'] = [f for f in report['owner_evidence'].get('facts', [])
            if f.get('period') in ('CLOSED_WINDOW_SOURCE_REPORTED_FACT', 'HISTORICAL_SEPARATE_NOT_NEW_WINDOW_FACT')
            and f.get('status') != 'NOT_KNOWN_AT_CUTOFF']
    return digest(facts)
