import math
import secrets
from collections import OrderedDict, deque
from threading import BoundedSemaphore, Lock
from time import monotonic

from psycopg_pool import ConnectionPool
from pydantic import SecretStr

from . import passwords, sessions
from .models import LoginRequest


class LoginLimited(Exception):
    def __init__(self, seconds: float):
        self.retry_after = max(1, math.ceil(seconds))


class LoginAttempts:
    """Fenêtre glissante par identifiant, classée par dernière tentative admise."""

    def __init__(self, capacity: int = 1024):
        self._capacity = capacity
        self._lock = Lock()
        self._attempts: OrderedDict[str, deque[float]] = OrderedDict()

    def register(self, username: str) -> None:
        with self._lock:
            now = monotonic()
            cutoff = now - 60
            while self._attempts and next(iter(self._attempts.values()))[-1] <= cutoff:
                self._attempts.popitem(last=False)

            if username not in self._attempts and len(self._attempts) >= self._capacity:
                # Ne pas évincer un compteur actif pour faire place à un autre.
                oldest = next(iter(self._attempts.values()))
                raise LoginLimited(oldest[-1] - cutoff)
            attempts = self._attempts.setdefault(username, deque())
            while attempts and attempts[0] <= cutoff:
                attempts.popleft()
            if len(attempts) >= 5:
                raise LoginLimited(attempts[0] - cutoff)
            attempts.append(now)
            self._attempts.move_to_end(username)


class LoginService:
    def __init__(self):
        self.attempts = LoginAttempts()
        self._checks = BoundedSemaphore(2)
        self._dummy_hash = passwords.hash_password(secrets.token_urlsafe(32))

    def authenticate(self, pool: ConnectionPool, credentials: LoginRequest) -> SecretStr | None:
        self.attempts.register(credentials.username)
        account = sessions.find_login_account(pool, credentials.username)
        # La lecture a déjà rendu sa connexion avant l'attente et le calcul Argon2id.
        encoded = account.password_hash if account else self._dummy_hash
        with self._checks:
            matches = passwords.verify_password(credentials.password.get_secret_value(), encoded)
        if account is None or not matches:
            return None
        return sessions.create_session(pool, account)
