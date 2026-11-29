"""Prefer IPv4 when this process resolves names.

The app host installs Python packages at startup. On a cluster that blackholes
IPv6, pip follows pypi.org's IPv6 address, waits out its timeout, and reports
that FastAPI has no versions. The frontend build uses Node, which falls back
to IPv4, so the page loads while every API call returns 502.
"""
import socket

_orig_getaddrinfo = socket.getaddrinfo


def _ipv4_getaddrinfo(host, port, family=0, type=0, proto=0, flags=0):
    if family == socket.AF_UNSPEC:
        family = socket.AF_INET
    return _orig_getaddrinfo(host, port, family, type, proto, flags)


socket.getaddrinfo = _ipv4_getaddrinfo
