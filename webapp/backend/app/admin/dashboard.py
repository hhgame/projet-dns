from psycopg import Connection
from psycopg.rows import dict_row

from ..stats.queries import TRAFFIC_WINDOW
from .schema import AdminStats

# Seule la constante SQL du backend est interpolée. L'instant et l'instantané
# PostgreSQL sont les mêmes pour les compteurs, les classements et la série.
DASHBOARD_SQL = f"""
    WITH traffic AS NOT MATERIALIZED (
        SELECT id, timestamp, client_ip,
               CASE WHEN domain = '' THEN '.' ELSE domain END AS domain,
               qtype, action
        FROM query_logs
        WHERE {TRAFFIC_WINDOW}
    ), hourly AS (
        SELECT date_bin(INTERVAL '1 hour', timestamp, CURRENT_TIMESTAMP) AS bucket,
               count(*) AS total,
               count(*) FILTER (WHERE action = 'ALLOWED') AS allowed,
               count(*) FILTER (WHERE action = 'BLOCKED') AS blocked
        FROM traffic
        GROUP BY bucket
    ), timeline AS (
        SELECT t AS timestamp, coalesce(h.allowed, 0) AS allowed,
               coalesce(h.blocked, 0) AS blocked
        FROM generate_series(CURRENT_TIMESTAMP - INTERVAL '24 hours',
                             CURRENT_TIMESTAMP - INTERVAL '1 hour',
                             INTERVAL '1 hour') AS hours(t)
        LEFT JOIN hourly h ON h.bucket = t
    )
    SELECT coalesce(sum(total), 0)::bigint AS total,
           coalesce(sum(allowed), 0)::bigint AS allowed,
           coalesce(sum(blocked), 0)::bigint AS blocked,
           (SELECT count(*) FROM clients) AS total_clients,
           (SELECT count(*) FROM dns_groups) AS total_groups,
           (SELECT count(*) FROM lists WHERE enabled) AS active_lists,
           ARRAY(SELECT to_jsonb(p) FROM timeline p ORDER BY timestamp) AS timeline,
           ARRAY(SELECT jsonb_build_object('domain', domain, 'hits', count(*))
                 FROM traffic WHERE action = 'BLOCKED'
                 GROUP BY domain ORDER BY count(*) DESC, domain ASC LIMIT 5) AS top_blocked,
           ARRAY(SELECT jsonb_build_object(
                     'client_ip', host(client_ip), 'total', count(*),
                     'blocked', count(*) FILTER (WHERE action = 'BLOCKED'))
                 FROM traffic GROUP BY client_ip
                 ORDER BY count(*) DESC, client_ip ASC LIMIT 5) AS top_clients,
           ARRAY(SELECT jsonb_build_object(
                     'timestamp', timestamp, 'client_ip', host(client_ip),
                     'domain', domain, 'qtype', qtype, 'action', action)
                 FROM traffic ORDER BY timestamp DESC, id DESC LIMIT 5) AS recent_queries
    FROM hourly
"""


def read_dashboard(connection: Connection) -> AdminStats:
    """Lire le tableau complet dans un seul instantané, même en cas de trafic nul."""
    with connection.cursor(row_factory=dict_row) as cursor:
        row = cursor.execute(DASHBOARD_SQL).fetchone()
    return AdminStats.model_validate(row)
