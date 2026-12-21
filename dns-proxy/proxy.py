import atexit
import os
import socket

from dnslib import A, DNSRecord, QTYPE, RCODE, RR
from dnslib.server import BaseResolver, DNSServer

from db import close_db, evaluate_query, init_db, log_query

UPSTREAM_HOST = os.getenv("UPSTREAM_HOST", "unbound")
UPSTREAM_PORT = int(os.getenv("UPSTREAM_PORT", "5353"))


class FilteringResolver(BaseResolver):
    def resolve(self, request, handler):
        qname = str(request.q.qname).rstrip(".")
        qtype = QTYPE[request.q.qtype]
        client_ip = handler.client_address[0]

        blocked, reason, group_name = evaluate_query(client_ip, qname)
        log_query(client_ip, qname, qtype, blocked, reason, group_name)

        if blocked:
            reply = request.reply()
            if request.q.qtype == QTYPE.A:
                reply.add_answer(
                    RR(request.q.qname, QTYPE.A, rdata=A("0.0.0.0"), ttl=60)
                )
            else:
                reply.header.rcode = RCODE.NXDOMAIN
            return reply

        try:
            raw_reply = request.send(
                UPSTREAM_HOST,
                UPSTREAM_PORT,
                tcp=handler.protocol != "udp",
                timeout=5,
            )
            return DNSRecord.parse(raw_reply)
        except (socket.timeout, OSError):
            reply = request.reply()
            reply.header.rcode = RCODE.SERVFAIL
            return reply


def main():
    atexit.register(close_db)
    init_db()

    resolver = FilteringResolver()
    udp_server = DNSServer(resolver, port=5354, address="0.0.0.0", tcp=False)
    tcp_server = DNSServer(resolver, port=5354, address="0.0.0.0", tcp=True)

    print(
        f"[DNS-Proxy] Listening on 0.0.0.0:5354 (UDP/TCP) "
        f"-> {UPSTREAM_HOST}:{UPSTREAM_PORT}"
    )
    udp_server.start_thread()
    tcp_server.start()


if __name__ == "__main__":
    main()
