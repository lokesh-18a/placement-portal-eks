"""Network restriction for the admin account.

ADMIN_ALLOWED_IPS is a comma-separated list of IPs or CIDRs (e.g. "203.0.113.7/32"). When it is
set, admin sign-in and every admin endpoint only work from those addresses. When it is empty
(local development) there is no restriction.

The client address is request.remote_addr after werkzeug's ProxyFix has applied
TRUSTED_PROXY_HOPS. The ALB *appends* the real client IP to X-Forwarded-For, so with exactly
one trusted hop a value forged by the client is ignored.
"""
import ipaddress

from flask import current_app, request


def _allowed_networks():
    raw = current_app.config.get('ADMIN_ALLOWED_IPS') or ''
    nets = []
    for item in raw.split(','):
        item = item.strip()
        if item:
            nets.append(ipaddress.ip_network(item, strict=False))
    return nets


def admin_network_allowed():
    nets = _allowed_networks()
    if not nets:
        return True
    try:
        ip = ipaddress.ip_address(request.remote_addr or '')
    except ValueError:
        return False
    allowed = any(ip in net for net in nets)
    if not allowed:
        current_app.logger.warning('Admin access refused from %s (%s %s)', ip, request.method, request.path)
    return allowed
