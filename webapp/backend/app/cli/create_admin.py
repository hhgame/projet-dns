"""Création interactive d'un administrateur avec les droits de la migration 002."""

import argparse
import getpass
import sys
import warnings
from typing import Literal, NoReturn

import psycopg
from argon2.exceptions import HashingError
from pydantic import ValidationError

from app.auth.passwords import hash_password, valid_new_password
from app.auth.queries import insert_admin
from app.auth.usernames import normalize_username
from app.config import DatabaseSettings


class CliSettings(DatabaseSettings):
    db_user: Literal["dns_admin_cli"]


class PasswordInputError(Exception):
    """Message destiné à l'opérateur, sans la valeur saisie."""


class AdminParser(argparse.ArgumentParser):
    def error(self, message: str) -> NoReturn:
        # argparse répète normalement les arguments inconnus, potentiellement sensibles.
        self.print_usage(sys.stderr)
        self.exit(2, "Seul --username est attendu (3 à 64 lettres ASCII, chiffres, points, - ou _).\n")


def read_password() -> str:
    if not sys.stdin.isatty():
        raise getpass.GetPassWarning
    with warnings.catch_warnings():
        # Désactiver le repli de getpass vers une saisie visible.
        warnings.simplefilter("error", getpass.GetPassWarning)
        password = getpass.getpass("Mot de passe : ")
        if not valid_new_password(password):
            raise PasswordInputError("Minimum 15 caractères, maximum 128 unités UTF-16.")
        if password != getpass.getpass("Confirmation : "):
            raise PasswordInputError("La confirmation ne correspond pas.")
    return password


def main(argv: list[str] | None = None) -> int:
    parser = AdminParser(
        prog="python -m app.cli.create_admin", allow_abbrev=False,
        description="Créer un administrateur par saisie masquée.",
    )
    parser.add_argument("--username", required=True, type=normalize_username)
    args = parser.parse_args(argv)
    try:
        settings = CliSettings()
    except ValidationError:
        print("Configuration SQL de la CLI invalide.", file=sys.stderr)
        return 1

    try:
        password = read_password()
    except (getpass.GetPassWarning, OSError, UnicodeError):
        print("Un terminal avec saisie masquée est requis.", file=sys.stderr)
        return 1
    except (EOFError, KeyboardInterrupt):
        print("Création annulée.", file=sys.stderr)
        return 1
    except PasswordInputError as exc:
        print(exc, file=sys.stderr)
        return 1

    try:
        password_hash = hash_password(password)
        # Une seule opération. Le contexte valide à la sortie et annule en cas d'erreur.
        with psycopg.connect(
            host=settings.db_host, port=settings.db_port, dbname=settings.db_name,
            user=settings.db_user, password=settings.db_password.get_secret_value(),
            connect_timeout=3, options="-c statement_timeout=2000",
        ) as connection:
            insert_admin(connection, args.username, password_hash)
    except psycopg.errors.UniqueViolation:
        print("Cet identifiant existe déjà.", file=sys.stderr)
        return 1
    except (HashingError, psycopg.Error, OSError):
        print("Échec de la création de l’administrateur.", file=sys.stderr)
        return 1

    print("Administrateur créé.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
