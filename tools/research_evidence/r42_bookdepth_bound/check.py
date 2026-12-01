from fractions import Fraction as F
from itertools import combinations_with_replacement, product
import json

def book(*rows):
    return [(F(str(price)), F(str(qty))) for price, qty in rows]

def sums(rows):
    return sum(q for _,q in rows), sum(p*q for p,q in rows)

def sweep(rows, q, buy):
    remaining = F(q); notional = 0
    for p, size in sorted(rows, reverse=not buy):
        take = min(remaining, size)
        notional += p*take
        remaining -= take
        if remaining == 0:
            return notional / q
    return None

# These books have identical best bid/ask and mid, and the same published sums at 1%.
X = (book((100.1,1),(100.9,1)),book((99.9,1),(99.1,1)))
Y = (book((100.1,.25),(100.5,1.5),(100.9,.25)),book((99.9,.25),(99.5,1.5),(99.1,.25)))
assert tuple(sums(s) for s in X) == tuple(sums(s) for s in Y) == ((2,201),(2,199))
unit = [[float(sweep(rows,q=1,buy=side==0)) for side, rows in enumerate(b)] for b in (X,Y)]
assert unit == [[100.1,99.9],[100.4,99.6]]
# Third coin lies beyond the known band; second order can have arbitrarily large cost.
third = [float(sweep(x+book((p,1)), q=3, buy=True)) for x,p in ((X[0],102),(Y[0],150))]
assert third == [101.,117.] and F(117)>F('100.5')*F('1.01')
count=0
for p in combinations_with_replacement(range(98,103),3):
    for qty in product([1,2,3], repeat=3):
        levels = list(zip(p,qty))
        Q,N = sums(levels)
        A = F(N,Q)
        for half in range(1,2*Q+1):
            q=F(half,2)
            assert sweep(levels,q,True)<=A<=sweep(levels,q,False)
            count+=1
print(json.dumps(dict(unit_buy_sell=unit,three_coin_buy=third,
                      weighted_prefix_comparisons=count,exact_rational_arithmetic=True),indent=2))
