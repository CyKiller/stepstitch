"""Loopback HTTP that never goes through a proxy.

``urllib.request.urlopen`` honours HTTP_PROXY and friends, so on a machine with a proxy set a
request to 127.0.0.1 is sent to the proxy, which cannot reach this machine's loopback. Every
readiness poll the host makes against itself (or the demo app it serves) uses this opener.
"""
from __future__ import annotations

import urllib.request

DIRECT = urllib.request.build_opener(urllib.request.ProxyHandler({}))
