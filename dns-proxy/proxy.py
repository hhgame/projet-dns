import atexit
import logging
import os
import socket

import psycopg
from dnslib import A, AAAA, DNSRecord, QTYPE, RCODE, RR
from dnslib.server import BaseResolver, DNSServer
from psycopg_pool import PoolTimeout

from db import close_db, evaluate_query, init_db, log_query

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO").upper(),
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
logger = logging.getLogger("dns-proxy")

UPSTREAM_HOST = os.getenv("UPSTREAM_HOST", "unbound")
UPSTREAM_PORT = int(os.getenv("UPSTREAM_PORT", "5353"))


class FilteringResolver(BaseResolver):
    def resolve(self, request, handler):
        qname = str(request.q.qname).rstrip(".")
        qtype = QTYPE[request.q.qtype]
        client_ip = handler.client_address[0]

        try:
            (
                blocked,
                reason,
                group_id,
                group_name,
                matched_list_id,
                matched_list_name,
            ) = evaluate_query(client_ip, qname)
            log_query(
                client_ip,
                qname,
                qtype,
                blocked,
                reason,
                group_id,
                group_name,
                matched_list_id,
                matched_list_name,
            )
        except (psycopg.Error, PoolTimeout):
            logger.exception("Database failure while evaluating %s from %s", qname, client_ip)
            reply = request.reply()
            reply.header.rcode = RCODE.SERVFAIL
            return reply

        if blocked:
            reply = request.reply()
            if request.q.qtype == QTYPE.A:
                reply.add_answer(
                    RR(request.q.qname, QTYPE.A, rdata=A("0.0.0.0"), ttl=60)
                )
            elif request.q.qtype == QTYPE.AAAA:
                reply.add_answer(
                    RR(request.q.qname, QTYPE.AAAA, rdata=AAAA("::"), ttl=60)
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
            logger.exception("Upstream DNS failure while resolving %s", qname)
            reply = request.reply()
            reply.header.rcode = RCODE.SERVFAIL
            return reply


def main():
    atexit.register(close_db)
    init_db()

    resolver = FilteringResolver()
    udp_server = DNSServer(resolver, port=5354, address="0.0.0.0", tcp=False)
    tcp_server = DNSServer(resolver, port=5354, address="0.0.0.0", tcp=True)

    logger.info(
        "Listening on 0.0.0.0:5354 (UDP/TCP) -> %s:%s",
        UPSTREAM_HOST,
        UPSTREAM_PORT,
    )
    udp_server.start_thread()
    tcp_server.start()


if __name__ == "__main__":
    main()
