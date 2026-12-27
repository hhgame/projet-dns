import re


def normalize_username(value: str) -> str:
    username = value.strip()
    # Vérifier l'ASCII avant la conversion pour éviter les équivalences Unicode.
    if not re.fullmatch(r"[a-zA-Z0-9._-]{3,64}", username):
        raise ValueError("Identifiant invalide")
    return username.lower()
