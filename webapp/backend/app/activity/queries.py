from ipaddress import IPv4Address, IPv6Address

from psycopg import Connection
from psycopg.rows import dict_row

from ..stats.queries import TRAFFIC_WINDOW
from .schema import HISTORY_LIMIT, PersonalActivity

# Un instantané unique, y compris si l'affectation change pendant la lecture.
# Seule la constante de fenêtre du backend est interpolée.
ACTIVITY_SQL = f"""
    WITH traffic AS NOT MATERIALIZED (
        SELECT id, timestamp, domain, qtype, action
        FROM query_logs
        WHERE client_ip = %(ip)s::inet AND {TRAFFIC_WINDOW}
    ), counts AS (
        SELECT count(*) AS total,
               count(*) FILTER (WHERE action = 'ALLOWED') AS allowed,
               count(*) FILTER (WHERE action = 'BLOCKED') AS blocked
        FROM traffic
    )
    SELECT g.name AS group_name, g.mode AS group_mode, counts.*,
           ARRAY(SELECT jsonb_build_object(
                     'timestamp', timestamp,
                     'domain', CASE WHEN domain = '' THEN '.' ELSE domain END,
                     'qtype', qtype, 'action', action)
                 FROM traffic
                 ORDER BY timestamp DESC, id DESC LIMIT %(limit)s) AS logs
    FROM dns_groups g CROSS JOIN counts
    WHERE g.id = COALESCE(
        (SELECT group_id FROM clients WHERE ip_address = %(ip)s::inet),
        (SELECT id FROM dns_groups WHERE is_default)
    )
"""


def read_activity(connection: Connection, source: IPv4Address | IPv6Address) -> PersonalActivity:
    with connection.cursor(row_factory=dict_row) as cursor:
        row = cursor.execute(ACTIVITY_SQL, {"ip": source, "limit": HISTORY_LIMIT}).fetchone()
    if row is None:
        raise RuntimeError("Groupe de filtrage introuvable")
    return PersonalActivity(client_ip=source, **row)
