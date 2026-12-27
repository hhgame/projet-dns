import psycopg


def insert_admin(connection: psycopg.Connection, username: str, password_hash: str) -> None:
    # Le rôle de création n'a aucun droit de lecture, même sur l'identifiant généré.
    connection.execute(
        "INSERT INTO auth.admin_users (username, password_hash) VALUES (%s, %s)",
        (username, password_hash),
    )
