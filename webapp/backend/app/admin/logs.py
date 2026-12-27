from psycopg import Connection, sql
from psycopg.rows import dict_row

from .schema import LogsPage, LogsQuery

# strpos recherche un fragment littéral, y compris les caractères % et _.
FILTERS = {
    "ip": sql.SQL("strpos(lower(client_ip), lower(%(ip)s)) > 0"),
    "domain": sql.SQL("strpos(lower(domain), lower(%(domain)s)) > 0"),
    "group_name": sql.SQL("strpos(lower(group_name), lower(%(group_name)s)) > 0"),
    "action": sql.SQL("action = %(action)s"),
    "from": sql.SQL("timestamp >= %(from)s"),
    "to": sql.SQL("timestamp < %(to)s"),
}
DIRECTIONS = {"asc": sql.SQL("ASC"), "desc": sql.SQL("DESC")}

# Le total reste disponible même quand OFFSET dépasse la dernière ligne.
# NOT MATERIALIZED permet un plan distinct pour le comptage et la page triée.
LOGS_SQL = sql.SQL("""
    WITH normalized AS NOT MATERIALIZED (
        SELECT id, timestamp, host(client_ip) AS client_ip,
               CASE WHEN domain = '' THEN '.' ELSE domain END AS domain,
               qtype, group_name, action, reason, matched_list_name
        FROM query_logs
    ), filtered AS NOT MATERIALIZED (
        SELECT * FROM normalized
        WHERE {conditions}
    )
    SELECT (SELECT count(*) FROM filtered) AS total,
           ARRAY(SELECT to_jsonb(entry) FROM filtered entry
                 ORDER BY timestamp {direction}, id {direction}
                 LIMIT %(limit)s OFFSET %(offset)s) AS items
""")


def read_logs(connection: Connection, query: LogsQuery) -> LogsPage:
    params = query.model_dump(by_alias=True, exclude_none=True)
    clauses = [condition for key, condition in FILTERS.items() if key in params]
    statement = LOGS_SQL.format(
        conditions=sql.SQL(" AND ").join(clauses) if clauses else sql.SQL("TRUE"),
        direction=DIRECTIONS[query.order],
    )
    with connection.cursor(row_factory=dict_row) as cursor:
        row = cursor.execute(statement, params).fetchone()
    return LogsPage.model_validate(row, context={"offset": query.offset})
