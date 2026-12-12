"""Synthetic two-state counterexample. No market data or live system access."""
import json
from pathlib import Path
from statistics import mean, pstdev, stdev

positive = [9.7, 9.8, 9.9, 10.0, 10.1, 10.2, 10.3]
negative = [-value for value in positive]
states = []
for label, values in [('common_positive_shock', positive), ('common_negative_shock', negative)]:
    mu, sd = mean(values), stdev(values)
    states.append({'state': label, 'probability': 0.5, 'seven_phase_net_values': values,
                   'phase_mean': mu, 'phase_sample_sd': sd, 'phase_population_sd': pstdev(values),
                   'criterion_mean_positive_sd_le_half_mean': mu > 0 and sd <= mu / 2})
expectation = [(a+b)/2 for a,b in zip(positive,negative)]
assert expectation == [0.0] * 7
assert states[0]['criterion_mean_positive_sd_le_half_mean'] is True
assert states[1]['criterion_mean_positive_sd_le_half_mean'] is False
result = {'scope': 'PURELY SYNTHETIC post-cost values; not a quant-fabric backtest or profit claim',
          'null': 'Each phase has exactly zero expected net profit across two equally likely common states.',
          'states': states, 'each_phase_expected_net': expectation,
          'criterion_pass_probability_under_this_null': 0.5,
          'cross_phase_dependence': 'Each phase is a positive multiple of the same sign; pairwise correlation 1.'}
Path(__file__).with_suffix('.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
print(json.dumps(result,ensure_ascii=False,indent=2))
