from ipaddress import IPv4Address, IPv6Address, ip_address

from starlette.requests import Request

FORWARDED_HEADERS = {"x-forwarded-for", "x-forwarded-proto", "x-real-ip"}


def trusted_activity_source(
    request: Request,
    trusted_proxies: frozenset[IPv4Address | IPv6Address],
    allowed_sources: frozenset[IPv4Address | IPv6Address],
) -> IPv4Address | IPv6Address | None:
    peer = request.client
    if (
        not trusted_proxies
        or not allowed_sources
        or peer is None
        or not peer.port
        or not isinstance(peer.host, str)
        or "%" in peer.host
    ):
        return None

    try:
        proxy_ip = ip_address(peer.host)
    except ValueError:
        return None
    if proxy_ip not in trusted_proxies:
        return None

    headers = request.headers
    if any(
        name in {"forwarded", "via"}
        or (name.startswith("x-forwarded-") and name not in FORWARDED_HEADERS)
        for name in headers
    ):
        return None

    forwarded_for = headers.getlist("x-forwarded-for")
    real_ip = headers.getlist("x-real-ip")
    forwarded_proto = headers.getlist("x-forwarded-proto")
    if (
        len(forwarded_for) != 1
        or len(real_ip) != 1
        or len(forwarded_proto) != 1
        or forwarded_for[0] != real_ip[0]
        or forwarded_proto[0] != "https"
        or "%" in forwarded_for[0]
    ):
        return None

    try:
        source = ip_address(forwarded_for[0])
    except ValueError:
        return None
    host = source.ipv4_mapped if isinstance(source, IPv6Address) and source.ipv4_mapped else source
    if (
        source not in allowed_sources
        or host.is_loopback
        or host.is_unspecified
        or host.is_link_local
        or host.is_multicast
        or host.is_reserved
    ):
        return None
    return source
