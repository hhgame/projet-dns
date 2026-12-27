from argon2 import PasswordHasher, Type
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError


_hasher = PasswordHasher(
    type=Type.ID, memory_cost=19 * 1024, time_cost=2, parallelism=1,
)


def valid_new_password(password: str) -> bool:
    # Le minimum compte les points de code. Angular mesure son maximum en UTF-16.
    if not 15 <= len(password) <= 128 or "\r" in password or "\n" in password:
        return False
    try:
        return len(password.encode("utf-16-le")) // 2 <= 128
    except UnicodeEncodeError:
        return False


def hash_password(password: str) -> str:
    return _hasher.hash(password)


class PasswordVerificationError(Exception):
    """Empreinte inutilisable ou échec technique de la vérification."""


def verify_password(password: str, password_hash: str) -> bool:
    if not password_hash.startswith("$argon2id$"):
        raise PasswordVerificationError()
    try:
        return _hasher.verify(password_hash, password)
    except VerifyMismatchError:
        return False
    except (InvalidHashError, VerificationError, UnicodeError):
        pass
    # Ne pas conserver le diagnostic de la bibliothèque dans la chaîne d'erreurs.
    raise PasswordVerificationError()
