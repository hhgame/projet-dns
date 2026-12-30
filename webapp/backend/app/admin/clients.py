"""Affectation explicite d'une adresse hôte à un groupe de filtrage."""

from ipaddress import IPv6Address, ip_address
from typing import Annotated

from psycopg import Connection
from psycopg.rows import dict_row
from pydantic import AfterValidator, BaseModel, Field, with_config
from typing_extensions import TypedDict

from .configuration import NON_EMPTY_PATCH, Conflict, ResourceNotFound, reserve_target
from .groups import check_usable
from .list_models import STRICT
from .schema import PositiveCount


class DuplicateAddress(Conflict):
    """L'adresse demandée est déjà affectée à une autre fiche."""


def normalize_ip(value: str) -> str:
    value = value.strip()
    # ip_address accepte les zones IPv6. Le proxy compare une adresse INET
    # exacte et Angular distingue une IPv4 de son équivalent IPv6 mappé.
    if "%" in value:
        raise ValueError("Adresse sans zone attendue")
    try:
        address = ip_address(value)
    except ValueError:
        raise ValueError("Adresse hôte invalide") from None
    # Les navigateurs écrivent aussi les deux derniers blocs en hexadécimal.
    if isinstance(address, IPv6Address) and address.ipv4_mapped is not None:
        suffix = int(address.ipv4_mapped)
        return f"::ffff:{suffix >> 16:x}:{suffix & 0xffff:x}"
    return str(address)


def normalize_name(value: str) -> str:
    if "\x00" in value:
        raise ValueError("Nom invalide")
    return value.strip()


Address = Annotated[str, AfterValidator(normalize_ip), Field(
    description="IPv4 ou IPv6 hôte, sans préfixe, zone ni port. Une IPv6 mappée reste distincte d’une IPv4."
)]
ClientName = Annotated[str, AfterValidator(normalize_name)]


class ClientCreate(BaseModel):
    model_config = STRICT
    ip_address: Address
    name: ClientName = ""
    group_id: PositiveCount


@with_config(STRICT)
class ClientPatch(TypedDict, total=False):
    ip_address: Address
    name: ClientName
    group_id: PositiveCount


Change = Annotated[ClientPatch, NON_EMPTY_PATCH]


class DnsClient(BaseModel):
    model_config = STRICT
    id: PositiveCount
    ip_address: Address
    name: str
    group_id: PositiveCount


def as_client(row: dict) -> DnsClient:
    # Psycopg fournit une adresse ou une interface. Ne jamais masquer un
    # éventuel préfixe historique en le convertissant en adresse hôte.
    return DnsClient.model_validate({**row, "ip_address": str(row["ip_address"])})


def read_all(db: Connection) -> list[DnsClient]:
    with db.cursor(row_factory=dict_row) as cursor:
        cursor.execute("SELECT id, ip_address, name, group_id FROM clients ORDER BY id")
        return [as_client(row) for row in cursor]


def check_assignment(db: Connection, key: int) -> None:
    # Incompatible avec le verrou de retrait d'une whitelist. Une deuxième
    # requête lit l'état des listes après l'attente éventuelle.
    group = db.execute("SELECT mode FROM dns_groups WHERE id=%s FOR SHARE", (key,)).fetchone()
    if group is None:
        raise ResourceNotFound
    check_usable(db, key, group[0])


def create(db: Connection, fields: ClientCreate) -> DnsClient:
    check_assignment(db, fields.group_id)
    reserve_target(db, f"client:{fields.ip_address}")
    with db.cursor(row_factory=dict_row) as cursor:
        row = cursor.execute("""
            INSERT INTO clients (ip_address, name, group_id)
            VALUES (%(ip_address)s::inet, %(name)s, %(group_id)s)
            ON CONFLICT (ip_address) DO NOTHING RETURNING id, ip_address, name, group_id
        """, fields.model_dump()).fetchone()
    if row is None:
        raise DuplicateAddress
    return as_client(row)


def update(db: Connection, key: int, change: Change) -> DnsClient:
    # La fiche doit exister avant d'évaluer un éventuel conflit de groupe.
    if not db.execute("SELECT id FROM clients WHERE id=%s FOR UPDATE", (key,)).fetchone():
        raise ResourceNotFound
    if "group_id" in change:
        check_assignment(db, change["group_id"])
    if "ip_address" in change:
        ip = change["ip_address"]
        reserve_target(db, f"client:{ip}")
        # Nouvelle instruction après l'attente pour voir le dernier COMMIT.
        if db.execute("SELECT 1 FROM clients WHERE ip_address=%s::inet AND id<>%s", (ip, key)).fetchone():
            raise DuplicateAddress
    # Aucun champ ne peut valoir null. COALESCE conserve la valeur courante
    # en base pour chaque champ omis, y compris après une écriture concurrente.
    with db.cursor(row_factory=dict_row) as cursor:
        row = cursor.execute("""
            UPDATE clients SET ip_address=COALESCE(%s::inet, ip_address),
                name=COALESCE(%s, name), group_id=COALESCE(%s::bigint, group_id),
                updated_at=statement_timestamp()
            WHERE id=%s RETURNING id, ip_address, name, group_id
        """, (change.get("ip_address"), change.get("name"), change.get("group_id"), key)).fetchone()
    if row is None:
        raise ResourceNotFound
    return as_client(row)


def delete(db: Connection, key: int) -> None:
    if not db.execute("DELETE FROM clients WHERE id=%s", (key,)).rowcount:
        raise ResourceNotFound
