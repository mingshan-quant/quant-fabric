"""Build bindings only. Actual Main3/leaf/grant data come from the signed catalog.

Keeping eventual Worker/receipt hashes out of Root Source avoids a hash cycle.
No environment override or caller-provided pathname is used as authority.
"""
PAIRS = ('BNB/USDT:USDT', 'BTC/USDT:USDT', 'ETH/USDT:USDT')
ROOT_API_SOURCE_SHA256 = 'f06595d25f3e1120297629bbae5d63cc1a992bfea1f3627f14aaeb8e210f2456'
POLICY_SCOPE_SHA256 = '2eb8481427ae222de083c9a35124f31b2d114083f0b7141c80901b0da59ebf7c'
POLICY_SCOPE_BYTES = 3765

