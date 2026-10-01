"""Staged, credentialless use of the installed SDK's native USD-M demo mode."""
from urllib.parse import urlsplit


def make_usdm_demo_client(factory):
    client = factory({'enableRateLimit': True, 'verbose': False,
                      'options': {'defaultType': 'swap', 'maxRetriesOnFailure': 0}})
    if client.id != 'binanceusdm' or client.apiKey or client.secret or client.isSandboxModeEnabled:
        raise ValueError('requires fresh credentialless USD-M client, not production or sandbox instance')
    client.enable_demo_trading(True)
    expected = {name + suffix: 'https://demo-fapi.binance.com/fapi/v' + version
                for name in ('fapiPublic', 'fapiPrivate')
                for suffix, version in (('', '1'), ('V2', '2'), ('V3', '3'))}
    if any(client.urls['api'].get(key) != url for key, url in expected.items()):
        raise ValueError('native SDK demo routes do not match reviewed official USD-M routes')
    if any(urlsplit(url).hostname != 'demo-fapi.binance.com' for url in expected.values()):
        raise ValueError('invalid demo domain')
    return client
