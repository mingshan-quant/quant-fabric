"""Main-only transaction identity gate; imported without network side effects."""
import socket
import urllib.request

def identity():
    expected={'instance-id':'i-j6c5p1lit9c8w4oq4wlr','region-id':'cn-hongkong','eipv4':'47.239.19.85'}
    assert socket.gethostname()=='cloud-hub-01'
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
    actual={k:opener.open('http://100.100.100.200/latest/meta-data/'+k,timeout=3).read(256).decode().strip() for k in expected}
    assert actual==expected
    return actual
