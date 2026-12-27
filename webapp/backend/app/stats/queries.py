from psycopg import Connection
from psycopg.rows import dict_row

# Une seule instruction pour partager le même instantané entre trafic et configuration.
# Les sous-requêtes indépendantes évitent de multiplier les journaux par les domaines.
TRAFFIC_WINDOW = """
    timestamp >= CURRENT_TIMESTAMP - INTERVAL '24 hours'
    AND timestamp < CURRENT_TIMESTAMP
"""

PUBLIC_STATS_SQL = f"""
    SELECT
        count(*) AS total,
        count(*) FILTER (WHERE action = 'ALLOWED') AS allowed,
        count(*) FILTER (WHERE action = 'BLOCKED') AS blocked,
        (SELECT count(*) FROM lists WHERE enabled) AS active_lists,
        (SELECT count(DISTINCT d.domain)
         FROM domains AS d
         JOIN lists AS l ON l.id = d.list_id
         WHERE l.enabled) AS total_domains
    FROM query_logs
    WHERE {TRAFFIC_WINDOW}
"""


def read_public_counts(connection: Connection) -> dict[str, int]:
    with connection.cursor(row_factory=dict_row) as cursor:
        row = cursor.execute(PUBLIC_STATS_SQL).fetchone()
    if row is None:
        raise RuntimeError("Agrégats indisponibles")
    return row
