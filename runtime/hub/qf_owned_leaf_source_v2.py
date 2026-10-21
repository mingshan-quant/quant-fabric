"""Build bindings only. Actual Main3/leaf/grant data come from the signed catalog.

Keeping eventual Worker/receipt hashes out of Root Source avoids a hash cycle.
No environment override or caller-provided pathname is used as authority.
"""
PAIRS = ('BNB/USDT:USDT', 'BTC/USDT:USDT', 'ETH/USDT:USDT')
ROOT_API_SOURCE_SHA256 = 'df5ac916d0684567d5b665ed69f83f3c8560b82c90ac9ed3df6f96d159e12566'
POLICY_SCOPE_SHA256 = '2eb8481427ae222de083c9a35124f31b2d114083f0b7141c80901b0da59ebf7c'
POLICY_SCOPE_BYTES = 3765

