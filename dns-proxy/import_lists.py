import argparse
import ipaddress
import re
import sys
from pathlib import Path

from db import close_db, get_connection, init_db

_LABEL_PATTERN = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")


def normalize_domain(value: str) -> str:
    value = value.strip().rstrip(".")
    if not value:
        raise ValueError("empty domain")

    try:
        domain = value.encode("idna").decode("ascii").lower()
    except UnicodeError as exc:
        raise ValueError(f"invalid internationalized domain: {value}") from exc

    if len(domain) > 253 or not all(
        _LABEL_PATTERN.fullmatch(label) and len(label) <= 63
        for label in domain.split(".")
    ):
        raise ValueError(f"invalid domain: {value}")
    return domain


def read_domains(path: Path) -> list[str]:
    domains = set()

    with path.open(encoding="utf-8-sig") as source:
        for line_number, raw_line in enumerate(source, start=1):
            line = raw_line.split("#", 1)[0].strip()
            if not line:
                continue

            fields = line.split()
            try:
                ipaddress.ip_address(fields[0])
                candidates = fields[1:]
            except ValueError:
                candidates = fields

            for candidate in candidates:
                try:
                    domains.add(normalize_domain(candidate))
                except ValueError as exc:
                    raise ValueError(f"{path}:{line_number}: {exc}") from exc

    if not domains:
        raise ValueError(f"{path}: no domains found; refusing to clear the list")
    return sorted(domains)


def import_list(
    path: Path, list_name: str, list_type: str, group_name: str
) -> int:
    domains = read_domains(path)
    if not list_name.strip():
        raise ValueError("list name must not be empty")

    with get_connection() as conn:
        group = conn.execute(
            "SELECT id, mode FROM dns_groups WHERE name = %s",
            (group_name,),
        ).fetchone()
        if not group:
            raise ValueError(f"group does not exist: {group_name}")
        if group["mode"] != list_type:
            raise ValueError(
                f"group {group_name!r} is in {group['mode']} mode, "
                f"not {list_type} mode"
            )

        existing = conn.execute(
            "SELECT id, list_type FROM lists WHERE name = %s",
            (list_name.strip(),),
        ).fetchone()
        if existing and existing["list_type"] != list_type:
            raise ValueError(
                f"list {list_name!r} already exists as {existing['list_type']}"
            )

        if existing:
            list_id = existing["id"]
            conn.execute(
                """
                UPDATE lists
                SET source_type = 'local', source_url = NULL, enabled = TRUE,
                    updated_at = CURRENT_TIMESTAMP
                WHERE id = %s
                """,
                (list_id,),
            )
        else:
            list_id = conn.execute(
                """
                INSERT INTO lists (name, list_type, source_type, enabled)
                VALUES (%s, %s, 'local', TRUE)
                RETURNING id
                """,
                (list_name.strip(), list_type),
            ).fetchone()["id"]

        conn.execute("DELETE FROM domains WHERE list_id = %s", (list_id,))
        with conn.cursor() as cursor:
            cursor.executemany(
                "INSERT INTO domains (list_id, domain) VALUES (%s, %s)",
                [(list_id, domain) for domain in domains],
            )

        conn.execute(
            """
            INSERT INTO group_lists (group_id, list_id)
            VALUES (%s, %s)
            ON CONFLICT DO NOTHING
            """,
            (group["id"], list_id),
        )
        conn.execute(
            """
            INSERT INTO list_imports (list_id, source_name, imported_domains)
            VALUES (%s, %s, %s)
            """,
            (list_id, path.name, len(domains)),
        )

    return len(domains)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Replace a PostgreSQL DNS list from a plain domain/hosts file."
    )
    parser.add_argument("--file", required=True, type=Path)
    parser.add_argument("--name", required=True, help="Name of the database list")
    parser.add_argument(
        "--type", required=True, choices=("blacklist", "whitelist"), dest="list_type"
    )
    parser.add_argument("--group", required=True, help="Existing group to assign")
    args = parser.parse_args()

    try:
        init_db()
        imported = import_list(args.file, args.name, args.list_type, args.group)
    except (OSError, ValueError, RuntimeError) as exc:
        print(f"Import failed: {exc}", file=sys.stderr)
        return 1
    finally:
        close_db()

    print(f"Imported {imported} domains into {args.name!r} ({args.list_type}).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
